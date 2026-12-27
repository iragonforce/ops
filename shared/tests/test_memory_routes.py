import tempfile
from pathlib import Path
import uuid
from unittest.mock import patch
import memory_routes as routes
import unittest
from memory_routes import choose_route

class RouteTests(unittest.TestCase):
    def test_priority(self):
        for state, mac, cpu, expected in [
            ('IDLE', True, True, 'tensor'), ('USER', True, True, 'qubit'),
            ('ACTIVE', False, True, 'nexus_cpu'), ('OFFLINE', True, True, 'qubit'),
            ('UNKNOWN', False, False, 'pending'), ('USER', False, True, 'nexus_cpu')]:
            with self.subTest(state=state, mac=mac, cpu=cpu):
                self.assertEqual(choose_route(state, mac, cpu), expected)

    def test_owner_wins(self):
        self.assertEqual(choose_route('IDLE', True, True, owner='qubit'), 'qubit')
        self.assertEqual(choose_route('USER', True, True, owner='tensor'), 'tensor')
        with self.assertRaises(ValueError):
            choose_route('IDLE', True, True, owner='remote_cloud')

    def test_single_writer_all_sources(self):
        import os
        import tensor_gpu_embedding as worker
        values = ['東' * 8000, '🍁' * 8000, 'a', 'b', 'c']
        sent = []
        def submit(batch, command, **opts):
            self.assertLessEqual(len(worker.canonical(batch)), worker.MAX_WIRE_BYTES)
            sent.append(batch)
            return [[float(values.index(x) + 1)] * worker.DIMENSIONS for x in batch]
        with (patch.dict(os.environ, {'QDRANT_MEMORY_EMBED_COMMAND': '["fixture"]'}),
              patch.object(worker, 'remote_embed', submit)):
            result = worker.writer_embed(values, self.fail)
            self.assertEqual([v[0] for v in result], [1, 2, 3, 4, 5])
            self.assertEqual(sent, [values[:1], values[1:4], values[4:]])
            sent.clear()
            with self.assertRaises(worker.HandoffError):
                worker.writer_embed(values + ['a' * 8001], self.fail)
            self.assertFalse(sent)
        import runpy
        for filename in ('qdrant-memory.py', 'git-snapshot-index.py', 'homelab-index-ops.py', 'obsidian-index.py'):
            with self.subTest(filename=filename):
                module = runpy.run_path(str(Path(worker.__file__).with_name(filename)))
                self.assertIs(module['writer_embed'], worker.writer_embed)

    def test_atomic_retries_do_not_submit_twice(self):
        from collections import Counter
        import hermes_atomic_memory as memory
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        saved = {}
        requests = []
        def exchange(path, request):
            op = request['op']
            requests.append(op)
            job = request.get('job_id') or request.get('request_id')
            if op == 'embedding-owner':
                return dict(job_id=job, owner='tensor' if saved else 'absent')
            if op == 'gpu-submit':
                saved.update(job_id=job, state='completed', result=dict(revision=routes.REVISION,
                             digest=routes.digest(request['inputs']), vectors=[[0.3]*4096]))
                raise TimeoutError()
            self.assertEqual(op, 'result')
            return saved
        with (patch.object(memory, 'DEFAULT_STATE', root), patch.object(memory, 'nexus_exchange', exchange),
              patch.object(routes, 'tensor_admission', return_value='USER') as admission):
            def run():
                return memory.embedded(['verified'], memory.outbox, Counter())
            self.assertIsNone(run())
            self.assertNotIn('gpu-submit', requests)
            admission.return_value = 'IDLE'
            with self.assertRaises(TimeoutError):
                run()
            admission.return_value = 'USER'
            self.assertEqual(run(), [[0.3]*4096])
            self.assertEqual(requests.count('gpu-submit'), 1)
            self.assertEqual(len(list((root / 'embedding-routes').glob('*.json'))), 1)

    def test_worker_restart_and_request_boundary(self):
        from importlib.util import module_from_spec, spec_from_file_location
        path = Path(__file__).parents[1] / 'scripts/qwen-embedding-worker.py'
        spec = spec_from_file_location('worker', path)
        worker = module_from_spec(spec)
        spec.loader.exec_module(worker)
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        data = routes.envelope(str(uuid.uuid4()), ['fixture'], 'verify')
        result = dict(digest=data['digest'], revision=data['revision'], vectors=[[0.2]*4096])
        with (patch.object(worker, 'ready', return_value=False) as gate,
              patch.object(worker.activity, 'notify') as notify,
              patch.object(routes, 'ollama_vectors', return_value=result) as embed):
            with self.assertRaises(ValueError):
                worker.submit('qubit', root, dict(data, endpoint='untrusted'))
            self.assertEqual(worker.submit('qubit', root, data)['state'], 'not_accepted')
            embed.assert_not_called()
            gate.return_value = True
            for _ in range(2):
                self.assertEqual(worker.submit('qubit', root, data)['result'], result)
            self.assertEqual(worker.result(root, data['job_id'])['result'], result)
            embed.assert_called_once()
            self.assertEqual([x.args[3] for x in notify.call_args_list], ['running', 'completed'])
            with self.assertRaises(ValueError):
                worker.submit('qubit', root, routes.envelope(data['job_id'], ['other'], 'verify'))

    def test_idle_signal(self):
        import plistlib
        for values in ([], [{}], [{'HIDIdleTime': 'text'}], [{'HIDIdleTime': 5}]*2):
            self.assertIsNone(routes.hid_idle(plistlib.dumps(values)))
        self.assertEqual(routes.hid_idle(plistlib.dumps([{'HIDIdleTime': 330000000000}])), 330)

    def test_fixed_endpoint(self):
        with patch.object(routes, 'build_opener') as opener:
            with self.assertRaises(ValueError):
                routes.ollama_vectors(['test'], endpoint='http://qdrant-query-embedding:11434', timeout=1, cpu=True)
            opener.assert_not_called()

    def test_capacity_and_identity(self):
        self.assertFalse(routes.capacity(10 << 30, 17 << 30))
        self.assertFalse(routes.capacity(30 << 30, None))
        self.assertTrue(routes.capacity(24 << 30, 18 << 30))
        for v in ([0.0]*4096, [True]*4096, [float('nan')]*4096, [0.1]*4095):
            with self.assertRaises((ValueError, RuntimeError)):
                routes.checked([v], 1)
        self.assertFalse(routes.lan_ok('100.103.67.56', True, True))
        self.assertFalse(routes.lan_ok('192.168.1.4', False, True))
        self.assertTrue(routes.lan_ok('192.168.1.5', True, True))
        for idle, ac, thermal in [(0, True, True), (400, False, True), (400, True, False), (None, True, True)]:
            self.assertFalse(routes.mac_ok(idle, ac, thermal, 24 << 30, 18 << 30))

    def test_restart_and_late_reply(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        job = str(uuid.uuid4())
        data = routes.envelope(job, ['test'], 'index')
        seen = []
        def fail(host, message):
            seen.append(host)
            raise TimeoutError
        with self.assertRaises(TimeoutError):
            routes.route(root, data, 'absent', 'USER', True, False, fail)
        def recover(host, message):
            seen.append(host)
            self.assertEqual(message, {'job_id': job})
            return {'job_id': job, 'state': 'running'}
        routes.route(root, data, 'absent', 'IDLE', False, True, recover)
        self.assertEqual(seen, ['qubit', 'qubit'])
        with self.assertRaises(ValueError):
            routes.route(root, routes.envelope(job, ['changed'], 'index'), 'absent', 'IDLE', True, True, fail)

    def test_no_hosts_waits_without_advancing(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        data = routes.envelope(str(uuid.uuid4()), ['test'], 'index')
        for status, ready in [('absent', False), ('unknown', True)]:
            result = routes.route(root, data, status, 'USER', ready, ready, self.fail)
            self.assertEqual(result['state'], 'pending')
        self.assertFalse(list(root.glob('*.json')))
