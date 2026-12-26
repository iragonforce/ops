"""Regressions for committed Markdown reconciliation in the existing Nexus writer."""

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock


SCRIPT = Path(__file__).parents[1] / 'scripts/qdrant-memory.py'
spec = importlib.util.spec_from_file_location('qdrant_ops_sync_test', SCRIPT)
if spec is None or spec.loader is None:
    raise RuntimeError('missing Qdrant writer')
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)


class OpsSyncTests(unittest.TestCase):
    def test_snapshot_refresh_preserves_dirty_owner_tree(self):
        tree = self.home / 'worktrees/ops/qdrant-published-docs'
        self.git('worktree', 'add', '-b', 'runtime/qdrant-published-docs', str(tree))
        self.git('remote', 'add', 'origin', str(self.repo))
        self.git('branch', '-M', 'consolidate')
        self.doc.write_text('# Published update')
        self.git('commit', '-am', 'publish')
        self.doc.write_text('unpublished')
        with mock.patch.dict('os.environ', {'QDRANT_MEMORY_OPS_DOCS_ROOT': str(tree)}),              mock.patch.object(core, 'OPS_REMOTES', {str(self.repo)}, create=True):
            core.refresh_ops_docs()
            self.assertEqual((tree / 'docs/current/project.md').read_text(), '# Published update')
            self.assertEqual(self.doc.read_text(), 'unpublished')
            (tree / 'draft.md').write_text('draft')
            with self.assertRaises(RuntimeError):
                core.refresh_ops_docs()

    def test_manifest_gate(self):
        with mock.patch.object(core, 'STATE', self.home):
            args = mock.Mock(manifest='../invalid', apply=True, restore=False, expect=59, sha256='bad')
            with self.assertRaises(ValueError):
                core.deferred_atomic(args)

    def test_coverage_cli_dry_by_default(self):
        project = mock.Mock()
        project.revision.return_value = 'a' * 40
        project.branch = 'main'
        args = mock.Mock(repository='example/repo', revision='a' * 40, apply=False, expect_missing=None)
        item = {'source': 'docs/current/check.md', 'eligible': 2, 'missing': ['p'], 'conflicts': []}
        with (mock.patch.object(core.atomic, 'registered_projects', return_value={args.repository: project}),
              mock.patch.object(core.atomic, 'git', return_value=b'docs/current/check.md\0'),
              mock.patch.object(core.atomic, 'coverage', return_value=item, create=True),
              mock.patch.object(core.atomic, 'enqueue', return_value='repair') as enqueue):
            self.assertEqual(core.project_coverage(args)['present'], 1)
            args.apply = True
            for args.expect_missing in (None, 0):
                with self.assertRaises(ValueError):
                    core.project_coverage(args)
            enqueue.assert_not_called()
            args.expect_missing = 1
            self.assertEqual(core.project_coverage(args)['requests'], ['repair'])
            self.assertTrue(enqueue.call_args.kwargs['repair'])

    def test_atomic_wait_reconciles_two_embedding_stages_without_refetch(self):
        results = [{'pending': 1, 'upserts': 0}, {'pending': 1, 'upserts': 2},
                   {'pending': 0, 'completed': 1}]
        with (mock.patch.object(core.atomic, 'discover_reports', return_value=1) as discover,
              mock.patch.object(core.atomic, 'registered_projects', return_value={}),
              mock.patch.object(core.atomic, 'reconcile', side_effect=results) as reconcile,
              mock.patch.object(core.time, 'sleep') as sleep,
              contextlib.redirect_stdout(io.StringIO()) as out):
            core.sync_atomic(discover=True, limit=6, defer_gemini=True, wait_pending=20)
        discover.assert_called_once()
        self.assertEqual(reconcile.call_count, 3)
        self.assertEqual(sleep.call_args_list, [mock.call(10), mock.call(10)])
        metrics = json.loads(out.getvalue().removeprefix('ATOMIC '))
        self.assertEqual((metrics['pending'], metrics['upserts'], metrics['completed']), (0, 2, 1))

    def test_atomic_wait_is_bounded_if_tensor_remains_unavailable(self):
        with (mock.patch.object(core.atomic, 'registered_projects', return_value={}),
              mock.patch.object(core.atomic, 'reconcile', return_value={'pending': 1}) as reconcile,
              mock.patch.object(core.time, 'sleep') as sleep,
              contextlib.redirect_stdout(io.StringIO()) as out):
            core.sync_atomic(discover=False, limit=6, defer_gemini=True, wait_pending=12)
        self.assertEqual(reconcile.call_count, 3)
        self.assertEqual(sleep.call_args_list, [mock.call(10), mock.call(2)])
        self.assertEqual(json.loads(out.getvalue().removeprefix('ATOMIC '))['pending'], 1)

    def test_unit_indexes_docs_before_optional_gemini(self):
        unit = (Path(__file__).parents[2] /
                'hosts/nexus/files/etc/systemd/system/qdrant-memory.service').read_text()
        self.assertLess(unit.index('sync-inbox\n'), unit.index('sync-ops\n'))
        self.assertLess(unit.index('sync-ops\n'), unit.index('sync-hermes\n'))
        self.assertLess(unit.index('sync-hermes\n'), unit.index('sync-chat\n'))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.repo = self.home / 'ops'
        (self.repo / 'docs/current').mkdir(parents=True)
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True)
        self.git('config', 'user.name', 'Test')
        self.git('config', 'user.email', 'test@example.invalid')
        self.doc = self.repo / 'docs/current/project.md'
        self.doc.write_text('# Verified project\n')
        (self.repo / 'host.conf').write_text('original\n')
        self.git('add', 'docs/current/project.md', 'host.conf')
        self.git('commit', '-qm', 'initial verified record')
        patch_home = mock.patch.object(core, 'HOME', self.home)
        patch_home.start()
        self.addCleanup(patch_home.stop)

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), *args],
                              capture_output=True, check=True)

    def test_committed_docs_index_despite_unrelated_dirty_config(self):
        (self.repo / 'host.conf').write_text('locally edited, never indexed\n')
        with mock.patch.object(core, 'update_ops') as update:
            core.sync_ops()
        update.assert_called_once_with(False)

    def test_untracked_ignored_modified_and_staged_docs_are_skipped(self):
        for kind in ('untracked', 'ignored', 'modified', 'staged'):
            with self.subTest(kind=kind):
                if kind in ('untracked', 'ignored'):
                    path = self.repo / 'docs/current/draft.md'
                    if kind == 'ignored':
                        (self.repo / '.gitignore').write_text('draft.md\n')
                    path.write_text('private unfinished notes\n')
                else:
                    path = self.doc
                    path.write_text('unfinished edit\n')
                    if kind == 'staged':
                        self.git('add', 'docs/current/project.md')
                with mock.patch.object(core, 'update_ops') as update:
                    core.sync_ops()
                update.assert_not_called()
                if kind in ('untracked', 'ignored'):
                    path.unlink()
                    if kind == 'ignored':
                        (self.repo / '.gitignore').unlink()
                else:
                    self.git('reset', '-q', 'HEAD', '--', 'docs/current/project.md')
                    self.git('checkout', '--', 'docs/current/project.md')

    def test_changed_markdown_during_index_requires_retry(self):
        def concurrent_edit(_dry_run):
            self.doc.write_text('# Concurrent draft\n')
        with mock.patch.object(core, 'update_ops', side_effect=concurrent_edit):
            with self.assertRaisesRegex(RuntimeError, 'changed during indexing'):
                core.sync_ops()

    def test_missing_git_checkout_fails_closed(self):
        (self.repo / '.git').rename(self.home / 'not-a-checkout')
        with mock.patch.object(core, 'update_ops') as update:
            with self.assertRaisesRegex(RuntimeError, 'Git preflight failed'):
                core.sync_ops()
        update.assert_not_called()

    def test_dry_run_never_calls_apply(self):
        with mock.patch.object(core, 'update_ops') as update:
            core.sync_ops(dry_run=True)
        update.assert_called_once_with(True)


if __name__ == '__main__':
    unittest.main()
