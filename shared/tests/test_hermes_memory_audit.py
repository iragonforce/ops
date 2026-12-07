"""Exercise the bounded Hermes memory audit at its Qdrant and Git boundaries."""

import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from hermes_memory_audit import run_audit


class MemoryAuditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = self.root / 'ops'
        self.repo.mkdir()
        self.git('init', '-q')
        self.git('remote', 'add', 'origin', 'https://github.com/iragonforce/ops.git')
        self.path = 'docs/current/example.md'
        (self.repo / self.path).parent.mkdir(parents=True)
        self.public = '# Timer\n\nThe documented timer interval is 20 minutes.\n'
        (self.repo / self.path).write_text(self.public)
        self.git('add', '.')
        self.git('-c', 'user.email=audit@example.com', '-c', 'user.name=Audit fixture',
                 'commit', '-qm', 'fixture')
        self.git('update-ref', 'refs/remotes/origin/consolidate', 'HEAD')
        self.private = 'private conversation with fixture-only secret'
        self.points = {
            1: {'id': 1, 'payload': {'origin': 'hermes_chat', 'source': 'protected-source',
                                     'text': self.private}},
            2: {'id': 2, 'payload': self.payload(self.public)},
            3: {'id': 3, 'payload': self.payload(self.public.replace('20', '99'))},
            4: {'id': 4, 'payload': {'origin': 'future_fixture_origin', 'text': 'future source'}},
        }
        self.state = self.root / 'private'
        self.calls = []

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), *args], check=True,
                              capture_output=True).stdout.decode().strip()

    def payload(self, text):
        return {'origin': 'ops', 'source': self.path, 'heading': 'Timer',
                'line_start': 1, 'line_end': 3, 'text': text,
                'content_sha256': hashlib.sha256(f'Timer\n1\n{text}'.encode()).hexdigest()}

    def qdrant(self, url, data=None, method=None):
        self.calls.append((url, data, method))
        if url.endswith('/count'):
            return {'status': 'ok', 'result': {'count': len(self.points)}}
        if url.endswith('/scroll'):
            ids = [pid for pid in self.points if pid >= data.get('offset', 0)]
            page = [self.points[pid] for pid in ids[:data['limit']]]
            remaining = ids[data['limit']:]
            return {'status': 'ok', 'result': {'points': page,
                    'next_page_offset': remaining[0] if remaining else None}}
        if url.endswith('/points'):
            return {'status': 'ok', 'result': [json.loads(json.dumps(self.points[pid]))
                                               for pid in data['ids'] if pid in self.points]}
        if '/payload?' in url:
            db = self.state / 'hermes-memory-audit.sqlite3'
            with sqlite3.connect(db) as conn:
                saved, applied = conn.execute('SELECT original, applied FROM backups').fetchone()
            pid = data['filter']['must'][0]['has_id'][0]
            self.assertEqual(json.loads(saved), self.points[pid])
            self.assertEqual(applied, 0)
            self.assertEqual(data['filter']['must'][2]['match']['value'],
                             self.points[pid]['payload']['content_sha256'])
            self.points[pid]['payload'].update(data['payload'])
            return {'status': 'ok', 'result': {'status': 'completed'}}
        raise AssertionError(f'Unexpected endpoint {url}')

    def run_audit(self, **options):
        return run_audit(request=self.qdrant, qdrant='http://fixture', collection='memory',
                         state_dir=self.state, ops_repo=self.repo, **options)

    def test_inventory_resumes_and_includes_unexpected_origin_without_cloud_disclosure(self):
        prompts = []

        def gemini(instructions, data):
            prompts.append(json.dumps(data))
            return {'findings': [{'index': item['index'], 'status': 'review_needed'}
                                 for item in data['evidence']]}

        first = self.run_audit(limit=2, gemini=gemini, public_allowed=lambda text: True)
        self.assertEqual(first['inventoried'], 2)
        self.assertFalse(first['inventory_complete'])
        second = self.run_audit(limit=2, gemini=gemini, public_allowed=lambda text: True)
        self.assertEqual(second['inventoried'], 4)
        self.assertTrue(second['inventory_complete'])
        self.assertEqual(second['origins'], {'ops': 2, 'hermes_chat': 1, 'future_fixture_origin': 1})
        self.assertEqual([data.get('offset') for url, data, _ in self.calls if url.endswith('/scroll')],
                         [None, 3])
        self.assertTrue(prompts)
        self.assertIn('20 minutes', ''.join(prompts))
        self.assertNotIn('99 minutes', ''.join(prompts))
        self.assertNotIn(self.private, ''.join(prompts))
        db = self.state / 'hermes-memory-audit.sqlite3'
        self.assertEqual(db.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(self.private.encode(), db.read_bytes())
        with sqlite3.connect(db) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM findings').fetchone()[0], 4)

    def test_provider_failure_preserves_inventory_and_bounded_retry(self):
        def provider_error(*args):
            raise RuntimeError('contains sensitive response')

        first = self.run_audit(limit=4, gemini=provider_error, public_allowed=lambda text: True)
        self.assertEqual(first['model_status'], 'provider_error')
        self.assertEqual(first['inventoried'], 4)
        second = self.run_audit(limit=4, gemini=lambda *args: {'findings': []},
                                public_allowed=lambda text: True)
        self.assertEqual(second['model_status'], 'invalid_response')
        self.assertEqual(sum(url.endswith('/scroll') for url, _, _ in self.calls), 1)

    def test_baseline_queues_all_verified_records_and_prioritizes_changed_spans(self):
        alternate = self.public + '\n# Second section\n\nAnother stable statement from the source.\n'
        (self.repo / self.path).write_text(alternate)
        self.git('-c', 'user.email=audit@example.com', '-c', 'user.name=Audit fixture',
                 'commit', '-qam', 'second section')
        self.git('update-ref', 'refs/remotes/origin/consolidate', 'HEAD')
        excerpt = '# Second section\n\nAnother stable statement from the source.\n'
        second = dict(self.payload(excerpt), heading='Second section', line_start=5, line_end=7,
                      content_sha256=hashlib.sha256(f'Second section\n5\n{excerpt}'.encode()).hexdigest())
        self.points[5] = {'id': 5, 'payload': second}
        self.run_audit(model_limit=0)
        excerpts_verified = []

        def gemini(_instructions, data):
            excerpts_verified.extend(item['indexed_span_verified'] for item in data['evidence'])
            return {'findings': [{'index': item['index'], 'status': 'review_needed'}
                                 for item in data['evidence']]}

        checked = self.run_audit(review_verified=True, model_limit=24, gemini=gemini,
                                 public_allowed=lambda text: True)
        self.assertEqual(excerpts_verified, [False, True, True])
        self.assertEqual(checked['model_reviewed'], 3)
        self.assertEqual(checked['model_pending'], 0)

    def test_exact_supersession_backs_up_before_write_and_is_idempotent(self):
        old = self.payload(self.public)
        old.update(line_start=2, line_end=4,
                   content_sha256=hashlib.sha256(f'Timer\n2\n{self.public}'.encode()).hexdigest())
        self.points[3] = {'id': 3, 'payload': old, 'vector': [1.0, 0.0]}
        preimage = json.loads(json.dumps(self.points[3]))
        self.run_audit()
        self.assertEqual(self.run_audit(apply_ids=(3,))['applied_ids'], [3])
        self.assertEqual(self.run_audit(apply_ids=(3,))['applied_ids'], [3])
        self.assertEqual(self.points[3]['payload']['memory_audit_superseded_by'], 2)
        self.assertEqual(self.points[3]['vector'], preimage['vector'])
        self.assertEqual(sum('/payload?' in url for url, _, _ in self.calls), 1)

    def test_unverified_conflict_cannot_mark_a_point(self):
        self.points[3]['vector'] = [1.0, 0.0]
        self.run_audit()
        with self.assertRaisesRegex(RuntimeError, 'no independently verified equivalent replacement'):
            self.run_audit(apply_ids=(3,))
        self.assertEqual(sum('/payload?' in url for url, _, _ in self.calls), 0)

    def test_directed_correction_requires_both_sides_of_published_change(self):
        prior = self.git('rev-parse', 'HEAD')
        newer = self.public.replace('20', '25')
        (self.repo / self.path).write_text(newer)
        self.git('-c', 'user.email=audit@example.com', '-c', 'user.name=Audit fixture',
                 'commit', '-qam', 'change timer')
        self.git('update-ref', 'refs/remotes/origin/consolidate', 'HEAD')
        self.points[2]['vector'] = [1.0, 0.0]
        self.points[3] = {'id': 3, 'payload': self.payload(newer)}
        self.run_audit()
        self.assertEqual(self.run_audit(apply_ids=('2=3',))['applied_ids'], [2])
        self.assertEqual(self.points[2]['payload']['memory_audit_prior_revision'], prior)
        self.assertEqual(self.points[2]['payload']['memory_audit_superseded_by'], 3)

    def test_directed_correction_refuses_original_without_public_history(self):
        self.points[3]['vector'] = [1.0, 0.0]
        self.run_audit()
        with self.assertRaisesRegex(RuntimeError, 'public Git history does not corroborate'):
            self.run_audit(apply_ids=('3=2',))
        self.assertEqual(sum('/payload?' in url for url, _, _ in self.calls), 0)

    def test_atomic_provenance_pins_exact_published_lines_and_preserves_history(self):
        historical_path = 'docs/changes/example.md'
        (self.repo / historical_path).parent.mkdir()
        (self.repo / historical_path).write_text(self.public)
        self.git('add', '.')
        self.git('-c', 'user.email=audit@example.com', '-c', 'user.name=Audit fixture',
                 'commit', '-qm', 'publish historical report')
        self.git('update-ref', 'refs/remotes/origin/consolidate', 'HEAD')
        text = self.public.splitlines()[2]
        atomic = {'origin': 'hermes_atomic', 'repository': 'iragonforce/ops', 'text': text,
                  'verification': 'published_git_excerpt', 'heading': 'Timer',
                  'record_status': 'verified', 'historical_only': False, 'line_start': 3, 'line_end': 3,
                  'indexed_snapshot_commit': self.git('rev-parse', 'HEAD'),
                  'content_sha256': hashlib.sha256(text.encode()).hexdigest()}
        self.points[5] = {'id': 5, 'payload': dict(atomic, source=self.path)}
        self.points[6] = {'id': 6, 'payload': dict(atomic, source=historical_path)}
        self.points[7] = {'id': 7, 'payload': dict(atomic, source=self.path, line_start=2, line_end=2)}
        (self.repo / historical_path).write_text(self.public.replace('20', '75'))
        self.git('-c', 'user.email=audit@example.com', '-c', 'user.name=Audit fixture',
                 'commit', '-qam', 'revise historical notes')
        self.git('update-ref', 'refs/remotes/origin/consolidate', 'HEAD')
        evidence = []

        def gemini(_instructions, data):
            evidence.extend(data['evidence'])
            return {'findings': [{'index': item['index'], 'status': 'review_needed'}
                                 for item in data['evidence']]}

        report = self.run_audit(review_verified=True, gemini=gemini, public_allowed=lambda text: True)
        self.assertEqual(report['source_types']['hermes_atomic_excerpt'], 3)
        self.assertEqual(report['classifications']['verified_public'], 2)
        self.assertEqual(report['classifications']['verified_public_historical'], 1)
        self.assertEqual(report['classifications']['atomic_provenance_unverified'], 1)
        historical = next(item for item in evidence if item['source'] == historical_path)
        self.assertEqual(historical['revision'], atomic['indexed_snapshot_commit'])
        self.assertIn('20 minutes', historical['public_excerpt'])
        self.assertNotIn('75 minutes', historical['public_excerpt'])

    def test_cross_origin_exact_public_corroboration_reuses_model_review(self):
        private_source = 'private obsidian fixture path'
        self.points[5] = {'id': 5, 'payload': {'origin': 'obsidian_history', 'source': private_source,
                                             'text': self.public}}
        prompts = []

        def gemini(_instructions, data):
            prompts.append(json.dumps(data))
            return ({'findings': [{'index': item['index'], 'status': 'consistent'}
                                  for item in data['evidence']]},
                    {'prompt_tokens': 100, 'completion_tokens': 20, 'total_tokens': 120})

        report = self.run_audit(review_verified=True, gemini=gemini, public_allowed=lambda text: True)
        self.assertEqual(report['public_text_corroborated'], {'obsidian_history': 1})
        self.assertEqual(report['public_text_model_reviewed'], {'obsidian_history': 1})
        self.assertEqual(report['model_batches']['total_tokens'], 120)
        self.assertEqual(len(prompts), 1)
        self.assertEqual(prompts[0].count('20 minutes'), 2)
        self.assertNotIn(private_source, prompts[0])
        with sqlite3.connect(self.state / 'hermes-memory-audit.sqlite3') as conn:
            self.assertEqual(conn.execute('SELECT point_id, public_id, model_status FROM corroborations').fetchone(),
                             ('5', '2', 'consistent'))
            self.assertEqual(conn.execute("SELECT disposition FROM findings WHERE id='5'").fetchone()[0],
                             'historical_source_unverified')


if __name__ == '__main__':
    unittest.main()
