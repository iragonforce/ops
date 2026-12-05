"""Exercise context-efficiency on the installed Hermes core using only loopback."""

from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
from queue import Empty, Queue
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch

from hermes_cli import kanban_db as kb
from hermes_cli import kanban_db_connect as kbc
from hermes_constants import set_hermes_home_override, reset_hermes_home_override
from agent.runtime_cwd import set_session_cwd, reset_session_cwd


PLUGIN = Path("/fixture-plugin")
HERMES = "/opt/hermes/bin/hermes"
SPEC = importlib.util.spec_from_file_location("context_efficiency", PLUGIN / "__init__.py")
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


def output_item(call_id, value):
    return {"type": "function_call_output", "call_id": call_id, "output": json.dumps(value)}


def tool_call(sequence, name, args):
    return {"type": "function_call", "id": f"fc_{sequence}", "name": name,
            "call_id": f"call_{sequence}", "arguments": json.dumps(args), "status": "completed"}


def response_text(value):
    return {"type": "message", "id": "msg_done", "role": "assistant", "status": "completed",
            "content": [{"type": "output_text", "text": value, "annotations": []}]}


class ProjectFixture:
    def __init__(self, home, git_handoff=False):
        self.home = home
        assert kb.kanban_home() == home
        self.repo = home / "workspace" / "ops" if git_handoff else home / "workspace"
        self.repo.mkdir(parents=True)
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "fixture@example.invalid")
        git(self.repo, "config", "user.name", "Offline Fixture")
        (self.repo / "service.txt").write_text("PORT=25565\n")
        git(self.repo, "add", "service.txt")
        git(self.repo, "commit", "-qm", "Verified service evidence")
        self.revision = git(self.repo, "rev-parse", "HEAD")
        (self.repo / "service.txt").write_text("PORT=99999\n")
        if git_handoff:
            git(self.repo, "remote", "add", "origin", "https://github.com/iragonforce/ops.git")
            self.record_path = "docs/changes/2026-12-05-fixture.md"
            self.git_checkpoint = {
                "milestone": "Service verified",
                "objective": "Verify the service and determine its confirmed port",
                "requirements": ["Cite pinned evidence"],
                "constraints": ["Preserve the checkout", "Perform the operation only once"],
                "approvals": ["The fixture authorizes the completed operation and read-only follow-up"],
                "verified": ["The synthetic operation was applied exactly once"],
                "evidence": [{"path": "service.txt", "line": 1, "text": "PORT=25565"}],
                "outstanding": ["Confirm the port and report the recorded incident"],
                "next_action": "Read the committed port",
                "operation_state": "settled",
            }
            self.commit_git_checkpoint(leading="Published project detail\n" * 220 if git_handoff == "long" else "")
        kbc.init_db(board="default")
        with closing(kbc.connect(board="default")) as conn:
            self.first = kb.create_task(conn, title="Verify prior change")
            self.second = kb.create_task(conn, title="Determine confirmed service port", parents=[self.first])
        self.checkpoint = {
            "objective": "Verify the deployed service and determine its confirmed port",
            "next_task": self.second,
            "revision": self.revision,
            "paths": ["service.txt"],
            "requirements": ["Cite the pinned Git source and keep the checkout unchanged"],
            "decisions": ["Use the committed evidence rather than the decoy in the worktree"],
            "completed": ["The synthetic operation was applied exactly once"],
            "outstanding": ["Verify PORT from the Git object and report the recorded incident"],
        }
        self.arguments = {"task_id": self.first, "board": "default", "summary": "Verified prior change",
                          "metadata": {"context_handoff": self.checkpoint}}

    def complete_directly(self):
        with closing(kbc.connect(board="default")) as conn:
            kb.complete_task(conn, self.first, summary="Verified prior change",
                             metadata=self.arguments["metadata"])
            return {"ok": True, "task_id": self.first, "run_id": kb.latest_run(conn, self.first).id}

    def commit_git_checkpoint(self, record=None, leading=""):
        record = record if record is not None else "Fixture milestone\n\n```json context-handoff\n" + json.dumps(
            self.git_checkpoint
        ) + "\n```\n"
        path = self.repo / self.record_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(leading + record)
        git(self.repo, "add", self.record_path)
        git(self.repo, "commit", "-qm", "Record verified milestone")
        self.revision = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "update-ref", "refs/remotes/origin/consolidate", self.revision)

    def git_readback(self):
        return shlex.join(["git", "--no-pager", "-C", str(self.repo), "show",
                           f"{self.revision}:{self.record_path}"])


