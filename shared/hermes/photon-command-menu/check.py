"""Bounded offline checks against copies of the installed Hermes and bridge sources."""

import ast
import asyncio
import contextlib
import importlib.util
import logging
import re
import sqlite3
import sys
from pathlib import Path
from threading import Lock
from types import ModuleType, SimpleNamespace
from typing import Any, Optional


def methods(path, class_name, names, namespace):
    tree = ast.parse(path.read_text())
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name)
    nodes = [node for node in cls.body if getattr(node, "name", None) in names]
    assert len(nodes) == len(names), names
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)
    return {name: namespace[name] for name in names}


def load_bridge(path):
    spec = importlib.util.spec_from_file_location("offline_bridge", path / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def registry(path):
    tree = ast.parse(path.read_text())
    registry = next(node.value for node in tree.body if isinstance(node, ast.AnnAssign)
                    and node.target.id == "COMMAND_REGISTRY")
    commands = {}
    for node in registry.elts:
        name = ast.literal_eval(node.args[0])
        definition = SimpleNamespace(name=name)
        commands[name] = definition
        for keyword in node.keywords:
            if keyword.arg == "aliases":
                commands.update(dict.fromkeys(ast.literal_eval(keyword.value), definition))
    module = ModuleType("hermes_cli.commands")
    module.resolve_command = commands.get
    module.is_gateway_known_command = lambda name: name in commands or name == "modle"
    module.retired_command = lambda name: "new" if name == "resett" else None
    sys.modules[module.__name__] = module
    return commands


def load_route_lock(path):
    tree = ast.parse(path.read_text())
    keyed_turn = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef)
                      and node.name == "keyed_turn")
    module = ModuleType("gateway.session_authority")
    module.__dict__.update(asyncio=asyncio, contextlib=contextlib)
    exec(compile(ast.Module(body=[keyed_turn], type_ignores=[]), str(path), "exec"), module.__dict__)
    sys.modules[module.__name__] = module
    authorities = ModuleType("gateway.session_authorities")
    authorities.active_authority = lambda runner: getattr(runner, "authority", None)
    sys.modules[authorities.__name__] = authorities
    return module.keyed_turn


def event(text, user="owner", chat="home", kind="dm", raw=None):
    result = SimpleNamespace(
        text=text, internal=False, allow_gateway_control=True, user_id=user,
        raw_message=raw or {"sender": {"id": user}},
        source=SimpleNamespace(platform=SimpleNamespace(value="photon"), user_id=user,
                               chat_id=chat, chat_type=kind, thread_id=None, is_bot=False, profile=None),
    )
    result.get_command = lambda: result.text.split()[0][1:].lower() if result.text.startswith("/") else None
    result.get_command_args = lambda: result.text.partition(" ")[2]
    return result


class Gateway:
    _PHOTON_COMMAND_MENU_COMPAT = 1

    def __init__(self):
        self.entry = object()
        self.reset_count = 0
        self.denied = None
        self.quick_command = None
        self.outcome = SimpleNamespace(success=True, message_id="poll", raw_response=None)
        self.session_store = SimpleNamespace(lookup_by_session_key=lambda _: self.entry)
        self.config = SimpleNamespace(
            get_home_channel=lambda _: SimpleNamespace(chat_id="home"),
            platforms=SimpleNamespace(get=lambda _: SimpleNamespace(enabled=True)),
        )

    def _is_user_authorized_for_source(self, source):
        return source.user_id == "owner"

    def _under_authorization_profile(self, source, check):
        return check()

    def _resume_caller_is_admin(self, source):
        return source.user_id == "owner"

    def _hm_quick_command(self, command):
        return command, {} if self.quick_command == command else None

    async def _slash_access_reply(self, source, command, args):
        return self.denied

    def _delivery_adapter_for(self, source):
        return self

    def _route_stop_epoch(self, key):
        return 0

    async def _sidecar_send_poll(self, chat, title, options):
        self.poll_title = title
        return self.outcome

    async def _hm_command_hooks(self, *args):
        return False, None, None

    async def _handle_reset_command(self, event, *, expected_entry):
        assert expected_entry is self.entry
        assert event.text == "/new"
        self.reset_count += 1
        return "Reset"

    async def _hm_pending_reply_intercepts(self, *args):
        return None

    def _mute_drops(self, event):
        return False

    async def _run_in_executor_with_context(self, function, command):
        return command != "nwe"


