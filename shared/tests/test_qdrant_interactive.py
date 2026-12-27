"""Exercise the interactive MCP boundary and the Tensor queue without inference."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from tensor_gpu_embedding import Queue, QueueError, REVISION, canonical, digest, remote_embed, submit, queue_module

spec = importlib.util.spec_from_file_location("interactive_mcp", SCRIPTS / "qdrant-memory-hermes-mcp.py")
mcp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mcp)


def lookup(**args):
    return {"jsonrpc": "2.0", "id": "lookup", "method": "tools/call",
            "params": {"name": "knowledge_search", "arguments": {"query": "backup timer", **args}}}


class InteractiveRetrieval(unittest.TestCase):
    def setUp(self):
        # Dispatch is tested in-process and via the stdio child; neither may
        # emit synthetic outcomes into the owner's live Nexus audit.
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict('os.environ', {'QDRANT_MEMORY_STATE': temp.name})
        env.start()
        self.addCleanup(env.stop)
        sink = patch.object(mcp.pipeline, 'emit')
        sink.start()
        self.addCleanup(sink.stop)

    def test_lookup_correlation_distinguishes_miss_from_qdrant_error(self):
        with patch.object(mcp, 'published_ops_revision', return_value='a' * 40), \
                patch.object(mcp, 'query_embedding', return_value=[[0.1] * 4096]), \
                patch.object(mcp, 'post', side_effect=[{'result': {'points': []}},
                                                       mcp.URLError('private failure')]), \
                patch.object(mcp.pipeline, 'emit') as emit:
            miss = mcp.dispatch(lookup())['result']['structuredContent']
            failed = mcp.dispatch(lookup())['result']['structuredContent']
        self.assertEqual((miss['status'], failed['status']), ('no_matches', 'qdrant_unavailable'))
        self.assertNotEqual(miss['lookup_id'], failed['lookup_id'])
        self.assertEqual([c.args for c in emit.call_args_list], [
            ('INFO', 'Lookup', 'STARTED'), ('WARNING', 'Lookup', 'NO_MATCHES'),
            ('INFO', 'Lookup', 'STARTED'), ('ERROR', 'Lookup', 'QDRANT_UNAVAILABLE')])
        self.assertNotIn('private failure', str(emit.call_args_list))

    def test_uncertain_remote_submission_does_not_duplicate(self):
        with (patch.dict('os.environ', {'QDRANT_MEMORY_QUERY_FALLBACK_URL': 'http://embedding:11434'}),
              patch.object(mcp, 'interactive_embed', side_effect=mcp.AmbiguousEmbedding),
              patch.object(mcp, 'nexus_query_embed') as cpu):
            with self.assertRaises(mcp.EmbeddingQueueTimeout):
                mcp.query_embedding(['test'], deadline=time.monotonic()+20)
            cpu.assert_not_called()

    def test_ambiguous_remote_reply_never_invokes_cpu(self):
        env = {'QDRANT_MEMORY_QUERY_FALLBACK_URL': 'http://embedding:11434',
               'QDRANT_MEMORY_EMBED_COMMAND': '["test-command"]'}
        with (patch.dict('os.environ', env), patch('tensor_gpu_embedding.subprocess.run') as send,
              patch.object(mcp, 'nexus_query_embed') as cpu):
            for reply in (b'not-json', b'{"job_id":"bad"}', b'{"state":"user","job_id":"unexpected"}'):
                send.return_value.stdout = reply
                with self.assertRaises(mcp.EmbeddingQueueTimeout):
                    mcp.query_embedding(['test'], deadline=time.monotonic()+15)
                cpu.assert_not_called()
            send.return_value.stdout = b'{"state":"user"}'
            mcp.query_embedding(['test'], deadline=time.monotonic()+15)
            cpu.assert_called_once()

    def test_enabled_fallback_preserves_tensor_preference_and_reserves_time(self):
        vector = [[0.01] * 4096]
        with patch.dict('os.environ', {'QDRANT_MEMORY_QUERY_FALLBACK_URL': 'http://embedding:11434'}), \
                patch.object(mcp, 'interactive_embed', return_value=vector) as tensor, \
                patch.object(mcp, 'nexus_query_embed', return_value=vector) as nexus:
            started = time.monotonic()
            deadline = started + 28.5
            self.assertEqual(mcp.query_embedding(['test'], deadline=deadline), vector)
            self.assertLess(tensor.call_args.kwargs['deadline'], deadline - 19)
            nexus.assert_not_called()

            for error in (mcp.EmbeddingQueueTimeout, mcp.HandoffError):
                tensor.side_effect = error
                self.assertEqual(mcp.query_embedding(['test'], deadline=deadline), vector)
                nexus.assert_called_with(['test'], 'http://embedding:11434', deadline=deadline)

    def test_nexus_checks_digest_and_vector_before_returning(self):
        model = {'name': mcp.NEXUS_EMBED_MODEL, 'digest': mcp.NEXUS_EMBED_DIGEST}
        vector = [[0.01] * 4096]
        deadline = time.monotonic() + 10
        with patch.object(mcp, 'nexus_embedding_request', side_effect=[{'models': [model]},
                                                                      {'embeddings': vector}]) as request:
            self.assertEqual(mcp.nexus_query_embed(['test'], 'http://embedding:11434', deadline=deadline), vector)
            self.assertEqual(request.call_args.args[1]['model'], model['name'])
            self.assertFalse(request.call_args.args[1]['truncate'])
        with patch.object(mcp, 'nexus_embedding_request', return_value={'models': [{**model, 'digest': 'other'}]}) as request:
            with self.assertRaises(mcp.HandoffError):
                mcp.nexus_query_embed(['test'], 'http://embedding:11434', deadline=deadline)
            self.assertEqual(request.call_count, 1)
        with patch.object(mcp, 'nexus_embedding_request', side_effect=[{'models': [model]},
                                                                      {'embeddings': [[float('nan')] * 4096]}]):
            with self.assertRaises(mcp.HandoffError):
                mcp.nexus_query_embed(['test'], 'http://embedding:11434', deadline=deadline)

    def test_interactive_expiration_does_not_hold_fifo_or_touch_a_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "queue.sqlite3"
            first = submit(db, ["same input"], interactive=True)
            writer = submit(db, ["same input"])
            self.assertNotEqual(first, writer)
            self.assertEqual(submit(db, ["same input"]), writer)
            with Queue(db) as queue:
                self.assertEqual(queue.fifo_head()["id"], first)
                self.assertIsNone(queue.claim("active", "fixture", kinds=("embedding_batch",), fifo=True))
                self.assertIsNone(queue.claim("idle", "fixture", now=time.time() + 31,
                                              kinds=("embedding_batch",), fifo=True,
                                              expected_job_id=first))
                result = queue.claim("idle", "fixture", now=time.time() + 31,
                                     kinds=("embedding_batch",), fifo=True)
                self.assertEqual(result["id"], writer)
                expired = queue.db.execute("SELECT state, attempts, lease_token FROM jobs WHERE id=?",
                                           (first,)).fetchone()
                self.assertEqual(tuple(expired), ("cancelled", 0, None))

    def test_expiry_never_cancels_claimed_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "queue.sqlite3"
            job = submit(db, ["claimed"], interactive=True)
            with Queue(db) as queue:
                claim = queue.claim("idle", "fixture", kinds=("embedding_batch",), fifo=True)
                self.assertEqual(queue.fifo_head(now=time.time() + 31)["state"], "running")
                with self.assertRaises(QueueError):
                    queue.transition(job, "cancel")
                self.assertEqual(queue.finish(job, "fixture", error="fixture_error",
                                              attempt=claim["attempt"], lease_token=claim["lease_token"]), "failed")

    def test_pending_reply_preserves_id_and_same_process_ping(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "calls"
            stub = Path(tmp) / "queue.py"
            stub.write_text(
                "import json,sys\n"
                "log,action=sys.argv[1:3]\n"
                "with open(log,'a') as out: print(action,file=out)\n"
                "sys.stdin.buffer.read()\n"
                "print(json.dumps({'job_id':'542c4ee6-fe19-42a7-9e53-6dce6396cde0'} "
                "if action=='submit-interactive' else {'state':'pending'}))\n"
            )
            env = {"QDRANT_MEMORY_EMBED_COMMAND": json.dumps([sys.executable, str(stub), str(log)])}
            with patch.dict("os.environ", env):
                start = time.monotonic()
                run = subprocess.run(
                    [sys.executable, "-B", str(SCRIPTS / "qdrant-memory-hermes-mcp.py")],
                    input=json.dumps(lookup(current=False)) + '\n{"jsonrpc":"2.0","id":7,"method":"ping"}\n',
                    capture_output=True, text=True, timeout=32, check=True,
                )
                elapsed = time.monotonic() - start
            reply, pong = map(json.loads, run.stdout.splitlines())
            self.assertEqual(reply["id"], "lookup")
            self.assertEqual(reply["result"]["structuredContent"]["status"], "queue_timeout")
            self.assertTrue(reply["result"]["isError"])
            self.assertEqual(pong, {"jsonrpc": "2.0", "id": 7, "result": {}})
            actions = log.read_text().splitlines()
            self.assertEqual(actions.count("submit-interactive"), 1)
            self.assertEqual(set(actions), {"submit-interactive", "result"})
            self.assertLess(elapsed, 30)
            print(f"Pending lookup and same-process ping: {elapsed:.2f}s")

    def test_failure_is_distinct_and_does_not_query_qdrant(self):
        with patch.object(mcp, "interactive_embed", side_effect=mcp.HandoffError("private exception text")), \
                patch.object(mcp, "post") as post:
            reply = mcp.dispatch(lookup(current=False))
        self.assertEqual(reply["id"], "lookup")
        self.assertEqual(reply["result"]["structuredContent"]["status"], "embedding_failure")
        self.assertNotIn("private exception", json.dumps(reply))
        post.assert_not_called()

    def test_missing_published_git_ref_reports_error_before_embedding(self):
        for args in ({}, {"current": True, "origins": ["ops"]},
                     {"scope": {"project": "ops"}, "limit": 3}):
            with self.subTest(args=args), \
                    patch.object(mcp, "published_ops_revision", return_value=None), \
                    patch.object(mcp, "interactive_embed") as embed, \
                    patch.object(mcp, "post") as post:
                reply = mcp.dispatch(lookup(**args))
                self.assertEqual((reply["jsonrpc"], reply["id"]), ("2.0", "lookup"))
                self.assertTrue(reply["result"]["isError"])
                meta = reply["result"]["structuredContent"]
                self.assertRegex(meta["lookup_id"], r"^[0-9a-f]{32}$")
                self.assertEqual(meta["candidates"], [])
                self.assertEqual({k: meta[k] for k in ('status', 'fallback', 'retry')},
                                 {"status": "git_unavailable", "fallback": "git", "retry": False})
                embed.assert_not_called()
                post.assert_not_called()

    def test_completed_embedding_queries_qdrant_and_verifies_git(self):
        payload = {"origin": "ops", "source": "docs/current/sample.md", "text": "Backup timer"}
        hit = {"id": "fixture", "score": 1, "payload": payload}
        with patch.object(mcp, "interactive_embed", return_value=[[0.0] * 4096]), \
                patch.object(mcp, "published_ops_revision", return_value="a" * 40), \
                patch.object(mcp, "post", return_value={"result": {"points": [hit]}}) as post, \
                patch.object(mcp, "matches_ops_source", side_effect=[True, False]) as verify:
            success = mcp.dispatch(lookup())
            empty = mcp.dispatch(lookup())
        self.assertIn("verified_git_commit", json.dumps(success))
        self.assertFalse(empty["result"]["isError"])
        self.assertEqual(empty["result"]["structuredContent"]["status"], "no_matches")
        self.assertEqual(verify.call_count, 2)
        self.assertEqual(post.call_count, 2)

    def test_ops_lookup_reserves_one_verified_atomic_result_when_docs_crowd_it_out(self):
        docs = [
            {'id': f'doc-{i}', 'score': 0.8, 'payload': {
                'origin': 'ops', 'source': f'docs/current/backup-{i}.md', 'text': f'Backup document {i}'}}
            for i in range(3)
        ]
        atomic = [
            {'id': f'atomic-{i}', 'score': 0.62, 'payload': {
                'origin': 'hermes_atomic', 'repository': 'iragonforce/ops',
                'source': f'docs/current/decision-{i}.md', 'text': f'Verified decision {i}'}}
            for i in range(3)
        ]
        def reply(hits):
            return {'result': {'points': hits}}

        with patch.object(mcp, 'query_embedding', return_value=[[0.0] * 4096]) as embed, \
                patch.object(mcp, 'published_ops_revision', return_value='a' * 40), \
                patch.object(mcp, 'post', side_effect=[reply(docs), reply(atomic)]) as post, \
                patch.object(mcp, 'matches_ops_source', return_value=True), \
                patch.object(mcp, 'matches_current', side_effect=[False, True]) as verify:
            rendered = mcp.search({'query': 'backup timer', 'repository': 'iragonforce/ops', 'limit': 3})
        self.assertIn('id=atomic-1', rendered)
        self.assertNotIn('id=atomic-0', rendered)
        self.assertNotIn('id=atomic-2', rendered)
        self.assertIn('id=doc-0', rendered)
        self.assertIn('id=doc-1', rendered)
        self.assertNotIn('id=doc-2', rendered)
        embed.assert_called_once()
        self.assertEqual(verify.call_count, 2)
        self.assertEqual(post.call_count, 2)
        lane = post.call_args.args[1]
        self.assertEqual(lane['filter']['must'], [
            {'key': 'origin', 'match': {'value': 'hermes_atomic'}},
            {'key': 'repository', 'match': {'value': 'iragonforce/ops'}},
            {'key': 'historical_only', 'match': {'value': False}},
        ])

    def test_end_to_end_deadline_includes_qdrant(self):
        with patch.object(mcp, "INTERACTIVE_SECONDS", 0.05), \
                patch.object(mcp, "interactive_embed", return_value=[[0.0] * 4096]), \
                patch.object(mcp, "post", side_effect=lambda *a, **kw: time.sleep(2)):
            start = time.monotonic()
            reply = mcp.dispatch(lookup(current=False))
            self.assertLess(time.monotonic() - start, 1)
        self.assertEqual(reply["result"]["structuredContent"]["status"], "retrieval_timeout")
        self.assertEqual(mcp.dispatch({"id": 8, "method": "ping"})["result"], {})

    def test_durable_writer_resumes_existing_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            inputs = ["writer retry"]
            job_id = "542c4ee6-fe19-42a7-9e53-6dce6396cde0"
            key = queue_module.typed_idempotency_key("embedding_batch", REVISION, digest(inputs))
            for name, content in (("input-", canonical(inputs)), ("ack-", job_id.encode())):
                path = directory / (name + key)
                path.write_bytes(content)
                path.chmod(0o600)
            recovered = {"revision": REVISION, "digest": digest(inputs), "vectors": [[0.0] * 4096]}
            complete = subprocess.CompletedProcess([], 0, stdout=json.dumps(recovered).encode())
            with patch("tensor_gpu_embedding.subprocess.run", return_value=complete) as run:
                self.assertEqual(remote_embed(inputs, ["fixture"], retry_dir=directory), recovered["vectors"])
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], ["fixture", "result"])
            self.assertEqual(run.call_args.kwargs["input"], job_id.encode())
            self.assertEqual(list(directory.iterdir()), [])



class ScopedQdrantTest(unittest.TestCase):
    def test_scoped_records_exclude_private_unverified_and_wrong_facets(self):
        import uuid

        def hit(origin, source, text):
            return {'id': str(uuid.uuid4()), 'payload': {'origin': origin, 'source': source,
                    'heading': 'Tensor FIFO', 'text': text, 'line_start': 1, 'line_end': 3}}

        hits = [
            hit('hermes_session', 'docs/current/private.md', 'nexus Hermes'),
            hit('ops', 'docs/current/wrong.md', 'hermes on Qubit'),
            hit('ops', 'docs/changes/history.md', 'Nexus Hermes history'),
            hit('ops', 'docs/current/rejected.md', 'Nexus Hermes stale'),
            hit('ops', 'docs/current/correct.md', 'Nexus Hermes behavior'),
        ]
        scope = {'project': 'hermes', 'host': 'nexus', 'component': 'fifo', 'history': True}
        with patch.object(mcp, 'matches_ops_source',
                          side_effect=lambda record, *a, **kw: 'rejected' not in record['source']):
            records = mcp.scoped_records(hits, scope, 'a' * 40, 3)
        self.assertEqual([r['path'] for r in records], ['docs/current/correct.md', 'docs/changes/history.md'])
        self.assertEqual([r['authority'] for r in records], ['git_document', 'historical_git'])

    def test_scoped_mode_cannot_change_origin_budget_or_git_validation(self):
        for invalid in (
                {'origins': ['hermes_session']},
                {'current': False},
                {'limit': 4},
                {'scope': {'project': 'ops', 'unexpected': True}}):
            with self.subTest(invalid=invalid), patch.object(mcp, 'interactive_embed') as embed:
                with self.assertRaises(ValueError):
                    mcp.search({'query': 'test', 'limit': 3, 'scope': {'project': 'ops'}, **invalid})
                embed.assert_not_called()

if __name__ == "__main__":
    unittest.main()
