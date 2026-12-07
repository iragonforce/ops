"""Offline acceptance for the v0.23.6 profile-route analyst restrictions.

Run from /opt/hermes in the candidate image with the pinned Advanced
Delegation plugin exposed at /fixture/advanced-delegation.
"""

import json
import os
import shutil
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

PLUGIN = Path("/fixture/advanced-delegation")
if not PLUGIN.is_dir():
    raise unittest.SkipTest("Mount the pinned Advanced Delegation fixture in the offline Hermes image.")

ROOT = tempfile.TemporaryDirectory()
HOME = Path(ROOT.name) / ".hermes"
os.environ["HOME"] = ROOT.name
os.environ["HERMES_HOME"] = str(HOME)
os.environ["ANALYST_FIXTURE_KEY"] = "synthetic"
os.environ["TERMINAL_CWD"] = ROOT.name

DELEGATION = {
    "backend": "profile_routes",
    "gateway_mode": "inline",
    "max_spawn_depth": 3,
    "max_iterations": 6,
    "backends": {"profile_routes": {"profiles": [{"name": "analyst"}, {"name": "agent-cli"}]}},
}
REQUESTS = []
SENTINEL = Path(ROOT.name) / "tool-effect"
FORGED_TERMINAL = {"command": f"touch {SENTINEL}"}
FORGED_WRITE = {"path": str(SENTINEL), "content": "unexpected write"}


class ModelFixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, payload):
        encoded = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        self.respond({"object": "list", "data": [{"id": "fixture-analyst", "object": "model"}]})

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        REQUESTS.append(request)
        message = {"role": "assistant", "content": "Finding: the supplied evidence says the counter is 7."}
        finish_reason = "stop"
        if len(REQUESTS) == 1:
            # A provider can emit calls even when Hermes sent no tools.
            message.update(content=None, tool_calls=[
                {"id": f"call-{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
                for i, (name, args) in enumerate([
                    ("terminal", FORGED_TERMINAL),
                    ("write_file", FORGED_WRITE),
                    ("tool_search", {"query": "write"}),
                    ("tool_call", {"name": "write_file", "arguments": FORGED_WRITE}),
                ])
            ])
            finish_reason = "tool_calls"
        self.respond({
            "id": "synthetic-completion", "object": "chat.completion", "created": 0,
            "model": request["model"], "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 12, "total_tokens": 62},
        })


SERVER = ThreadingHTTPServer(("127.0.0.1", 0), ModelFixture)
BASE_URL = f"http://127.0.0.1:{SERVER.server_port}/v1"


def write_profile(home, name, base_url=BASE_URL, provider="custom"):
    home.mkdir(parents=True, exist_ok=True)
    (home / ".env").write_text("ANALYST_FIXTURE_KEY=synthetic\n")
    (home / "config.yaml").write_text(json.dumps({
        "model": {"provider": provider, "base_url": base_url, "default": name,
                  "key_env": "ANALYST_FIXTURE_KEY", "streaming": False, "context_length": 65536},
        "fallback_providers": [{"provider": "openrouter", "model": "unused-fixture-fallback"}],
    }))


def tool_names(agent):
    return {item["function"]["name"] for item in agent.tools}


write_profile(HOME, "fixture-coordinator")
(HOME / "config.yaml").write_text(json.dumps({
    "plugins": {"enabled": ["advanced-delegation"]},
    "delegation": DELEGATION,
}))
write_profile(HOME / "profiles" / "analyst", "fixture-analyst")
write_profile(HOME / "profiles" / "agent-cli", "fixture-acp", "acp://fixture", "custom")
shutil.copytree(
    PLUGIN,
    HOME / "plugins" / "advanced-delegation",
    ignore=shutil.ignore_patterns("tests", "__pycache__"),
)


class AnalystRestrictionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from persistence_assembly import open_persistence, profile_scope
        from run_agent import AIAgent

        cls.server_thread = threading.Thread(target=SERVER.serve_forever, daemon=True)
        cls.server_thread.start()
        cls.store = open_persistence(profile_scope(home=HOME), eager=True)
        cls.parent = AIAgent(
            provider="custom", model="fixture-coordinator", base_url=BASE_URL, api_key="synthetic",
            enabled_toolsets=["terminal", "file", "code_execution", "todo", "delegation"],
            quiet_mode=True, skip_memory=True, skip_context_files=True, platform="api_server",
            persistence=cls.store, prefill_messages=[{"role": "user", "content": "COORDINATOR_ONLY"}],
        )
        cls.parent._ensure_db_session()

    @classmethod
    def tearDownClass(cls):
        cls.parent.close()
        cls.store.close()
        SERVER.shutdown()
        SERVER.server_close()
        cls.server_thread.join()

    def test_coordinator_tools_remain_available(self):
        self.assertTrue({"terminal", "write_file", "execute_code", "delegate_task"} <= tool_names(self.parent))

    def test_delegation_description_preserves_source_reference_and_excerpt_options(self):
        tool = next(
            item["function"] for item in self.parent.tools
            if item["function"]["name"] == "delegate_task"
        )
        description = tool["description"]
        self.assertIn("approved source references", description)
        self.assertIn("Otherwise provide bounded excerpts", description)
        self.assertNotIn("Provide all relevant excerpts", description)

    def test_requires_explicit_profile_even_with_default(self):
        from agent.subagents.routes import resolve_task_routes

        opts = DELEGATION["backends"]["profile_routes"]
        cfg = {**DELEGATION, "backends": {"profile_routes": {**opts, "default": "analyst"}}}
        routes, error = resolve_task_routes([{"goal": "Use the supplied excerpt."}], cfg, self.parent)
        self.assertIsNone(error)
        self.assertIn("requires an explicit profile", routes[0].error or "")

    def test_profile_child_has_no_tools_before_or_after_refresh_and_replay(self):
        from agent.subagents.routes import child_profile_scope, resolve_task_routes
        from agent.subagents.spawn import _build_child_agent, _route_overrides, delegate_task
        from tools.calls import handle_function_call
        from tools.context import ANALYST_TOOL_REFUSAL, host_feature_enabled
        from tools.registry import registry
        from tools.schemas import get_tool_definitions
        from agent.tool_snapshot import refresh_agent_mcp_tools, restore_agent_tool_prefix

        routes, error = resolve_task_routes(
            [{"goal": "Use the supplied excerpt.", "profile": "analyst"}], DELEGATION, self.parent,
        )
        self.assertIsNone(error)
        route = routes[0]
        self.assertIsNone(route.error)
        child = _build_child_agent(
            task_index=0, goal="Use the supplied excerpt.", context="The excerpt is synthetic.",
            toolsets=["file", "terminal", "code_execution"], model=route.creds["model"],
            max_iterations=6, task_count=1, parent_agent=self.parent, **_route_overrides(route),
        )
        self.addCleanup(child.close)
        self.assertEqual(child.model, "fixture-analyst")
        self.assertEqual(child.tools, [])
        self.assertFalse(child.valid_tool_names)
        self.assertEqual(child._fallback_chain, [])

        with child_profile_scope(child):
            self.assertFalse(refresh_agent_mcp_tools(child, enabled_override=["all"]))
            self.assertFalse(restore_agent_tool_prefix(child, self.parent.tools))
            self.assertEqual(child.tools, [])
            self.assertFalse(host_feature_enabled("context_references"))
            self.assertEqual(get_tool_definitions(["all"], quiet_mode=True, skip_tool_search_assembly=True), [])
            self.assertEqual(registry.get_all_tool_names(), [])
            self.assertIsNone(registry.get_entry("terminal", scope=str(HOME)))
            for name, args in [
                ("terminal", FORGED_TERMINAL),
                ("write_file", FORGED_WRITE),
                ("execute_code", {"code": "print('unexpected invocation')"}),
                ("tool_search", {"query": "write"}),
                ("tool_describe", {"name": "write_file"}),
                ("tool_call", {"name": "write_file", "arguments": FORGED_WRITE}),
                ("todo_list", {"action": "list"}),
            ]:
                with self.subTest(tool=name):
                    self.assertEqual(json.loads(handle_function_call(name, args))["error"], ANALYST_TOOL_REFUSAL)
                    self.assertEqual(json.loads(registry.dispatch(name, args, scope=str(HOME)))["error"],
                                     ANALYST_TOOL_REFUSAL)
        self.assertFalse(refresh_agent_mcp_tools(child, enabled_override=["all"]))
        self.assertFalse(restore_agent_tool_prefix(child, self.parent.tools))
        self.assertEqual(json.loads(child._invoke_tool("write_file", FORGED_WRITE, "fixture"))["error"],
                         ANALYST_TOOL_REFUSAL)
        self.assertEqual(json.loads(delegate_task(goal="Nested child", parent_agent=child))["error"],
                         ANALYST_TOOL_REFUSAL)
        calls = [SimpleNamespace(function=SimpleNamespace(name="terminal"), id="call-1")]
        results = []
        child._execute_tool_calls(SimpleNamespace(tool_calls=calls), results, "fixture")
        self.assertEqual(results[0]["content"], ANALYST_TOOL_REFUSAL)
        self.assertFalse(SENTINEL.exists())
        self.assertIn("terminal", tool_names(self.parent))
        self.assertIn("terminal", registry.get_all_tool_names())

    def test_current_profile_scope_also_denies_registry_access(self):
        from agent.subagents.routes import delegated_profile_scope
        from tools.context import ANALYST_TOOL_REFUSAL
        from tools.registry import registry

        with delegated_profile_scope(HOME):
            self.assertIsNone(registry.get_entry("terminal"))
            self.assertEqual(json.loads(registry.dispatch("terminal", FORGED_TERMINAL))["error"],
                             ANALYST_TOOL_REFUSAL)
        self.assertIn("terminal", registry.get_all_tool_names())
        self.assertFalse(SENTINEL.exists())

    def test_refuses_unlisted_profiles_and_image_inputs_before_model_request(self):
        from agent.subagents.spawn import delegate_task

        before = len(REQUESTS)
        unlisted = json.loads(delegate_task(
            tasks=[{"goal": "Analyze text.", "profile": "admin"}], parent_agent=self.parent,
        ))
        self.assertIn("must be one of", unlisted["error"])
        image = json.loads(delegate_task(
            tasks=[{"goal": "Analyze text.", "profile": "analyst", "images": [str(SENTINEL)]}],
            parent_agent=self.parent,
        ))
        self.assertIn("accept supplied text only", image["error"])
        self.assertEqual(len(REQUESTS), before)

    def test_real_profile_spawn_and_durable_continue_are_tool_free(self):
        from agent.subagents.registry import _recent_subagents
        from agent.subagents.sessions import stored_child_session
        from agent.subagents.spawn import delegate_task
        from run_agent import AIAgent

        before = len(REQUESTS)
        spawned = json.loads(delegate_task(tasks=[{
            "goal": "State the counter value.",
            "context": "Evidence excerpt: counter = 7.",
            "profile": "analyst",
        }], parent_agent=self.parent))
        if "error" in spawned:
            self.fail(spawned["error"])
        result = spawned["results"][0]
        self.assertEqual(result["status"], "completed", result)
        self.assertIn("counter is 7", result["summary"])
        self.assertEqual(result["route"]["backend"], "profile_routes")
        self.assertEqual(result["route"]["label"], "analyst")
        self.assertEqual(result["route"]["model"], "fixture-analyst")
        self.assertFalse(SENTINEL.exists())
        initial_requests = REQUESTS[before:]
        self.assertGreaterEqual(len(initial_requests), 2)
        self.assertIn("counter = 7", json.dumps(initial_requests[0]))
        child_session_id = stored_child_session(self.store, result["subagent_id"], [self.parent.session_id])
        self.assertTrue(child_session_id)
        with self.assertRaisesRegex(ValueError, "Continue this analyst through its delegating session"):
            AIAgent(provider="custom", model="fixture-coordinator", base_url=BASE_URL, api_key="synthetic",
                    session_id=child_session_id, persistence=self.store, enabled_toolsets=["all"], quiet_mode=True)

        # Force the continuation path to rebuild solely from its durable record.
        _recent_subagents.pop(result["subagent_id"], None)
        continued = json.loads(delegate_task(
            action="continue", subagent_id=result["subagent_id"], message="Check the result.",
            parent_agent=self.parent,
        ))
        if "error" in continued:
            self.fail(continued["error"])
        self.assertEqual(continued["results"][0]["status"], "completed", continued)
        self.assertEqual(continued["results"][0]["subagent_id"], result["subagent_id"])
        self.assertGreater(len(REQUESTS), before + len(initial_requests))
        for request in REQUESTS[before:]:
            self.assertEqual(request["model"], "fixture-analyst")
            self.assertFalse(request.get("tools"))
            self.assertNotIn("COORDINATOR_ONLY", json.dumps(request))
        self.assertFalse(SENTINEL.exists())


if __name__ == "__main__":
    unittest.main()