async def check_menu(bridge, root):
    menu = bridge._command_menu
    menu.owner = lambda: "owner"
    menu.home = lambda: (object(), "home")
    menu.same_chat = lambda chat, home: chat == home
    methods_found = methods(root / "gateway/run_inbound.py", "GatewayInboundMixin",
                            ["_hm_pre_turn_intercepts"],
                            {"MessageEvent": Any, "SessionSource": Any, "Optional": Optional})
    Gateway._hm_pre_turn_intercepts = methods_found["_hm_pre_turn_intercepts"]
    gateway = Gateway()

    async def dispatch(message):
        decision = await bridge._inbound(event=message, gateway=gateway)
        if decision:
            return decision["action"]
        return await gateway._hm_pre_turn_intercepts(message, message.source, "key", False)

    def vote(title, option="Confirm new session", *, user="owner", selected=True):
        return event(option, user=user, raw={
            "sender": {"id": user},
            "content": {"type": "poll_option", "pollTitle": title, "title": option, "selected": selected},
        })

    assert await dispatch(event("/new release triage")) == (False, None)
    assert await dispatch(event("/reset")) == (False, None)
    assert await dispatch(event("/compact --preview")) == (False, None)
    assert await dispatch(event("/new", user="guest")) == (False, None)
    assert await dispatch(event("/new", chat="other")) == (False, None)
    assert await dispatch(event("/new", kind="group")) == (False, None)
    gateway.denied = "Denied"
    assert await dispatch(event("/new")) == (True, "Denied")
    gateway.denied = None
    assert await dispatch(event("/new")) == (True, None)
    old = gateway.poll_title
    assert await dispatch(event("Confirm new session")) == (False, None)
    assert await dispatch(vote(old, user="guest")) == "skip"
    assert await dispatch(vote(old, selected=False)) == (True, None)
    assert await dispatch(event("/new")) == (True, None)
    current = gateway.poll_title
    assert current != old
    assert await dispatch(vote(old)) == (True, "This poll is no longer active. Send /new to open another.")
    assert (await dispatch(vote(current, "Cancel new session")))[1].startswith("Cancelled")
    assert await dispatch(event("/new")) == (True, None)
    gateway.entry = object()
    assert (await dispatch(vote(gateway.poll_title)))[1].startswith("This poll is no longer active")
    assert await dispatch(event("/new")) == (True, None)
    assert await dispatch(vote(gateway.poll_title)) == (True, "Reset")
    assert (await dispatch(vote(gateway.poll_title)))[1].startswith("This poll is no longer active")
    assert gateway.reset_count == 1
    print("owner poll, cancel, stale/replayed vote, and native routing passed")

    gateway.outcome = SimpleNamespace(success=False, message_id=None, raw_response=None)
    assert (await dispatch(event("/new")))[1].startswith("Poll delivery could not be confirmed")
    assert menu.pending is None
    gateway.outcome.raw_response = {"poll_rejected_before_send": True}
    reply = (await dispatch(event("/new")))[1]
    number, token = reply.splitlines()[1].split(" — ")[0].split()
    assert number == "1"
    assert (await dispatch(vote(gateway.poll_title)))[1].startswith("This poll is no longer active")
    assert await dispatch(event(f"1 {token}")) == (True, "Reset")
    assert gateway.reset_count == 2
    print("numbered fallback and ambiguous outcome passed")

    assert "/compact --preview" in (await dispatch(event("/help")))[1]
    assert await dispatch(event("/help model")) == (False, None)
    assert (await dispatch(event("/comapct with args")))[1].startswith("Did you mean /compact?")
    assert await dispatch(event("/modle")) == (False, None)
    assert await dispatch(event("/resett")) == (False, None)
    assert await dispatch(event("/nwe")) == (False, None)
    gateway.quick_command = "comapct"
    assert await dispatch(event("/comapct")) == (False, None)
    assert gateway.reset_count == 2
    print("owner help and suggestion-only handling passed")

    keyed_turn = load_route_lock(root / "gateway/session_authority.py")
    gateway.authority = SimpleNamespace(_route_turns={})
    gateway.outcome = SimpleNamespace(success=True, message_id="poll", raw_response=None)
    assert await dispatch(event("/new")) == (True, None)
    table = gateway.authority._route_turns
    async with keyed_turn(table, "key"):
        confirming = asyncio.create_task(dispatch(vote(gateway.poll_title)))
        await asyncio.sleep(0)
        assert table["key"][1] == 2 and gateway.reset_count == 2
        gateway.entry = object()  # Auto-follow switches first while holding the same lock.
    assert (await confirming)[1].startswith("This poll is no longer active")
    assert gateway.reset_count == 2 and not table

    assert await dispatch(event("/new")) == (True, None)
    entered, release = asyncio.Event(), asyncio.Event()
    old = gateway.entry

    async def reset(message, *, expected_entry):
        assert expected_entry is old
        entered.set()
        await release.wait()
        gateway.entry = object()
        return "Reset"

    async def follow():
        async with keyed_turn(table, "key"):
            assert gateway.entry is not old  # Auto-follow's old-route compare would refuse.

    gateway._handle_reset_command = reset
    confirming = asyncio.create_task(dispatch(vote(gateway.poll_title)))
    await entered.wait()
    following = asyncio.create_task(follow())
    await asyncio.sleep(0)
    assert table["key"][1] == 2 and not following.done()
    release.set()
    assert await confirming == (True, "Reset")
    await following
    assert not table
    print("confirmed reset and automatic follow serialize in both orders")


