"""Photon owner shortcuts for the installed Hermes v1.0.0 bridge."""

import json
import logging
import re
import secrets
import time
from contextlib import nullcontext
from dataclasses import dataclass, replace
from functools import partial

log = logging.getLogger(__name__)
POLL_PREFIX = "Start a new Hermes session? ["
CONFIRM = "Confirm new session"
CANCEL = "Cancel new session"
POLL_TTL = 120
HELP = (
    "/new — confirm in a poll to start a fresh session",
    "/new <name> — use Hermes' native named-session command",
    "/compact — compress the current session",
    "/compact --preview — preview compression",
    "/session — browse and switch sessions",
    "/model — open the model picker",
    "/next and /back — page through a picker",
    "/help <command> — search Hermes command help",
)
SUGGESTIONS = {
    "new": "new", "reset": "new", "compact": "compress", "compress": "compress",
    "session": "session", "model": "model", "help": "help", "status": "status",
}
COMMAND_NAME = re.compile(r"[a-z][a-z0-9_-]{1,31}")
LOCAL_ID = re.compile(r"local-[0-9a-f]{64}")
TEXT_CHOICE = re.compile(r"([12]) new-([a-f0-9]{32})")
EXPIRED = "This poll is no longer active. Send /new to open another."


@dataclass(frozen=True)
class PendingNew:
    poll_title: str
    requester: tuple[str, str, str | None]
    route: tuple[str, object, int]
    expires: float
    via_text: bool = False


def linked_local_row(row):
    """Call only after matching the owner DM's current session route."""
    if (not row or not LOCAL_ID.fullmatch(row["id"])
            or row["created_source"] not in ("cli", "tui", "desktop")
            or row["source"] not in ("local", "cli", "tui", "gui", "desktop", "photon")
            or row["profile_name"] != "default" or row["archived"] or row["hidden"]):
        return False
    import json
    try:
        meta = json.loads(row["model_config"] or "{}")
    except (TypeError, ValueError):
        return False
    return isinstance(meta, dict) and not any(
        key in meta for key in ("_delegate_from", "_worker_from", "_background_from"))


def picker_local_row(row):
    """Require the recorded host owner before exposing local history in the picker."""
    if not linked_local_row(row) or not row["user_id"]:
        return False
    from gateway.owner_identity import host_owner_subject, same_owner
    return same_owner(row["user_id"], host_owner_subject())


def _poll_vote(event):
    raw = event.raw_message
    if not isinstance(raw, dict):
        return None
    content = raw.get("content")
    if not isinstance(content, dict) or content.get("type") != "poll_option":
        return None
    poll_title = content.get("pollTitle")
    if isinstance(poll_title, str) and poll_title.startswith(POLL_PREFIX):
        return content
    if not poll_title and content.get("title") in (CONFIRM, CANCEL):
        return content
    return None


def _text_vote(event):
    return TEXT_CHOICE.fullmatch((event.text or "").strip())


def protected_action(event):
    """Drop command replies if the bridge fails before it can validate them."""
    return (event is not None
            and getattr(getattr(event.source, "platform", None), "value", None) == "photon"
            and (_poll_vote(event) is not None or _text_vote(event) is not None))


def _one_edit(typed, target):
    if len(typed) == len(target):
        changed = [i for i, char in enumerate(typed) if char != target[i]]
        return len(changed) == 1 or (
            len(changed) == 2 and changed[1] == changed[0] + 1
            and typed[changed[0]:changed[1] + 1] == target[changed[0]:changed[1] + 1][::-1]
        )
    short, long = sorted((typed, target), key=len)
    return len(long) == len(short) + 1 and any(
        long[:i] + long[i + 1:] == short for i in range(len(long)))


def _suggestable(command):
    from agent.skill_bundles import resolve_bundle_command_key
    from agent.skill_commands import resolve_skill_command_key
    from gateway.run import _check_unavailable_skill
    return (resolve_bundle_command_key(command) is None
            and resolve_skill_command_key(command) is None
            and not _check_unavailable_skill(command))


