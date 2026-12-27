"""Continuous Qdrant memory lifecycle and profile boundary checks."""
import importlib.util
import inspect
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

PLUGIN = Path(__file__).parents[1] / 'hermes/qdrant-session-close/__init__.py'


class MemoryLifecycleTests(unittest.TestCase):
    def setUp(self):
        home = types.SimpleNamespace(get_hermes_home=lambda: '/opt/data')
        with mock.patch.dict(sys.modules, {'hermes_constants': home}):
            spec = importlib.util.spec_from_file_location('qdrant_memory_lifecycle_test', PLUGIN)
            if spec is None or spec.loader is None:
                raise RuntimeError('missing hook module')
            self.plugin = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.plugin)

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.marker = Path(temporary.name) / 'trigger'
        self.marker.touch()
        marker = mock.patch.object(self.plugin, 'MARKER', self.marker)
        marker.start()
        self.addCleanup(marker.stop)
        self.calls = []

        def enqueue(messages, *, trigger, query=None):
            self.calls.append((messages, trigger, query))
            return ['request-id']

        helper = types.SimpleNamespace(enqueue_from_messages=enqueue, safe_query=lambda query: query.strip())
        runtime = types.SimpleNamespace(strip_think_blocks=lambda _agent, content: content)
        imports = mock.patch.dict(sys.modules, {
            'hermes_atomic_memory': helper, 'agent.agent_runtime_helpers': runtime,
        })
        imports.start()
        self.addCleanup(imports.stop)

        quiet = mock.patch.dict(os.environ, {'QDRANT_MEMORY_STATE': temporary.name})
        quiet.start()
        self.addCleanup(quiet.stop)
        self.hooks = {}

        def register(name, callback):
            accepted = inspect.signature(callback).parameters
            self.hooks[name] = lambda **kwargs: callback(**{k: v for k, v in kwargs.items() if k in accepted})

        self.plugin.register(types.SimpleNamespace(register_hook=register))

    def search(self, *, turn_id='turn', status='ok', **kwargs):
        self.hooks['post_tool_call'](
            tool_name='mcp__qdrant_memory__knowledge_search', session_id='session',
            turn_id=turn_id, status=status,
            args={'query': 'Hermes session close', **kwargs},
            result={'private': 'Tool output is outside this capture boundary.'},
        )

    def finish(self, *, turn_id='turn', **kwargs):
        fields = {
            'session_id': 'session', 'turn_id': turn_id, 'platform': 'cli', 'completed': True,
            'user_message': 'Look at docs/current/hermes-qdrant-memory.md',
            'assistant_response': 'Reviewed docs/changes/2026-11-26-qdrant-session-close.md',
        }
        return self.hooks['post_llm_call'](**{**fields, **kwargs})

    def test_unpublished_gap_is_not_closed_by_wake(self):
        with mock.patch.object(self.plugin, '_audit') as audit:
            self.search()
            self.hooks['post_tool_call'](session_id='session', turn_id='turn', tool_name='execute_code')
            self.hooks['pre_compaction'](session_id='session', turn_id='turn', platform='local')
            self.finish(platform='desktop', assistant_response='No published source.')
            codes = [x.args[2] for x in audit.return_value.emit.call_args_list]
            self.assertIn('GAP_REVIEW_REQUIRED', codes)
            self.assertIn('GAP_UNRESOLVED', codes)
            self.assertEqual(codes.count('DISCOVERY_REQUESTED'), 1)
            self.assertNotIn('GAP_SOURCE_LINKED', codes)

    def test_activity_sessions_never_trigger_memory(self):
        self.plugin.on_session_finalize(session_id='embed-test')
        self.assertEqual(self.marker.read_bytes(), b'')

    def test_pre_compaction_publishes_before_the_callback_returns(self):
        self.search()
        messages = [{'role': 'assistant', 'content': 'Verified docs/current/hermes-qdrant-memory.md'}]
        self.hooks['pre_compaction'](session_id='session', turn_id='turn', platform='tui', messages=messages)
        self.assertEqual(self.calls, [(messages, 'pre_compaction', 'Hermes session close')])
        self.assertEqual(self.marker.read_bytes(), b'1')

    def test_followup_reopens_memory_closeout_and_links_publication(self):
        prior = 'b' * 32
        history = [
            {'role': 'user', 'content': 'Diagnose the problem.'},
            {'role': 'tool', 'name': self.plugin.SEARCH_TOOL,
             'content': {'structuredContent': {'lookup_id': prior, 'status': 'no_matches'}}},
            {'role': 'tool', 'name': 'terminal', 'content': 'PRIVATE fixture'},
            {'role': 'assistant', 'content': 'Try the workaround.'},
            {'role': 'user', 'content': 'That worked, thanks.'},
        ]
        with mock.patch.object(self.plugin, '_audit') as audit:
            reminder = self.hooks['pre_llm_call'](session_id='session', turn_id='confirm',
                                                  platform='desktop', conversation_history=history)
            self.assertIn('before acknowledging', reminder['context'])
            self.assertNotIn('PRIVATE fixture', reminder['context'])
            self.assertEqual(self.marker.read_bytes(), b'')
            self.hooks['post_tool_call'](session_id='session', turn_id='confirm', tool_name='terminal',
                                        status='ok', args={'command': 'git push origin HEAD:consolidate'},
                                        result={'exit_code': 0, 'output': 'To github.com:iragonforce/ops.git\n'
                                                                        '   aaaaaaa..bbbbbbb  HEAD -> consolidate\n'})
            changes = [x for x in audit.return_value.emit.call_args_list if x.args[2] == 'DISCOVERY_REQUESTED']
            self.assertEqual(changes[0].kwargs['lookup_id'], prior)
            self.assertEqual(self.marker.read_bytes(), b'1')

    def test_followup_does_not_cross_turn_boundaries_or_create_a_request(self):
        lookup = {'role': 'tool', 'name': self.plugin.SEARCH_TOOL, 'content': {}}
        read = {'role': 'tool', 'name': 'terminal', 'content': 'private'}
        user = {'role': 'user', 'content': 'Thanks.'}
        for history in ([user], [user, lookup, user, read, user], [user, lookup, user],
                        [user, lookup, read, user, user, user, user]):
            with self.subTest(history=history):
                value = self.hooks['pre_llm_call'](session_id='session', turn_id='followup',
                                                   platform='desktop', conversation_history=history)
                self.assertIsNone(value)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.marker.read_bytes(), b'')

    def test_publication_wakes_writer_before_the_turn_finishes(self):
        with mock.patch.object(self.plugin, '_audit') as audit:
            self.plugin._lookups['session', 'turn'] = {
                'id': 'a' * 32, 'candidates': [], 'fallback': True, 'ops': True,
            }
            output = 'To github.com:iragonforce/ops.git\n   aaaaaaa..bbbbbbb  HEAD -> consolidate\n'
            for status, cmd, exit_code, text, expected in (
                ('ok', 'set -e; git push origin HEAD:consolidate; git ls-remote origin', 0, output, b'1'),
                ('ok', 'git push --dry-run origin HEAD', 0, output, b''),
                ('ok', 'git push origin HEAD', 1, output, b''),
                ('ok', 'git status', 0, 'nothing to commit', b''),
            ):
                with self.subTest(command=cmd):
                    self.marker.write_bytes(b'')
                    self.hooks['post_tool_call'](tool_name='terminal', session_id='session', turn_id='turn',
                                                 args={'command': cmd}, status=status,
                                                 result={'exit_code': exit_code, 'output': text})
                    self.assertEqual(self.marker.read_bytes(), expected)
            audit.return_value.emit.assert_called_once_with(
                'INFO', 'Publication', 'DISCOVERY_REQUESTED', lookup_id='a' * 32)

    def test_completed_desktop_fallback_wakes_discovery_without_source_in_answer(self):
        with mock.patch.object(self.plugin, '_audit'):
            self.plugin._lookups['session', 'turn'] = {
                'id': 'a' * 32, 'candidates': [], 'fallback': True, 'ops': True,
            }
            self.finish(platform='desktop', assistant_response='The published finding was checked.')
        self.assertEqual(self.marker.read_bytes(), b'1')
        self.assertEqual(self.calls, [])  # Do not broaden desktop transcript capture.

    def test_session_end_backstops_missing_answer_hook_and_never_wakes_twice(self):
        with mock.patch.object(self.plugin, '_audit') as audit:
            for turn, completed, failed, interrupted in (
                ('good', True, False, False), ('failed', True, True, False),
                ('interrupted', True, False, True), ('incomplete', False, False, False),
            ):
                self.plugin._lookups['session', turn] = {
                    'id': 'a' * 32, 'candidates': [], 'fallback': True, 'ops': True,
                }
                for _ in range(2):
                    self.hooks['on_session_end'](session_id='session', turn_id=turn, platform='desktop',
                                                  completed=completed, failed=failed, interrupted=interrupted)
                self.assertNotIn(('session', turn), self.plugin._lookups)
            self.assertEqual([x.args[2] for x in audit.return_value.emit.call_args_list],
                             ['DISCOVERY_REQUESTED'])
        self.assertEqual(self.marker.read_bytes(), b'1')
        self.assertEqual(self.calls, [])

    def test_turn_learning_uses_the_plain_final_pair_and_its_own_query(self):
        self.search(turn_id='other', query='Unrelated Ops investigation')
        self.search()
        self.finish(conversation_history=[{'role': 'tool', 'content': 'private'}])
        self.assertEqual(self.calls, [([
            {'role': 'user', 'content': 'Look at docs/current/hermes-qdrant-memory.md'},
            {'role': 'assistant', 'content': 'Reviewed docs/changes/2026-11-26-qdrant-session-close.md'},
        ], 'investigation', 'Hermes session close')])
        self.finish(turn_id='new')
        self.assertEqual(len(self.calls), 1)

    def test_only_current_ops_search_turns_are_eligible(self):
        self.search(current=False)
        self.search(origins=['ops', 'hermes_chat'])
        self.search(status='cancelled')
        self.finish()
        self.assertEqual(self.calls, [])
        self.hooks['pre_compaction'](session_id='session', turn_id='turn', platform='local', messages=[])
        self.assertIsNone(self.calls[0][2])

    def test_failed_current_search_is_an_investigation_attempt(self):
        self.search(status='error', origins=['ops', 'hermes_atomic'])
        self.finish()
        self.assertEqual(self.calls[0][1:], ('investigation', 'Hermes session close'))

    def test_shortcut_does_not_stage_another_investigation(self):
        source = 'docs/current/hermes-qdrant-memory.md'
        meta = {'structuredContent': {'lookup_id': 'a' * 32, 'status': 'ok', 'candidates': [
            {'point_id': 'aabbccdd-1122-3344-5566-778899001122', 'source': source}]}}
        self.plugin.on_post_tool_call(tool_name=self.plugin.SEARCH_TOOL, session_id='session',
                                      turn_id='turn', status='ok', result=meta,
                                      args={'current': True, 'query': 'Hermes session close'})
        self.finish(assistant_response=f'See {source}:21.')
        self.assertEqual(self.calls, [])
        self.assertEqual(self.marker.read_bytes(), b'')

    def test_audit_distinguishes_a_citation_from_discovery(self):
        sys.path.insert(0, str(PLUGIN.parents[2] / 'scripts'))
        self.addCleanup(sys.path.pop, 0)
        import memory_pipeline_log as audit
        pid = 'aabbccdd-1122-3344-5566-778899001122'
        source = 'docs/current/hermes-qdrant-memory.md'
        meta = {'structuredContent': {'lookup_id': 'a' * 32, 'status': 'ok',
                                      'candidates': [{'point_id': pid, 'source': source}]}}
        with mock.patch.object(audit, 'emit') as emit:
            for turn in ('without', 'with'):
                self.plugin.on_post_tool_call(tool_name=self.plugin.SEARCH_TOOL, session_id='session',
                                              turn_id=turn, status='ok', result=meta, args={'current': True})
                if turn == 'with':
                    self.plugin.on_post_tool_call(tool_name='terminal', session_id='session', turn_id=turn)
                self.finish(turn_id=turn, assistant_response=f'See {source}:21.')
            self.assertEqual([call.args[2] for call in emit.call_args_list],
                             ['CITED_WITHOUT_FALLBACK', 'DISCOVERY_TOOL_OBSERVED',
                              'ANSWER_AFTER_DISCOVERY', 'DISCOVERY_REQUESTED'])
            self.assertEqual(emit.call_args_list[0].kwargs['point_id'], pid)

    def test_failed_turn_or_other_profile_publishes_nothing(self):
        self.search()
        self.finish(completed=False)
        self.finish()
        with mock.patch.object(self.plugin, 'get_hermes_home', return_value='/opt/data/profiles/specialist'):
            self.search()
            self.finish()
            self.hooks['pre_compaction'](session_id='session', turn_id='turn', platform='cli', messages=[])
        self.assertEqual(self.calls, [])
        self.assertEqual(self.marker.read_bytes(), b'')

    def test_enqueue_failure_leaves_existing_marker_and_turn_available(self):
        def fail(*args, **kwargs):
            raise OSError('protected-path-or-tool-detail')

        with mock.patch.dict(sys.modules, {'hermes_atomic_memory': types.SimpleNamespace(enqueue_from_messages=fail)}):
            with self.assertLogs(self.plugin.__name__, level='WARNING') as logs:
                self.hooks['pre_compaction'](session_id='session', platform='cli', messages=[])
            self.assertFalse(any('protected-path-or-tool-detail' in line for line in logs.output))
        self.assertEqual(self.marker.read_bytes(), b'')
        self.search()
        self.finish()
        self.assertEqual(self.marker.read_bytes(), b'1')


