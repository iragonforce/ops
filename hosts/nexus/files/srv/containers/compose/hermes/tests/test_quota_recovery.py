"""Simulated quota holds, durable routing and fail-closed replay decisions."""

from pathlib import Path

import pytest

if not Path("/opt/hermes/gateway").is_dir():
    pytest.skip("Run the quota tests in the offline Hermes candidate image.", allow_module_level=True)

from gateway.quota_recovery import recoverable_history, recovery_decision


def _failure(reason="rate_limit", **other):
    return {"failed": True, "failure_reason": reason, **other}


def _read_history():
    return [
        {"role": "user", "content": "Check the status"},
        {"role": "assistant", "tool_calls": [{"id": "read1", "function": {"name": "read_file"}}]},
        {"role": "tool", "tool_call_id": "read1", "content": "done"},
        {"role": "assistant", "content": "Provider quota reached"},
    ]


def test_provider_reset_and_bounded_retry_without_provider_requests():
    first = recovery_decision(_failure(failure_resets_at=2000), now=1000)
    assert first == {"status": "waiting", "reason": "rate_limit", "attempts": 1, "due_at": 2000}
    assert recovery_decision(_failure(), first, now=1001)["due_at"] == 1121
    assert recovery_decision(_failure(failure_resets_at=1005), now=1000)["due_at"] == 1030
    record = None
    for _ in range(5):
        record = recovery_decision(_failure(), record, now=1000)
    assert record == {"status": "terminal", "reason": "rate_limit", "attempts": 5}


def test_provider_error_categories_are_not_conflated():
    assert recovery_decision(_failure("transport"), now=1000) is None
    assert recovery_decision(_failure("authentication"), now=1000) is None
    assert recovery_decision({"failed": False, "failure_reason": "rate_limit"}, now=1000) is None
    assert recovery_decision(_failure("billing"), now=1000)["status"] == "terminal"
    assert recovery_decision(_failure("billing", failure_resets_at=2200), now=1000)["due_at"] == 2200
    assert recovery_decision(_failure("billing_unverified"), now=1000)["status"] == "terminal"
    assert recovery_decision(_failure("upstream_rate_limit"), now=1000)["status"] == "waiting"
    assert recovery_decision(_failure(partial=True), now=1000)["status"] == "terminal"


def test_unreconciled_external_effects_and_approvals_are_not_replayed():
    assert recoverable_history(_read_history())
    for name in ("terminal", "browser_exec", "mcp__unifi__change", "patch", "clarify"):
        history = _read_history()
        history[1]["tool_calls"][0]["function"]["name"] = name
        assert not recoverable_history(history)
    history = _read_history()
    history.pop(2)
    assert not recoverable_history(history)
    history = _read_history()
    history[2]["effect_disposition"] = "unknown"
    assert not recoverable_history(history)
    history = _read_history()
    history.append({"role": "tool", "tool_call_id": "unowned", "content": "unexpected"})
    assert not recoverable_history(history)