class CommandMenu:
    def __init__(self, owner, home, same_chat):
        self.owner = owner
        self.home = home
        self.same_chat = same_chat
        self.pending = None
        self.resetting = False

    def _requester(self, gateway, event):
        source = event.source
        owner = self.owner()
        home = self.home() if owner else None
        if (not home or source.chat_type != "dm" or source.thread_id
                or source.is_bot or source.profile not in (None, "default")
                or str(source.user_id) != owner or str(event.user_id or source.user_id) != owner
                or not self.same_chat(str(source.chat_id), home[1])
                or not gateway._is_user_authorized_for_source(source)
                or not gateway._resume_caller_is_admin(source)):
            return None
        return owner, str(source.chat_id), source.profile

    @staticmethod
    def _route(gateway, key):
        return key, gateway.session_store.lookup_by_session_key(key), gateway._route_stop_epoch(key)

    def _same_route(self, pending, gateway, key):
        expected_key, expected_entry, expected_epoch = pending.route
        current_key, current_entry, current_epoch = self._route(gateway, key)
        return current_key == expected_key and current_entry is expected_entry and current_epoch == expected_epoch

    def prepare(self, event, gateway):
        """Defer side effects until native gateway admission has passed."""
        if (event is None or gateway is None or event.internal or not event.allow_gateway_control
                or getattr(getattr(event.source, "platform", None), "value", None) != "photon"):
            return None
        vote = _poll_vote(event)
        text_vote = _text_vote(event) if vote is None else None
        command = event.get_command()
        if vote is None and text_vote is None and not command:
            return None
        from hermes_cli.commands import is_gateway_known_command, resolve_command, retired_command
        definition = resolve_command(command) if command else None
        is_new = command == "new" and not event.get_command_args().strip()
        is_help = command == "help" and not event.get_command_args().strip()
        suggestion = None
        if (vote is None and text_vote is None and not is_new and not is_help and COMMAND_NAME.fullmatch(command)
                and definition is None and not retired_command(command)
                and not is_gateway_known_command(command) and gateway._hm_quick_command(command)[1] is None):
            matches = [name for name in SUGGESTIONS if _one_edit(command, name)]
            if len(matches) == 1:
                suggestion = matches[0]
        if not (vote is not None or text_vote is not None or is_new or is_help or suggestion):
            return None
        requester = self._requester(gateway, event)
        if vote is not None or text_vote is not None:
            if requester is None:
                return {"action": "skip", "reason": "Photon command reply owner mismatch"}
            if text_vote is not None:
                choice, token = text_vote.groups()
                vote = {"title": CONFIRM if choice == "1" else CANCEL, "selected": True,
                        "pollTitle": POLL_PREFIX + token + "]"}
        if requester is None or getattr(gateway, "_PHOTON_COMMAND_MENU_COMPAT", None) != 1:
            if vote is not None or (requester is not None and is_new):
                return {"action": "skip", "reason": "Photon command menu unavailable for source"}
            return None
        if vote is not None:
            action = partial(self._vote, vote=vote, via_text=text_vote is not None)
        elif is_new:
            action = self._open
        elif is_help:
            action = self._help
        else:
            action = partial(self._suggest, command=command, suggestion=suggestion)
        event._photon_command_menu_action = action
        return None

    async def _open(self, gateway, event, key):
        requester = self._requester(gateway, event)
        if requester is None:
            return True, None
        denial = await gateway._slash_access_reply(event.source, "new", "")
        if denial is not None:
            return True, denial
        if self.resetting:
            return True, "A session reset is already in progress."
        adapter = gateway._delivery_adapter_for(event.source)
        send_poll = getattr(adapter, "_sidecar_send_poll", None)
        if not callable(send_poll):
            return True, "Unable to open the confirmation poll. Send /new to retry."
        token = secrets.token_hex(16)
        poll_title = POLL_PREFIX + token + "]"
        pending = PendingNew(poll_title, requester, self._route(gateway, key),
                             time.monotonic() + POLL_TTL)
        self.pending = pending
        try:
            result = await send_poll(event.source.chat_id, poll_title, [CONFIRM, CANCEL])
            if result.success and result.message_id:
                return True, None
            details = result.raw_response
            if (self.pending is pending and isinstance(details, dict)
                    and details.get("poll_rejected_before_send") is True):
                self.pending = replace(pending, via_text=True)
                return True, (
                    f"Start a new session? Reply with exactly one line.\n"
                    f"1 new-{token} — Confirm\n2 new-{token} — Cancel"
                )
        except Exception:
            log.warning("Photon session confirmation poll delivery unavailable")
        if self.pending is pending:
            self.pending = None
        return True, "Poll delivery could not be confirmed. Send /new to try again."

    async def _vote(self, gateway, event, key, *, vote, via_text):
        pending = self.pending
        raw = event.raw_message
        sender = raw.get("sender") if isinstance(raw, dict) else None
        requester = self._requester(gateway, event)
        if (requester is None or not isinstance(sender, dict) or sender.get("id") != requester[0]
                or vote.get("selected") is not True or vote.get("title") not in (CONFIRM, CANCEL)):
            return True, None
        if (pending is None or pending.via_text != via_text or pending.poll_title != vote.get("pollTitle")
                or pending.requester != requester):
            return True, EXPIRED
        self.pending = None
        if pending.expires <= time.monotonic() or not self._same_route(pending, gateway, key):
            return True, EXPIRED
        if vote["title"] == CANCEL:
            return True, "Cancelled. Your current session is still active."
        if self.resetting:
            return True, "A session reset is already in progress."
        self.resetting = True
        try:
            original = "/new"
            event.text = original
            denial = await gateway._slash_access_reply(event.source, "new", "")
            if denial is not None:
                return True, denial
            handled, reply, rewrite = await gateway._hm_command_hooks(event, event.source, key, "new", "new")
            if handled:
                return True, reply
            if rewrite is not None or event.text != original:
                return True, "The command changed after confirmation. Send /new again."
            from gateway.session_authorities import active_authority
            from gateway.session_authority import keyed_turn

            authority = active_authority(gateway)
            async with keyed_turn(authority._route_turns, key) if authority is not None else nullcontext():
                if (pending.expires <= time.monotonic() or requester != self._requester(gateway, event)
                        or not self._same_route(pending, gateway, key)):
                    return True, EXPIRED
                return True, await gateway._handle_reset_command(event, expected_entry=pending.route[1])
        finally:
            self.resetting = False

    async def _help(self, gateway, event, key):
        if self._requester(gateway, event) is None:
            return False, None
        denial = await gateway._slash_access_reply(event.source, "help", "")
        if denial is not None:
            return True, denial
        return True, "\n".join(HELP)

    async def _suggest(self, gateway, event, key, *, command, suggestion):
        if (self._requester(gateway, event) is None
                or await gateway._slash_access_reply(event.source, SUGGESTIONS[suggestion], "") is not None
                or not await gateway._run_in_executor_with_context(_suggestable, command)):
            return False, None
        return True, f"Did you mean /{suggestion}? Type it to run it, or send /help."
