"""Read Hermes Shortcut admission status and send fixed owner notifications."""

import asyncio
from contextlib import closing
import hashlib
import json
import math
import os
import re
import sqlite3
import sys

from gateway.config import Platform, load_gateway_config
from hermes_constants import get_hermes_home
from plugins.platforms.photon.adapter import PhotonAdapter, _get_scoped_secret, _standalone_send


def configured_home(config=None):
    if config is None:
        config = load_gateway_config()
    platform = Platform("photon")
    home = config.get_home_channel(platform)
    adapter = config.platforms.get(platform)
    owners = re.split(r"[,;\s]+", (_get_scoped_secret("PHOTON_ALLOWED_USERS") or "").strip())
    if (
        not home or not home.chat_id or home.thread_id or not adapter or not adapter.enabled
        or len(owners) != 1 or not owners[0]
        or str(_get_scoped_secret("PHOTON_ALLOW_ALL_USERS", "false")).lower() != "false"
    ):
        return None
    return adapter, str(home.chat_id), owners[0]


def check(session_id, digest, started_at):
    if not re.fullmatch(r"local-[0-9a-f]{64}", session_id) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("invalid startup receipt lookup")
    if not math.isfinite(started_at) or started_at <= 0:
        raise ValueError("invalid launch time")
    attached = admitted = False
    home = configured_home()
    if home:
        _, chat, owner = home
        database = get_hermes_home() / "state.db"
        with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=1)) as conn:
            conn.execute("BEGIN")
            fresh = conn.execute(
                "SELECT 1 FROM sessions WHERE id=? AND started_at>=? AND created_source IN ('cli','tui')",
                (session_id, started_at),
            ).fetchone()
            if fresh is None:
                return {"attached": False, "admitted": False}
            routes = []
            for (raw,) in conn.execute("SELECT entry_json FROM gateway_routing"):
                entry = json.loads(raw)
                origin = entry.get("origin") or {}
                if (
                    origin.get("platform") == "photon" and origin.get("chat_type") == "dm"
                    and not origin.get("thread_id") and origin.get("profile") in (None, "default")
                    and str(origin.get("user_id")) == owner
                    and PhotonAdapter._normalize_chat_key(str(origin.get("chat_id", "")))
                    == PhotonAdapter._normalize_chat_key(chat)
                ):
                    routes.append(entry.get("session_id"))
            attached = routes == [session_id]
            admission = conn.execute(
                "SELECT payload_json, status, outcome FROM session_admissions WHERE target_session_id=? "
                "AND principal_id NOT LIKE 'messaging:%' ORDER BY seq LIMIT 1",
                (session_id,),
            ).fetchone()
            if admission is not None:
                raw, status, outcome = admission
                payload = json.loads(raw)
                if isinstance(payload.get("text"), str):
                    exact = hashlib.sha256(payload["text"].encode("utf-8")).hexdigest() == digest
                    admitted = exact and (
                        status in ("queued", "started") or (status == "terminal" and outcome == "completed")
                    )
    return {"attached": attached, "admitted": admitted}


async def notify(message):
    home = configured_home()
    if not home:
        return False
    adapter, chat, owner = home
    if PhotonAdapter._normalize_chat_key(chat) != PhotonAdapter._normalize_chat_key(owner):
        return False
    result = await asyncio.wait_for(_standalone_send(adapter, chat, message), 10)
    return result.get("success") is True


def main(argv):
    try:
        from hermes_cli.env_loader import load_hermes_dotenv

        # The owner and home are in the profile's .env. Sending reuses the
        # running adapter's private sidecar record and needs no vault refresh.
        load_hermes_dotenv(hermes_home=get_hermes_home(), load_external_secrets=False)
        if len(argv) == 3 and argv[0] == "check":
            print(json.dumps(check(argv[1], argv[2], float(os.environ["HERMES_SHORTCUT_STARTED_AT"]))))
            return 0
        if argv == ["notify"]:
            message = sys.stdin.read(1025)
            if 0 < len(message) <= 1024:
                return 0 if asyncio.run(notify(message)) else 1
    except Exception:
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
