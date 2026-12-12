"""Move the owner’s active Photon DM to the latest attended Nexus chat."""

import asyncio
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)


class PendingSwitch:
    """One pending target per gateway, with no queue of stale conversations."""

    def __init__(self, attempt, retry_interval=1):
        self.attempt = attempt
        self.retry_interval = retry_interval
        self.pending = None
        self.task = None

    def offer(self, session_id):
        if self.pending is not None and not self.pending[1].done():
            self.pending[1].set_result(None)
        first_attempt = asyncio.get_running_loop().create_future()
        self.pending = (session_id, first_attempt)
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self.run())
        return first_attempt

    async def run(self):
        while self.pending is not None:
            session_id, first_attempt = self.pending

            def is_latest():
                return self.pending is not None and self.pending[1] is first_attempt

            finished = await self.attempt(session_id, is_latest)
            if not first_attempt.done():
                first_attempt.set_result(None)
            if finished:
                if is_latest():
                    self.pending = None
            elif is_latest():
                await asyncio.sleep(self.retry_interval)


def enabled(authority):
    from hermes_constants import get_routing_process_hermes_home

    root = get_routing_process_hermes_home()
    return Path(authority.profile_id) == root and os.environ.get("HERMES_PHOTON_FOLLOW") == "1"


async def offer_created(connection, ref, params):
    """The create RPC calls this only after a fresh, visible session is attached."""
    from gateway.owner_identity import host_owner_subject, same_owner

    authority = connection.authority
    if (
        params.get("source", "cli") not in {"cli", "tui", "gui"}
        or not (connection.native_owner or "session:operator" in connection.actor.capabilities)
        or not same_owner(host_owner_subject(), connection.actor.subject)
        or "session:control" not in connection.actor.capabilities
        or params.get("safe_mode") or params.get("ignore_user_config")
        or not enabled(authority)
    ):
        return
    pending = getattr(authority, "_photon_follow", None)
    if pending is None:
        async def attempt(session_id, is_latest):
            try:
                return await switch(authority, session_id, is_latest)
            except Exception:
                logger.warning("Automatic Photon conversation switch failed", exc_info=True)
                return True

        pending = authority._photon_follow = PendingSwitch(attempt)
    # Give an idle DM its new route before the TUI seed is submitted. An active
    # conversation keeps its turn, and the deferred switch holds only this ID.
    try:
        await asyncio.wait_for(asyncio.shield(pending.offer(ref.session_id)), 3)
    except TimeoutError:
        pass


def owner_route(runner):
    """Find the existing, authenticated DM route. Never guess from a phone number."""
    from gateway.config import Platform
    from gateway.photon_shortcut_status import configured_home
    from plugins.platforms.photon.adapter import PhotonAdapter

    home = configured_home(runner.config)
    if home is None:
        return None
    _, chat, owner = home
    home_chat = PhotonAdapter._normalize_chat_key(chat)
    candidates = []
    for entry in runner.session_store.list_sessions():
        source = entry.origin
        if (
            source is not None and source.platform == Platform("photon")
            and source.chat_type == "dm" and not source.thread_id
            and source.profile in (None, "default") and str(source.user_id) == owner
            and PhotonAdapter._normalize_chat_key(str(source.chat_id)) == home_chat
            and runner._session_key_for_source(source) == entry.session_key
        ):
            candidates.append(entry)
    return candidates[0] if len(candidates) == 1 else None


async def switch(authority, session_id, is_latest):
    from gateway.config import Platform
    from gateway.session_authority import keyed_turn
    from gateway.session_automation import route_owner_lock
    from gateway.session_persistence import authority_persistence
    from gateway.session_route_recovery import follow_hand_off
    from persistence.core.errors import HandoffUnsettled

    runner = authority.runner
    live = authority.sessions.get(session_id)
    if (
        not enabled(authority) or authority.gate_refusal() is not None
        or live is None or live.source is None or live.source.platform != Platform.LOCAL
    ):
        return True
    entry = await asyncio.to_thread(owner_route, runner)
    if entry is None:
        logger.info("Automatic Photon switch skipped: owner DM route unavailable")
        return True
    key = entry.session_key
    if authority.logical_owner(entry.session_id) == session_id:
        return True
    store = authority_persistence(authority)
    async with keyed_turn(authority._route_turns, key):
        async with route_owner_lock(runner, entry.session_id), live.mutation_lock:
            if (
                not is_latest() or authority.sessions.get(session_id) is not live
                or live.source is None or live.source.platform != Platform.LOCAL
                or authority.gate_refusal() is not None
            ):
                return True
            if runner._is_session_running(key):
                return False
            try:
                for target in (entry.session_id, session_id):
                    await store.aio.coordination.check_handoff_settled(session_id=target)
            except HandoffUnsettled as exc:
                # An interrupted or indeterminate turn must be resolved by its owner.
                return exc.reason != "session_busy"
            if not is_latest():
                return True
            owner, head = await store.aio.bindings.handoff_head(session_id)
            if owner != session_id or not is_latest():
                return True
            switched = await runner.async_session_store.switch_session(
                key, head, expected_session_id=entry.session_id, preserve_prompt_pin=False,
            )
            if switched is None:
                # A command such as /new won the route while this waited. Honor it.
                return True
            follow_hand_off(authority, entry.origin, key, authority.logical_owner(head), owner)
            runner._clear_conversation_scope(key, reason="resume")
            await runner.async_session_store.set_model_override(key, None)
            runner._evict_cached_agent(key)
    return True


async def mirror_viewer_prompt(authority, live, event, row):
    """Send a local client's visible prompt before its normal routed reply."""
    from gateway.config import Platform
    from gateway.owner_identity import host_owner_subject, same_owner
    from gateway.session_operator import is_viewer_input

    payload = row["payload"]
    if (
        live.source.platform != Platform("photon") or live.detached or event.internal
        or not is_viewer_input(row) or any(
            payload.get(key) for key in ("finite", "unattended", "hermes_launched", "kanban_card_v1")
        )
        or not same_owner(host_owner_subject(), row["principal_id"])
        or not isinstance(event.text, str) or not event.text.strip() or not enabled(authority)
    ):
        return
    runner = authority.runner
    try:
        entry = await asyncio.to_thread(owner_route, runner)
        if entry is None or entry.session_key != live.route:
            return
        if authority.logical_owner(entry.session_id) != authority.logical_owner(row["session_id"]):
            return
        adapter = runner._adapter_for_source(event.source)
        if adapter is not None:
            result = await asyncio.wait_for(
                adapter.send(event.source.chat_id, f"You (Hermes app):\n{event.text}"), 5
            )
            if not result.success:
                logger.warning("Photon viewer prompt delivery failed")
    except Exception:
        logger.warning("Photon viewer prompt delivery unavailable", exc_info=True)
