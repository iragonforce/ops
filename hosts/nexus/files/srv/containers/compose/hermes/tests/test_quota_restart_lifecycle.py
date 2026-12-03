"""Exercise signed ingress, the gateway turn and receipt store across offline restarts."""

import asyncio
import hashlib
import hmac
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

if not Path("/opt/hermes/gateway").is_dir():
    pytest.skip("Run the quota tests in the offline Hermes candidate image.", allow_module_level=True)

from gateway.config import GatewayConfig, Platform, PlatformConfig
from gateway.control_socket import GatewayControlServer
from gateway.platforms.api_server_store import authority_store
from gateway.platforms.base import SendResult
from gateway.platforms.event import MessageEvent, MessageType
from gateway.platforms.webhook import WebhookAdapter
from gateway.run import GatewayRunner
from gateway.run_runtime import initialize_gateway_runtime
from gateway.runtime_ownership import process_ownership
from gateway.session_results import execution_result

_SECRET = "disposable-fixture-secret"
_ROUTE = "quota-acceptance"
_DELIVERY_ID = "held-on-restart"


async def _until(predicate):
    async with asyncio.timeout(8):
        while not predicate():
            await asyncio.sleep(0.01)


def _request():
    body = b'{"event_type":"status"}'
    timestamp = str(int(time.time()))
    digest = hmac.new(_SECRET.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return SimpleNamespace(
        method="POST", match_info={"route_name": _ROUTE}, content_length=len(body),
        headers={"X-Webhook-Signature-V2": digest, "X-Webhook-Timestamp": timestamp, "X-Request-ID": _DELIVERY_ID},
        read=AsyncMock(return_value=body),
    )


@pytest.fixture
def reserved_home(tmp_path):
    process_ownership.reserve([tmp_path])
    try:
        yield tmp_path
    finally:
        process_ownership.release(tmp_path)


async def _start_runner(monkeypatch, home):
    monkeypatch.setenv("HERMES_HOME", str(home))
    config = GatewayConfig(
        platforms={Platform.WEBHOOK: PlatformConfig(enabled=True, extra={
            "host": "127.0.0.1", "port": 0,
            "routes": {_ROUTE: {"secret": _SECRET, "deliver": "log", "prompt": "Read-only status"}},
        })}, sessions_dir=home / "sessions",
    )
    runner = GatewayRunner(config)

    def create_adapter(platform, platform_config):
        assert platform == Platform.WEBHOOK
        adapter = WebhookAdapter(platform_config)
        adapter.gateway_runner = runner
        adapter.connect = AsyncMock(return_value=True)
        adapter.disconnect = AsyncMock()
        adapter._deliver_to = AsyncMock(return_value=SendResult(success=True))
        return adapter

    monkeypatch.setattr(runner, "_create_adapter", create_adapter)
    monkeypatch.setattr(runner, "_start_secondary_profile_adapters", AsyncMock(return_value=0))
    monkeypatch.setattr(runner, "_start_startup_warmup", lambda: None)
    monkeypatch.setattr(runner, "_await_startup_boot_sends", AsyncMock())
    monkeypatch.setattr(runner, "_send_session_db_warning_notifications", AsyncMock())
    photon = SimpleNamespace(value="photon")
    runner._served_home_channel_transports = lambda: [
        (None, photon, None, SimpleNamespace(chat_id="offline-photon-home"), object()),
    ]
    runner._send_home_channel_message = AsyncMock(return_value=True)
    await initialize_gateway_runtime(runner)
    runner.session_control_server = GatewayControlServer(home)
    assert await runner.start()
    return runner


def _provider_result(kwargs, *, failure=False):
    history = kwargs["history"]
    row = {"role": "user", "content": kwargs["message"],
           "display_metadata": kwargs["persist_user_display_metadata"]}
    if kwargs.get("persist_user_display_kind"):
        row["display_kind"] = kwargs["persist_user_display_kind"]
    answer = "Fixture provider quota reached" if failure else "QUOTA_RESUMED"
    result = {"agent_persisted": False, "completed": not failure, "failed": failure,
              "messages": [*history, row, {"role": "assistant", "content": answer}],
              "final_response": answer, "history_offset": len(history)}
    if failure:
        result.update(failure_reason="rate_limit", failure_resets_at=time.time() + 120)
    captured = execution_result.get()
    if captured is not None:
        captured["result"] = result
    return result


def _original(runner):
    store = authority_store(runner.session_authority)
    rows = store.admissions.match(request_id=_DELIVERY_ID)
    assert len(rows) == 1
    row = rows[0]
    entry = runner.session_store.lookup_by_session_key(row.payload["native_text_v1"]["route"])
    return store, row, entry


async def _admit_and_hold(runner):
    async def limited(**kwargs):
        return _provider_result(kwargs, failure=True)

    runner._run_agent = AsyncMock(side_effect=limited)
    adapter = runner.adapters[Platform.WEBHOOK]
    assert (await adapter._handle_webhook(_request())).status == 202
    await _until(lambda: not adapter._background_tasks)
    store, row, entry = _original(runner)
    assert row.status == "terminal"
    assert runner._run_agent.await_count == 1
    assert entry.metadata.get("quota_recovery", {}).get("status") == "waiting"
    assert store.sessions.get(entry.session_id).ended_at is None
    assert await runner._schedule_due_quota_recoveries() == 0
    assert adapter._deliver_to.await_count == 1
    return adapter, store, row, entry


def _make_due(runner, entry):
    hold = {**entry.metadata["quota_recovery"], "due_at": time.time() - 1}
    assert runner.session_store.set_quota_recovery(entry.session_key, entry.session_id, hold)
    return hold


@pytest.mark.asyncio
async def test_signed_webhook_receipt_holds_across_restarts_then_closes_once(monkeypatch, reserved_home):
    first = await _start_runner(monkeypatch, reserved_home)
    try:
        adapter, store, original, entry = await _admit_and_hold(first)
        key, sid = entry.session_key, entry.session_id
        assert (await adapter._handle_webhook(_request())).status == 200
        assert store.sessions.get(sid).ended_at is None
        assert first._run_agent.await_count == 1
        assert first._send_home_channel_message.await_args.args[3].startswith("Hermes suspended this session")
    finally:
        await first.stop()

    second = await _start_runner(monkeypatch, reserved_home)
    try:
        store, row, entry = _original(second)
        assert row == original
        assert (entry.session_key, entry.session_id) == (key, sid)
        assert entry.metadata["quota_recovery"]["status"] == "waiting"
        assert store.sessions.get(sid).ended_at is None
        adapter = second.adapters[Platform.WEBHOOK]
        assert not adapter._delivery_info

        async def recovered(**kwargs):
            assert kwargs["session_id"] == sid
            assert kwargs["source"].chat_id == entry.origin.chat_id
            assert "continue the last unfinished user request" in kwargs["message"]
            assert any(m.get("content") == "Read-only status" for m in kwargs["history"])
            return _provider_result(kwargs)

        second._run_agent = AsyncMock(side_effect=recovered)
        _make_due(second, entry)
        assert sum(await asyncio.gather(*(second._schedule_due_quota_recoveries() for _ in range(3)))) == 1
        await _until(lambda: store.sessions.get(sid).ended_at is not None)
        second._run_agent.assert_awaited_once()
        assert store.sessions.get(sid).end_reason == "webhook_complete"
        assert store.admissions.get(admission_id=original.admission_id) == original
        assert second.session_store.get_session_metadata(key, "quota_recovery") is None
        assert await second._schedule_due_quota_recoveries() == 0
        assert adapter._deliver_to.await_count == 1
        assert "QUOTA_RESUMED" in adapter._deliver_to.await_args.args[2]
        assert second._send_home_channel_message.await_args.args[3] == (
            "Hermes recovered provider access and continued the suspended session.")
        assert (await adapter._handle_webhook(_request())).status == 200
        second._run_agent.assert_awaited_once()
    finally:
        await second.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("hazard", ["ended", "expired", "missing_input", "route_removed", "adapter_unavailable",
                                     "route_permissions", "route_secret", "approval", "uncertain_effect",
                                     "approval_policy", "newer_input", "unverified_receipt"])
async def test_held_webhook_fails_closed_at_the_scheduler(monkeypatch, reserved_home, hazard):
    runner = await _start_runner(monkeypatch, reserved_home)
    try:
        adapter, store, _row, entry = await _admit_and_hold(runner)
        key, sid = entry.session_key, entry.session_id
        hold = _make_due(runner, entry)
        from approval import gate
        if hazard == "ended":
            store.sessions.end(sid, "cancelled")
        elif hazard == "expired":
            hold["expires_at"] = time.time() - 1
        elif hazard == "missing_input":
            hold["input_owner"] = "different-input"
        elif hazard == "route_removed":
            adapter._routes.pop(_ROUTE)
        elif hazard == "adapter_unavailable":
            monkeypatch.setattr(runner, "_delivery_adapter_for", lambda _source: None)
        elif hazard == "route_permissions":
            adapter._routes[_ROUTE]["toolsets"] = ["terminal"]
        elif hazard == "route_secret":
            adapter._routes[_ROUTE]["secret"] = "rotated-fixture-secret"
        elif hazard == "approval":
            monkeypatch.setitem(gate._gateway_queues, key, [object()])
        elif hazard == "approval_policy":
            entry.yolo = True
        elif hazard == "unverified_receipt":
            hold.pop("webhook_admission_id")
        elif hazard == "newer_input":
            await runner.async_session_store.append_to_transcript(sid, {
                "role": "user", "content": "another test task", "display_metadata": {
                    "gateway_input_owner": "another-input"},
            })
        elif hazard == "uncertain_effect":
            await runner.async_session_store.append_to_transcript(sid, {
                "role": "assistant", "tool_calls": [{"id": "t1", "function": {"name": "terminal", "arguments": "{}"}}],
            })
            await runner.async_session_store.append_to_transcript(sid, {
                "role": "tool", "tool_call_id": "t1", "content": "unknown", "effect_disposition": "unknown",
            })
        assert runner.session_store.set_quota_recovery(key, sid, hold)
        try:
            assert await runner._schedule_due_quota_recoveries() == 0
            assert runner._run_agent.await_count == 1
            assert runner.session_store.get_session_metadata(key, "quota_recovery")["status"] == "review"
        finally:
            if hazard == "approval":
                gate._gateway_queues.pop(key, None)
    finally:
        await runner.stop()


@pytest.mark.asyncio
async def test_interrupted_claim_goes_to_review_across_process_restart(monkeypatch, reserved_home):
    first = await _start_runner(monkeypatch, reserved_home)
    try:
        _adapter, _store, _row, entry = await _admit_and_hold(first)
        key, sid = entry.session_key, entry.session_id
        _make_due(first, entry)
        with ThreadPoolExecutor(max_workers=8) as pool:
            claims = list(pool.map(
                lambda n: first.session_store.claim_quota_recovery(key, sid, time.time(), f"claim-{n}"),
                range(16),
            ))
        assert claims.count(True) == 1
        assert await first._schedule_due_quota_recoveries() == 0
    finally:
        await first.stop()

    second = await _start_runner(monkeypatch, reserved_home)
    second._run_agent = AsyncMock()
    try:
        assert second.session_store.get_session_metadata(key, "quota_recovery") == {
            "status": "review", "reason": "interrupted_claim", "attempts": 1,
        }
        assert await second._schedule_due_quota_recoveries() == 0
        second._run_agent.assert_not_awaited()
        store, _row, _entry = _original(second)
        assert store.sessions.get(sid).ended_at is None
    finally:
        await second.stop()


@pytest.mark.asyncio
async def test_hold_refuses_an_unclaimed_strict_internal_wake(monkeypatch, reserved_home):
    runner = await _start_runner(monkeypatch, reserved_home)
    try:
        adapter, _store, _row, entry = await _admit_and_hold(runner)
        key, sid = entry.session_key, entry.session_id
        _make_due(runner, entry)
        assert runner.session_store.claim_quota_recovery(key, sid, time.time(), "not-in-this-event")
        event = MessageEvent(text="test unrelated internal wake", message_type=MessageType.TEXT,
                             source=entry.origin, internal=True, metadata={
                                 "gateway_session_key": key, "gateway_session_id": sid,
                                 "gateway_session_strict": True,
                             })
        await runner._run_startup_resume_event(adapter, event, key)
        assert runner._run_agent.await_count == 1
        assert runner.session_store.get_session_metadata(key, "quota_recovery")["status"] == "resuming"
    finally:
        await runner.stop()