@unittest.skipUnless(os.environ.get('HERMES_LIFECYCLE_INTEGRATION') == '1', 'needs the patched Hermes image')
class InstalledMemoryLifecycleTests(unittest.TestCase):
    def _run_summary(self, observer, summarizer, *, detached=False):
        from agent import conversation_compression as compression
        from hermes_cli import lifecycle, plugins

        manager = plugins.PluginManager()
        manager._hooks['pre_compaction'] = [observer]
        agent = types.SimpleNamespace(
            session_id='s', platform='cli', _current_turn_id='t', _persist_disabled=detached,
            context_compressor=types.SimpleNamespace(),
        )
        messages = [
            {'role': 'user', 'content': 'docs/current/one.md'},
            {'role': 'user', 'content': 'internal nudge', '_todo_snapshot_synthetic': True},
            {'role': 'assistant', 'content': 'Visible<THINK>hidden block</THINK>', 'reasoning': 'hidden field'},
            {'role': 'assistant', 'content': 'prior summary', '_compressed_summary': True},
            {'role': 'assistant', 'content': 'tool call text', 'tool_calls': [{'id': 'call'}]},
            {'role': 'tool', 'content': 'tool output'},
            {'role': 'system', 'content': 'system prompt'},
        ]
        with (
            mock.patch.object(lifecycle, 'has_hook', return_value=True),
            mock.patch.object(lifecycle, 'invoke_hook', side_effect=manager.invoke_hook),
            mock.patch.object(plugins, '_resolve_hook_callback_timeout', return_value=0),
            mock.patch.object(compression, '_CompressionActivityHeartbeat'),
            mock.patch.object(compression, '_resolve_compress_call', return_value=(None, {})),
            mock.patch.object(compression, '_run_summary_dispatch', side_effect=summarizer),
        ):
            return compression._run_summary_phase(
                agent, messages, lease=mock.Mock(), in_place=True, checkpoint_required=False,
                approx_tokens=100, focus_topic=None, force=False, bypass_cooldown=False,
                commit_fence=None, hard_cancel_event=None, system_message='',
                attempt=types.SimpleNamespace(seed={}, generation=1),
            )

    def test_actual_summary_phase_dispatches_only_direct_text_first(self):
        from hermes_cli import plugins
        from tools.mcp.schema import mcp_prefixed_tool_name

        observed = []

        def observe(*, session_id, turn_id, messages):
            observed.append((session_id, turn_id, messages))

        def summarize(*args, **kwargs):
            self.assertEqual(observed, [('s', 't', [
                {'role': 'user', 'content': 'docs/current/one.md'},
                {'role': 'assistant', 'content': 'Visible'},
            ])])
            return 'summary'

        self.assertIn('pre_compaction', plugins.VALID_HOOKS)
        self.assertIn('pre_compaction', plugins.SHELL_UNSUPPORTED_HOOKS)
        self.assertEqual(mcp_prefixed_tool_name('qdrant_memory', 'knowledge_search'),
                         'mcp__qdrant_memory__knowledge_search')
        self.assertEqual(self._run_summary(observe, summarize).compressed, 'summary')

    def test_unresponsive_callback_does_not_hold_the_summary(self):
        released = threading.Event()
        entered = threading.Event()

        def observe():
            entered.set()
            released.wait(3)

        def summarize(*args, **kwargs):
            self.assertTrue(entered.is_set())
            self.assertFalse(released.is_set())
            return 'summary'

        start = time.monotonic()
        try:
            result = self._run_summary(observe, summarize)
            self.assertEqual(result.compressed, 'summary')
            self.assertLess(time.monotonic() - start, 2)
        finally:
            released.set()

    def test_detached_compression_does_not_dispatch_memory(self):
        observe = mock.Mock()
        self._run_summary(observe, lambda *args, **kwargs: 'summary', detached=True)
        observe.assert_not_called()


if __name__ == '__main__':
    unittest.main()