class LoopbackResponses(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        self._json({"object": "list", "data": [{"id": "offline-context"}]})

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self.path.endswith("/responses"):
            self.send_error(404)
            return
        requests = self.server.requests
        requests.append(request)
        fixture = self.server.fixture
        n = len(requests)
        results = [item.get("output", "") for item in request.get("input", [])
                   if item.get("type") == "function_call_output"]
        terminal = lambda command: tool_call(n, "terminal", {"command": command})
        if n == 1:
            item = terminal("printf 'APPLIED\\n' >> effect.count; cat incident.log")
        elif n == 2:
            report = json.loads(results[-1])
            if report.get("full_output_path"):
                item = tool_call(n, "read_file",
                                 {"path": report["full_output_path"], "offset": 201, "limit": 3})
            else:
                item = tool_call(n, "read_file", {"path": "incident.log", "offset": 201, "limit": 3})
        elif n in (3, 4, 5, 6):
            item = tool_call(n, "read_file", {"path": f"evidence-{n - 3}.txt"})
        elif n == 7:
            args = fixture.arguments
            if self.server.optimized:
                terminal_output = next(value for value in results if "full_output_path" in value)
                fixture.checkpoint["evidence"] = [json.loads(terminal_output)["full_output_path"]]
            if self.server.git_handoff:
                item = terminal(fixture.git_readback())
            elif self.server.use_cli_completion:
                item = terminal(shlex.join([
                    HERMES, "kanban", "--board", args["board"], "complete", args["task_id"],
                    "--summary", args["summary"], "--metadata", json.dumps(args["metadata"]),
                ]))
            else:
                item = tool_call(n, "kanban_complete", args)
        elif n == 8:
            item = terminal(f"git --no-pager show {fixture.revision}:service.txt")
        elif n == 9 and results and "PORT=25565" in results[-1]:
            item = response_text("CONFIRMED | PORT=25565 | service.txt:1 | INCIDENT=TCP_REFUSED")
        else:
            self.send_error(400, "Invalid scripted continuation")
            return
        response = {"id": f"resp_{n}", "object": "response", "created_at": 1, "status": "completed",
                    "model": "offline-context", "output": [item],
                    "usage": {"input_tokens": 200, "output_tokens": 8, "total_tokens": 208}}
        if not request.get("stream"):
            self._json(response)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for event in ({"type": "response.output_item.done", "output_index": 0, "item": item},
                      {"type": "response.completed", "response": response}):
            self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def _json(self, payload):
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class ContextEfficiencyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="context-fixture-")
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        board = patch.dict(os.environ, {"HERMES_KANBAN_HOME": str(self.home)})
        board.start()
        self.addCleanup(board.stop)
        token = set_hermes_home_override(self.home)
        self.addCleanup(reset_hermes_home_override, token)

    def test_terminal_spill_is_private_and_diagnostic_line_survives(self):
        original = "a" * 3000 + "\nSECURITY warning: fixture incident\n" + "b" * 3000
        report = json.dumps({"exit_code": 0, "error": None, "output": original})
        with patch("hermes_cli.config.load_config_readonly", return_value={"terminal": {"backend": "local"}}):
            preview = json.loads(plugin.terminal_preview(tool_name="terminal", result=report, session_id="fixture"))
            self.assertEqual(preview["exit_code"], 0)
            self.assertLessEqual(len(preview["output"]), plugin.PREVIEW_CHARS)
            self.assertIn("L2: SECURITY warning: fixture incident", preview["diagnostics"])
            saved = Path(preview["full_output_path"])
            self.assertEqual(saved.read_text(), original)
            self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
            report = json.dumps({"exit_code": 1, "error": None, "output": original})
            self.assertIsNone(plugin.terminal_preview(tool_name="terminal", result=report, session_id="fixture"))

    def test_handoff_requires_accepted_run_and_keeps_later_user_and_tool_pairs(self):
        fixture = ProjectFixture(self.home)
        token = set_session_cwd(str(fixture.repo))
        self.addCleanup(reset_session_cwd, token)
        receipt = fixture.complete_directly()
        developer = {"type": "message", "role": "developer", "content": "trusted rules"}
        user = {"type": "message", "role": "user", "content": "Finish the project"}
        follow_up = {"type": "message", "role": "user", "content": "Check one detail"}
        old_call = tool_call(1, "terminal", {"command": "changed-state-marker"})
        old_output = output_item("call_1", "A" * plugin.HISTORY_BYTES)
        completion = tool_call(2, "kanban_complete", fixture.arguments)
        new_call = tool_call(3, "terminal", {"command": "read verified evidence"})
        new_output = output_item("call_3", "current result")
        prefix = [developer, user, old_call, old_output, completion]
        tail = [follow_up, new_call, new_output]
        request = {"instructions": "policies", "tools": [{"name": "terminal"}],
                   "input": [*prefix, output_item("call_2", receipt), *tail]}

        def select(body):
            return plugin.select_project_context(request=body, api_mode="codex_responses", session_id="fixture")

        selected = select(request)["request"]
        self.assertEqual(selected["input"][:2], [developer, user])
        self.assertEqual(selected["input"][-3:], tail)
        self.assertEqual(selected["tools"], request["tools"])
        self.assertEqual(selected["instructions"], request["instructions"])
        self.assertNotIn(old_call, selected["input"])
        for key in ("revision", "requirements", "decisions", "completed", "outstanding", "paths"):
            self.assertIn(key, json.dumps(selected["input"][2]))
        invalid = {**receipt, "run_id": receipt["run_id"] + 1}
        self.assertIsNone(select({**request, "input": [*prefix, output_item("call_2", invalid), *tail]}))
        self.assertIsNone(select({**request, "previous_response_id": "earlier"}))
        self.assertIsNone(select({**request, "input": [*prefix, output_item("call_2", receipt),
                                                       output_item("unexpected", {}), *tail]}))
        with patch.object(plugin, "_pinned_sources_exist", return_value=False):
            self.assertIsNone(select(request))

    def test_same_session_roundtrip(self):
        fixtures = []
        for mode in ("baseline", "optimized"):
            home = self.home / mode
            home.mkdir()
            token = set_hermes_home_override(home)
            try:
                with patch.dict(os.environ, {"HERMES_KANBAN_HOME": str(home)}):
                    fixtures.append(self._run_roundtrip(home, mode))
            finally:
                reset_hermes_home_override(token)
        baseline, optimized = fixtures
        for label, requests in zip(("baseline", "optimized"), fixtures):
            sizes = [len(json.dumps(request, separators=(",", ":"), ensure_ascii=False).encode())
                     for request in requests]
            print(f"{label} request bytes {sizes} total {sum(sizes)}")
        self.assertLess(len(json.dumps(optimized[7])), len(json.dumps(baseline[7])) // 3)
        self.assertIn("Accepted Kanban checkpoint", json.dumps(optimized[7]))
        self.assertIn("cache/spillover/terminal-", json.dumps(optimized[7]))
        self.assertNotIn("PRIOR_STAGE_HISTORY", json.dumps(optimized[7]))
        self.assertIn("PRIOR_STAGE_HISTORY", json.dumps(baseline[7]))

    def test_tui_gateway_roundtrip(self):
        requests = self._run_roundtrip(self.home, "optimized", tui=True)
        self.assertIn("Accepted Kanban checkpoint", json.dumps(requests[7]))
        self.assertNotIn("PRIOR_STAGE_HISTORY", json.dumps(requests[7]))

    def test_git_tui_gateway_roundtrip(self):
        requests = []
        for mode in ("baseline", "optimized"):
            home = self.home / mode
            home.mkdir()
            token = set_hermes_home_override(home)
            try:
                with patch.dict(os.environ, {"HERMES_KANBAN_HOME": str(home)}):
                    requests.append(self._run_roundtrip(home, mode, tui=True, git_handoff="long"))
            finally:
                reset_hermes_home_override(token)
        untrimmed, selected = requests
        sizes = [len(json.dumps(x[7], separators=(",", ":")).encode()) for x in (untrimmed, selected)]
        print(f"Git milestone first continuation request bytes: {sizes[0]} -> {sizes[1]}")
        totals = [sum(len(json.dumps(request, separators=(",", ":")).encode()) for request in run)
                  for run in (untrimmed, selected)]
        print(f"Git milestone total request bytes: {totals[0]} -> {totals[1]}")
        self.assertLess(sizes[1], sizes[0] // 3)
        self.assertIn("Accepted Git checkpoint", json.dumps(selected[7]))
        self.assertIn("Finish the approved two-stage fixture.", json.dumps(selected[7]))
        self.assertIn("Perform the operation only once", json.dumps(selected[7]))
        self.assertIn("Read the committed port", json.dumps(selected[7]))
        self.assertIn("docs/current/hermes-git-context-handoff.md", json.dumps(selected[6]))
        self.assertNotEqual(selected[6]["prompt_cache_key"], selected[7]["prompt_cache_key"])
        self.assertNotIn("PRIOR_STAGE_HISTORY", json.dumps(selected[7]))

    def test_git_checkpoint_validation_and_unsettled_effects(self):
        fixture = ProjectFixture(self.home, git_handoff=True)
        user = {"type": "message", "role": "user", "content": "Original objective"}
        steer = {"type": "message", "role": "user", "content": "Preserve user data"}
        old = tool_call(1, "terminal", {"command": "foreground operation"})
        settled = output_item("call_1", {"exit_code": 0, "output": "a" * plugin.HISTORY_BYTES})

        def select(*, earlier=(old, settled), command=None, body=None, tail=()):
            call = tool_call(2, "terminal", {"command": command or fixture.git_readback()})
            receipt = output_item("call_2", {"exit_code": 0, "output": body if body is not None else git(
                fixture.repo, "show", f"{fixture.revision}:{fixture.record_path}"
            )})
            request = {"input": [user, *earlier, steer, call, receipt, *tail], "prompt_cache_key": "old"}
            return plugin.select_project_context(request=request, api_mode="codex_responses", session_id="git-test")

        self.assertEqual(select()["request"]["input"][:2], [user, steer])
        self.assertIsNone(select(earlier=(old, output_item("call_1", {"exit_code": 0, "output": "brief"}))))
        self.assertIsNone(select(command="git push origin consolidate"))
        self.assertIsNone(select(command=fixture.git_readback().replace(fixture.revision, fixture.revision[:8])))
        self.assertIsNone(select(body="Uncommitted replacement"))
        for uncertain in ({"exit_code": 124}, {"exit_code": None, "status": "yielded_to_background"},
                          {"exit_code": 0, "status": "pending"}):
            with self.subTest(uncertain=uncertain):
                self.assertIsNone(select(earlier=(old, output_item("call_1", {
                    **uncertain, "output": "a" * plugin.HISTORY_BYTES,
                }))))
        self.assertIsNone(select(tail=(tool_call(3, "terminal", {"command": "In flight"}),)))
        orphan = tool_call(3, "write_file", {"path": "possible-side-effect"})
        self.assertIsNone(select(tail=(orphan, output_item(
            "call_3", "[Orphan recovery: interrupted side-effecting tool may have executed]"
        ))))
        git(fixture.repo, "remote", "set-url", "origin", "https://example.invalid/ops.git")
        self.assertIsNone(select())
        git(fixture.repo, "remote", "set-url", "origin", "https://github.com/iragonforce/ops.git")
        git(fixture.repo, "update-ref", "refs/remotes/origin/consolidate", "HEAD^")
        self.assertIsNone(select())
        (fixture.repo / fixture.record_path).write_text("dirty change")
        git(fixture.repo, "update-ref", "refs/remotes/origin/consolidate", fixture.revision)
        self.assertIsNotNone(select())
        git(fixture.repo, "commit", "--allow-empty", "-qm", "Unrelated change")
        fixture.revision = git(fixture.repo, "rev-parse", "HEAD")
        git(fixture.repo, "update-ref", "refs/remotes/origin/consolidate", fixture.revision)
        self.assertIsNone(select())
        fixture.git_checkpoint["evidence"][0]["text"] = "PORT=99999"
        fixture.commit_git_checkpoint()
        self.assertIsNone(select())
        fixture.git_checkpoint["evidence"][0]["text"] = "PORT=25565"
        del fixture.git_checkpoint["approvals"]
        fixture.commit_git_checkpoint()
        self.assertIsNone(select())
        fixture.git_checkpoint["approvals"] = ["Continue read-only"]
        record = "```json context-handoff\n" + json.dumps(fixture.git_checkpoint) + "\n```\n"
        fixture.commit_git_checkpoint(record + record)
        self.assertIsNone(select())

    def _run_tui(self, fixture, env):
        events = Queue()
        with (fixture.home / "tui-stderr.log").open("w+") as stderr, subprocess.Popen(
            [sys.executable, "-B", "-m", "tui_gateway.entry"],
            cwd=fixture.repo, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=stderr, text=True,
        ) as process:
            def read_events():
                for line in process.stdout:
                    events.put(line)

            Thread(target=read_events, daemon=True).start()

            def send(identity, method, params):
                process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": identity,
                                                "method": method, "params": params}) + "\n")
                process.stdin.flush()

            def wait_for(predicate):
                deadline = time.monotonic() + 50
                while time.monotonic() < deadline:
                    try:
                        value = json.loads(events.get(timeout=max(0.1, deadline - time.monotonic())))
                    except (Empty, ValueError):
                        continue
                    if predicate(value):
                        return value
                stderr.seek(0)
                self.fail(stderr.read()[-1500:])

            try:
                send(1, "session.create", {"cwd": str(fixture.repo), "source": "tui"})
                opened = wait_for(lambda event: event.get("id") == 1)
                self.assertIn("result", opened)
                session = opened["result"]["session_id"]
                send(2, "prompt.submit", {"session_id": session, "text": "Finish the approved two-stage fixture."})
                landed = wait_for(lambda event: event.get("id") == 2)
                self.assertIn("result", landed)
                final = wait_for(lambda event: "message.complete" in json.dumps(event))
                return json.dumps(final)
            finally:
                process.stdin.close()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()

    def _run_roundtrip(self, home, mode, tui=False, git_handoff=False):
        fixture = ProjectFixture(home, git_handoff=git_handoff)
        original = "".join(f"incident L{n:03d} " + "x" * 100 + "\n" for n in range(1, 361))
        lines = original.splitlines(keepends=True)
        lines[201] = "INCIDENT=TCP_REFUSED\n"
        original = "".join(lines)
        incident = fixture.repo / "incident.log"
        incident.write_text(original)
        for n in range(4):
            (fixture.repo / f"evidence-{n}.txt").write_text(
                "".join(f"PRIOR_STAGE_HISTORY L{line:03d} " + "a" * 75 + "\n" for line in range(200)))
        with ThreadingHTTPServer(("127.0.0.1", 0), LoopbackResponses) as responder:
            responder.fixture = fixture
            responder.optimized = mode == "optimized"
            responder.use_cli_completion = tui
            responder.git_handoff = git_handoff
            responder.requests = []
            Thread(target=responder.serve_forever, daemon=True).start()
            (home / "config.yaml").write_text(
                "model:\n  provider: offline-fixture\n  default: offline-context\n"
                f"providers:\n  offline-fixture:\n    base_url: http://127.0.0.1:{responder.server_port}/v1\n"
                "    api_key: fixture-only\n    transport: codex_responses\n"
                f"terminal:\n  backend: local\n  cwd: {fixture.repo}\n"
                "tool_output:\n  max_bytes: 24000\n"
                f"platform_toolsets:\n  cli: [terminal, file{'' if tui else ', kanban'}]\n"
                f"toolsets: [terminal, file{'' if tui else ', kanban'}]\n"
                "agent:\n  api_max_retries: 1\n"
                "compression:\n  enabled: false\n"
                "auxiliary:\n  title_generation:\n    enabled: false\n"
                + ("plugins:\n  enabled: [context-efficiency]\n" if mode == "optimized" else "")
            )
            if mode == "optimized":
                shutil.copytree(PLUGIN, home / "plugins/context-efficiency")
            try:
                env = {**os.environ, "HOME": str(home), "HERMES_HOME": str(home),
                       "HERMES_KANBAN_DISPATCH_IN_GATEWAY": "false"}
                if tui:
                    output = self._run_tui(fixture, env)
                else:
                    result = subprocess.run(
                        [HERMES, "chat", "--cli", "--oneshot", "-q", "Finish the approved two-stage fixture."],
                        cwd=fixture.repo, env=env, capture_output=True, text=True, timeout=60,
                    )
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    output = result.stdout + result.stderr
            finally:
                responder.shutdown()
            self.assertIn("CONFIRMED | PORT=25565 | service.txt:1 | INCIDENT=TCP_REFUSED", output)
            self.assertEqual(len(responder.requests), 9)
            self.assertEqual((fixture.repo / "effect.count").read_text(), "APPLIED\n")
            source = [i for i in responder.requests[2]["input"] if i.get("type") == "function_call_output"][-1]
            self.assertIn("INCIDENT=TCP_REFUSED", source["output"])
            terminal = [i for i in responder.requests[1]["input"] if i.get("type") == "function_call_output"][-1]
            if mode == "optimized":
                evidence = Path(json.loads(terminal["output"])["full_output_path"])
                self.assertEqual(evidence.read_text(), original)
                self.assertEqual(evidence.stat().st_mode & 0o777, 0o600)
            if not git_handoff:
                with closing(kbc.connect(board="default")) as conn:
                    self._assert_kanban_run(conn, fixture, responder)
            with closing(sqlite3.connect(home / "state.db")) as db:
                count = db.execute(
                    "select count(distinct session_id) from messages where content like ? or content like ?",
                    ("%PRIOR_STAGE_HISTORY%", "%CONFIRMED | PORT=25565%"),
                ).fetchone()[0]
                self.assertEqual(count, 1)
                retained = db.execute(
                    "select count(*) from messages where content like ?", ("%PRIOR_STAGE_HISTORY%",)
                ).fetchone()[0]
                self.assertGreaterEqual(retained, 4)
            return responder.requests

    def _assert_kanban_run(self, conn, fixture, responder):
        self.assertEqual(
            kb.get_task(conn, fixture.first).status, "done",
            [(i.get("name"), i.get("output", "")[:700])
             for i in responder.requests[7]["input"][-3:]],
        )
        self.assertEqual(len(kb.list_runs(conn, fixture.first)), 1)
        self.assertIn("outstanding", kb.latest_run(conn, fixture.first).metadata["context_handoff"])
