"""Read Hermes Shortcut admission status and send fixed owner notifications."""

import asyncio
from contextlib import closing
import json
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


def check(session_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", session_id):
        raise ValueError("invalid session ID")
    attached = admitted = False
    home = configured_home()
    if home:
        _, chat, owner = home
        database = get_hermes_home() / "state.db"
        with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=1)) as conn:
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
            admitted = conn.execute(
                "SELECT 1 FROM session_admissions WHERE target_session_id=? "
                "AND principal_id NOT LIKE 'messaging:%' AND status IN ('queued', 'started', 'terminal') LIMIT 1",
                (session_id,),
            ).fetchone() is not None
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
        if len(argv) == 2 and argv[0] == "check":
            print(json.dumps(check(argv[1])))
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
