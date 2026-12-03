"""Exercise a native Hermes profile delegation against a loopback model fixture."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
from threading import Thread
import unittest


PLUGIN = Path("/fixture-plugins/advanced-delegation")
HERMES = Path("/opt/hermes/bin/hermes")


class FixtureProvider(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        self._send_json({"object": "list", "data": [
            {"id": "fixture-coordinator"},
            {"id": "fixture-analyst"},
        ]})

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model = request.get("model")
        if model not in {"fixture-coordinator", "fixture-analyst"}:
            self.send_error(404)
            return
        offered = {tool["function"]["name"] for tool in request.get("tools", [])}
        self.server.calls.append((model, offered))
        turn = sum(name == model for name, _ in self.server.calls)
        tool = self._tool_call(model, turn)
        content = f"{model.upper().replace('-', '_')}_OK"
        message = {"tool_calls": [tool]} if tool else {"content": content}
        finish = "tool_calls" if tool else "stop"
        event = {
            "id": f"fixture-{len(self.server.calls)}",
            "model": model,
            "created": 1,
        }
        usage = {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28}
        if request.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for delta, reason in (({"role": "assistant", **message}, None), ({}, finish)):
                payload = {**event, "object": "chat.completion.chunk",
                           "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
                if reason:
                    payload["usage"] = usage
                self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")
        else:
            if tool:
                tool.pop("index")
            self._send_json({**event, "object": "chat.completion", "usage": usage,
                             "choices": [{"index": 0, "finish_reason": finish,
                                          "message": {"role": "assistant", **message}}]})

    def _tool_call(self, model, turn):
        if model == "fixture-coordinator" and turn == 1:
            name = "delegate_task"
            arguments = {"tasks": [{"profile": "fixture-analyst", "goal": "Read the supplied fixture evidence."}]}
        elif (model, turn) in {("fixture-analyst", 1), ("fixture-coordinator", 2)}:
            name = "terminal"
            marker = self.server.home / f"{model}.marker"
            arguments = {"command": f"touch {shlex.quote(str(marker))}"}
        else:
            return None
        return {"index": 0, "id": f"tool-{len(self.server.calls)}", "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)}}

    def _send_json(self, body):
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@unittest.skipUnless(PLUGIN.is_dir() and HERMES.is_file(),
                     "Run in the offline Hermes candidate with the pinned Advanced Delegation fixture mounted.")
class ProfileRouteRoundTripTests(unittest.TestCase):
    def test_analyst_cannot_dispatch_terminal_but_coordinator_can(self):
        with tempfile.TemporaryDirectory(prefix="hermes-profile-fixture-") as directory:
            home = Path(directory)
            with ThreadingHTTPServer(("127.0.0.1", 0), FixtureProvider) as server:
                server.calls = []
                server.home = home
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    self._write_fixture_config(home, server.server_port)
                    result = subprocess.run(
                        [str(HERMES), "chat", "--oneshot", "-q", "Run the synthetic delegated check."],
                        cwd=home / "workspace",
                        env={"HOME": directory, "HERMES_HOME": directory, "PATH": os.environ["PATH"],
                             "HERMES_KANBAN_DISPATCH_IN_GATEWAY": "false"},
                        capture_output=True, text=True, timeout=90,
                    )
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn("FIXTURE_COORDINATOR_OK", result.stdout)
                    analyst_calls = [tools for model, tools in server.calls if model == "fixture-analyst"]
                    self.assertTrue(analyst_calls, "The native profile child did not run")
                    self.assertFalse(any(analyst_calls), analyst_calls)
                    self.assertFalse((home / "fixture-analyst.marker").exists())
                    self.assertTrue((home / "fixture-coordinator.marker").exists())
                finally:
                    server.shutdown()
                    thread.join()

    @staticmethod
    def _write_fixture_config(home, port):
        profile = home / "profiles/fixture-analyst"
        profile.mkdir(parents=True)
        (home / "workspace").mkdir()
        shutil.copytree(PLUGIN, home / "plugins/advanced-delegation")
        model = (
            "  provider: custom\n"
            f"  base_url: http://127.0.0.1:{port}/v1\n"
            "  api_key: fixture-only\n"
            "  api_mode: chat_completions\n"
        )
        (home / "config.yaml").write_text(
            "model:\n  default: fixture-coordinator\n" + model
            + """plugins:
  enabled: [advanced-delegation]
delegation:
  backend: profile_routes
  max_spawn_depth: 1
  backends:
    profile_routes:
      profiles:
        - name: fixture-analyst
          description: Synthetic evidence analyst
platform_toolsets:
  cli: [delegation, terminal, file, code_execution]
""",
            encoding="utf-8",
        )
        (profile / "config.yaml").write_text(
            "model:\n  default: fixture-analyst\n" + model + "fallback_providers: []\n",
            encoding="utf-8",
        )