def install_owner_predicate(root):
    adapter_path = root / "plugins/platforms/photon/adapter.py"
    predicate = next(node for node in ast.parse(adapter_path.read_text()).body
                     if isinstance(node, ast.FunctionDef) and node.name == "is_owner_command_menu_dm")
    adapter = ModuleType("plugins.platforms.photon.adapter")
    adapter.__dict__.update(MessageEvent=Any, re=re,
                            PhotonAdapter=SimpleNamespace(_normalize_chat_key=str.lower),
                            _get_scoped_secret=lambda name, default=None: {
                                "PHOTON_ALLOWED_USERS": "owner"
                            }.get(name, default))
    exec(compile(ast.Module(body=[predicate], type_ignores=[]), str(adapter_path), "exec"), adapter.__dict__)
    sys.modules[adapter.__name__] = adapter


async def check_review_fixes(bridge):
    gateway = Gateway()
    for text, user, chat, kind, platform, expected in [
        ("/new", "owner", "HOME", "dm", "photon", (True, "Photon session confirmation is unavailable.")),
        ("/new Named", "owner", "home", "dm", "photon", (False, None)),
        ("/new", "owner", "other", "dm", "photon", (False, None)),
        ("/new", "guest", "home", "dm", "photon", (False, None)),
        ("/new", "owner", "home", "group", "photon", (False, None)),
        ("/new", "owner", "home", "dm", "telegram", (False, None)),
    ]:
        message = event(text, user=user, chat=chat, kind=kind)
        message.source.platform.value = platform
        # Omit the bridge hook completely.
        assert await gateway._hm_pre_turn_intercepts(message, message.source, "key", False) == expected
    assert gateway.reset_count == 0
    print("missing bridge blocks only bare owner Photon /new")

    owner = ModuleType("gateway.owner_identity")
    owner.host_owner_subject = lambda: "host-owner"
    owner.same_owner = lambda stored, subject: stored == subject
    sys.modules[owner.__name__] = owner
    with contextlib.closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE sessions (
            id, title, source, created_source, profile_name, user_id, archived, hidden,
            model_config, parent_session_id, end_reason, model, last_activity_at, started_at
        )""")
        for key, created, source, principal, profile, hidden, archived, meta in [
            ("a", "cli", "local", "host-owner", "default", 0, 0, "{}"),
            ("b", "tui", "local", "host-owner", "default", 0, 0, "{}"),
            ("c", "desktop", "gui", "host-owner", "default", 0, 0, "{}"),
            ("d", "desktop", "local", "another-owner", "default", 0, 0, "{}"),
            ("e", "desktop", "local", "host-owner", "other", 0, 0, "{}"),
            ("f", "desktop", "local", "host-owner", "default", 1, 0, "{}"),
            ("0", "desktop", "local", "host-owner", "default", 0, 1, "{}"),
            ("1", "desktop", "local", "host-owner", "default", 0, 0, '{"_worker_from": "other"}'),
            ("2", "desktop", "local", None, "default", 0, 0, "{}"),
        ]:
            db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                "local-" + key * 64, key, source, created, profile, principal, archived, hidden,
                meta, None, None, "model", 1, 1,
            ))
        legacy = "20261212_090000_abcdef"
        db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            legacy, "Legacy", "cli", "cli", "default", None, 0, 0, "{}", None, None, "model", 1, 1,
        ))
        desktop = "local-" + "c" * 64
        assert {row["id"] for row in bridge._sessions(db)} == {
            "local-" + "a" * 64, "local-" + "b" * 64, desktop, legacy
        }
        bridge._owner = lambda: "owner"
        bridge._home = lambda: (object(), "home")
        bridge._same_chat = lambda chat, home: chat == home
        bridge._route_session = lambda *args: None
        bridge._db = lambda: SimpleNamespace(execute=db.execute, close=lambda: None)
        bridge._last_message = lambda conn, sid: "Preview for " + sid
        delivered = []

        async def reply(gateway, event, message):
            delivered.append(message)
            return True

        bridge._reply = reply
        gateway._resume_caller_is_admin = lambda _: False
        assert (await bridge._inbound(event=event("/session c"), gateway=gateway))["action"] == "skip"
        assert not delivered
        gateway._resume_caller_is_admin = lambda _: True
        assert await bridge._inbound(event=event("/session c"), gateway=gateway) == {
            "action": "rewrite", "text": f"/resume {desktop} --all",
        }
        assert len(delivered) == 1 and desktop in delivered[0]
    print("owner local history picker preserves cross-origin authorization and native resume")


def check_footer(bridge):
    row = {"id": "local-" + "a" * 64, "created_source": "desktop", "source": "local",
           "profile_name": "default", "archived": False, "hidden": False,
           "title": "Desktop session", "model_config": "{}"}
    active = row["id"]
    bridge._route_session = lambda *args: active
    bridge._owner = lambda: "owner"
    bridge._home = lambda: (object(), "home")
    bridge._db = lambda: SimpleNamespace(execute=lambda *args: SimpleNamespace(fetchone=lambda: row),
                                         close=lambda: None)
    bridge._reasoning = lambda _: "high"
    bridge._begin(row["id"], "turn", "photon")
    reply = bridge._photon_final(row["id"], "turn", "photon", "Result", "model")
    assert reply.count("Result") == 1 and reply.count("Elapsed:") == 1
    bridge._final(row["id"], "turn", "photon", "Result", "model")
    assert not bridge._turns[(row["id"], "turn")].get("primary")
    assert "text" not in bridge._turns[(row["id"], "turn")]
    for change in ({"hidden": True}, {"archived": True}, {"profile_name": "other"},
                   {"model_config": '{"_delegate_from": "other"}'}, {"id": "local-" + "a" * 16},
                   {"created_source": "api"}):
        assert not bridge.linked_local_row(row | change)
    active = "other-session"
    assert bridge._photon_final(row["id"], "turn", "photon", "Result", "model") is None
    print("canonical linked Desktop footer and delivery separation passed")


def check_storage(root):
    function = methods(root / "gateway/session.py", "SessionStore", ["reset_session"],
                       {"Optional": Optional, "SessionEntry": Any})["reset_session"]
    stale = SimpleNamespace(_lock=Lock(), _entry_locked=lambda key: object())
    assert function(stale, "key", expected_entry=object()) is None
    print("atomic route mismatch leaves the newly active entry untouched")


async def check_adapter(root):
    source = root / "plugins/platforms/photon/adapter.py"

    class SidecarError(Exception):
        retryable = False
        error_class = "sidecar_error"

        def __init__(self, status_code, error):
            self.status_code = status_code
            self.error = error

    adapter_methods = methods(source, "PhotonAdapter", ["_dispatch_inbound", "_post_send"], {
        "Any": Any, "Optional": Optional, "SendResult": SimpleNamespace, "MessageEvent": SimpleNamespace,
        "MessageType": SimpleNamespace(TEXT="text"), "_parse_timestamp": lambda _: None,
        "logger": logging.getLogger("offline"), "re": re, "PhotonSidecarError": SidecarError,
    })
    observed = []

    async def inline(message):
        observed.append(("inline", message.raw_message, message._photon_command_poll))

    async def normal(message):
        observed.append(("normal", message.raw_message, False))

    def raises(exc):
        async def fail(*args):
            raise exc
        return fail

    adapter = SimpleNamespace(
        _is_recent_richlink_preview=lambda *args: False, _record_last_inbound=lambda *args: None,
        build_source=lambda **kwargs: SimpleNamespace(**kwargs), _drop_unresolved=lambda _: False,
        _dispatch_inline_reply=inline, handle_message=normal,
    )
    choice = {"type": "poll_option", "title": "Confirm new session", "selected": True,
              "pollTitle": "Start a new Hermes session? [" + "a" * 32 + "]"}
    changes = [
        ("inline", choice, True),
        ("inline", {"type": "text", "text": "1 new-" + "a" * 32}, True),
        ("normal", choice | {"pollTitle": "An unrelated poll"}, False),
    ]
    for mode, content, is_control in changes:
        raw = {"space": {"id": "home", "type": "dm"}, "sender": {"id": "owner"}, "content": content}
        await adapter_methods["_dispatch_inbound"](adapter, raw)
        assert observed[-1] == (mode, raw, is_control)
    assert len(observed) == len(changes)
    for failure, is_known in [(SidecarError(404, "not found"), True),
                              (SidecarError(500, "not found"), False), (TimeoutError(), False)]:
        adapter._sidecar_call = raises(failure)
        result = await adapter_methods["_post_send"](adapter, "/send-poll", {}, structured=True)
        assert ((getattr(result, "raw_response", None) or {}).get("poll_rejected_before_send") is True) == is_known
    print("adapter preserves vote identity, bypasses text merging, and classifies poll rejection")


if __name__ == "__main__":
    stage = Path(sys.argv[1])
    native = registry(stage / "hermes/hermes_cli/commands.py")
    assert native["compact"].name == "compress"
    assert native["reset"].name == "new"
    load_route_lock(stage / "hermes/gateway/session_authority.py")
    bridge = load_bridge(stage / "bridge")
    install_owner_predicate(stage / "hermes")
    asyncio.run(check_adapter(stage / "hermes"))
    asyncio.run(check_menu(bridge, stage / "hermes"))
    asyncio.run(check_review_fixes(bridge))
    check_footer(bridge)
    check_storage(stage / "hermes")
