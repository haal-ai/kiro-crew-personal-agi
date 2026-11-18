"""Fake-transport tests: never connect to Ollama or load a model."""
import asyncio
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import aiohttp
from backend import local_qwen as q


class Response:
    def __init__(self, raw=None, *, status=200, wire=None, wait=None, error=None):
        self.status = status
        self.wire = wire if wire is not None else json.dumps(raw).encode()
        self.wait, self.error = wait, error
        self.content = self

    async def __aenter__(self): return self
    async def __aexit__(self, *args): return False

    async def iter_chunked(self, size):
        if self.wait: await self.wait.wait()
        if self.error: raise self.error
        for offset in range(0, len(self.wire), size):
            yield self.wire[offset:offset + size]


class Session:
    def __init__(self, factory): self.factory = factory
    async def __aenter__(self):
        if self.factory.enter_wait: await self.factory.enter_wait.wait()
        return self
    async def __aexit__(self, *args): return False
    def post(self, url, **kwargs):
        self.factory.calls.append((url, kwargs))
        self.factory.dispatched.set()
        return self.factory.response


class Factory:
    def __init__(self, response):
        self.response, self.calls, self.options = response, [], []
        self.dispatched = asyncio.Event()
        self.enter_wait = None
    def __call__(self, **kwargs):
        self.options.append(kwargs)
        return Session(self)


class LocalQwenTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.manifest = Path(self.temp.name) / 'app.json'
        self.write_manifest(True)
        self.auth = await q.authorization_from_installed_manifest(self.manifest)
        self.stop = asyncio.Event()
        self.raw = {'model': q.MODEL, 'done': True, 'done_reason': 'stop',
                    'message': {'role': 'assistant', 'content': '{"proposal":"untrusted"}'}}
        self.factory = Factory(Response(self.raw))
        self.patch_session = patch.object(q.aiohttp, 'ClientSession', self.factory)
        self.patch_session.start(); self.addCleanup(self.patch_session.stop)
        # Each test models a fresh process lane; production exposes no reset.
        self.patch_lane = patch.object(q, '_LANE', threading.Lock())
        self.patch_lane.start(); self.addCleanup(self.patch_lane.stop)

    def write_manifest(self, permission, name='personal-hub'):
        self.manifest.write_text(json.dumps({'name': name, 'permissions': {'network': permission}}))

    async def call(self, **kwargs):
        values = dict(authorization=self.auth, request_id='claim-123',
                      remaining_seconds=20, stop=self.stop)
        values.update(kwargs)
        return await q.generate(values.pop('prompt', 'Summarize the cited excerpt.'), **values)

    async def test_exact_transport_and_untrusted_receipt(self):
        receipt = await self.call(timeout_seconds=100)
        self.assertEqual(len(self.factory.calls), 1)
        url, options = self.factory.calls[0]
        self.assertEqual(url, 'http://127.0.0.1:11434/api/chat')
        self.assertFalse(options['allow_redirects']); self.assertIsNone(options['proxy'])
        session = self.factory.options[0]
        self.assertFalse(session['trust_env'])
        self.assertIn('personal-hub', session['headers']['User-Agent'])
        self.assertLessEqual(session['timeout'].total, 20)
        body = json.loads(options['data'])
        self.assertEqual(body['model'], 'qwen3.8:27b')
        self.assertEqual(body['options'], {'num_ctx': 3072, 'num_predict': 384, 'temperature': 0})
        self.assertFalse(body['stream']); self.assertFalse(body['think'])
        self.assertEqual(receipt['raw'], self.raw)
        self.assertTrue(receipt['confirmed_settled']); self.assertTrue(receipt['proposed_only'])
        self.assertFalse(receipt['digest_verified_this_call'])
        self.assertEqual(receipt['request_id'], 'claim-123')
        self.assertIn('started_at', receipt); self.assertIn('finished_at', receipt)
        self.assertGreaterEqual(receipt['elapsed_seconds'], 0)
        self.assertFalse(q._LANE.locked())

    async def test_missing_or_request_data_authorization_refused(self):
        for auth in (None, True, {'permissions': {'network': True}},
                     q.NetworkAuthorization(self.manifest, self.auth.manifest_sha256, object())):
            with self.subTest(auth=auth):
                with self.assertRaises(q.NotDispatched): await self.call(authorization=auth)
        self.assertEqual(self.factory.calls, [])

    async def test_installed_manifest_permission_and_name(self):
        for permission, name in ((False, 'personal-hub'), ('true', 'personal-hub'), (True, 'other')):
            self.write_manifest(permission, name)
            with self.assertRaises(q.NotDispatched):
                await q.authorization_from_installed_manifest(self.manifest)
        self.assertEqual(self.factory.calls, [])

    async def test_manifest_revocation_and_changed_receipt(self):
        self.write_manifest(False)
        with self.assertRaises(q.NotDispatched): await self.call()
        self.write_manifest(True)
        self.manifest.write_text(self.manifest.read_text() + '\n')
        with self.assertRaises(q.NotDispatched): await self.call()
        self.assertEqual(self.factory.calls, [])

    async def test_stop_before_dispatch(self):
        self.stop.set()
        with self.assertRaises(q.NotDispatched): await self.call()
        self.assertEqual(self.factory.calls, [])

    async def test_stop_during_transport_setup_sends_nothing(self):
        self.factory.enter_wait = asyncio.Event()
        task = asyncio.create_task(self.call())
        while not self.factory.options: await asyncio.sleep(0)
        self.stop.set(); self.factory.enter_wait.set()
        with self.assertRaises(q.NotDispatched): await task
        self.assertEqual(self.factory.calls, [])
        self.assertFalse(q._LANE.locked())

    async def test_stop_during_response_waits_and_discards(self):
        release = asyncio.Event()
        self.factory.response = Response(self.raw, wait=release)
        task = asyncio.create_task(self.call())
        await self.factory.dispatched.wait()
        self.stop.set()
        await asyncio.sleep(0)
        self.assertFalse(task.done()); self.assertTrue(q._LANE.locked())
        release.set(); receipt = await task
        self.assertTrue(receipt['confirmed_settled']); self.assertTrue(receipt['discarded'])
        self.assertIsNone(receipt['raw']); self.assertFalse(q._LANE.locked())

    async def test_one_lane_across_callers(self):
        release = asyncio.Event()
        self.factory.response = Response(self.raw, wait=release)
        task = asyncio.create_task(self.call())
        await self.factory.dispatched.wait()
        with self.assertRaises(q.NotDispatched): await self.call(request_id='claim-456')
        release.set(); await task
        self.assertEqual(len(self.factory.calls), 1)

    async def assert_unsettled_and_no_replacement(self, response):
        self.factory.response = response
        with self.assertRaises(q.Unsettled) as caught: await self.call()
        self.assertFalse(caught.exception.receipt['confirmed_settled'])
        self.assertEqual(caught.exception.receipt['request_id'], 'claim-123')
        self.assertTrue(q._LANE.locked())
        with self.assertRaises(q.NotDispatched): await self.call()
        self.assertEqual(len(self.factory.calls), 1)

    async def test_malformed_json_uncertain(self):
        await self.assert_unsettled_and_no_replacement(Response(wire=b'{'))

    async def test_partial_or_missing_terminal_uncertain(self):
        await self.assert_unsettled_and_no_replacement(Response({**self.raw, 'done': False}))

    async def test_wrong_model_uncertain(self):
        await self.assert_unsettled_and_no_replacement(Response({**self.raw, 'model': 'other'}))

    async def test_remote_metadata_refused(self):
        await self.assert_unsettled_and_no_replacement(Response({**self.raw, 'remote_host': 'cloud'}))

    async def test_malformed_message_uncertain(self):
        await self.assert_unsettled_and_no_replacement(Response({**self.raw, 'message': {}}))

    async def test_redirect_not_followed_or_retried(self):
        await self.assert_unsettled_and_no_replacement(Response(status=302))

    async def test_disconnect_uncertain(self):
        await self.assert_unsettled_and_no_replacement(Response(error=aiohttp.ClientPayloadError('lost body')))

    async def test_timeout_uncertain(self):
        self.factory.response = Response(self.raw, wait=asyncio.Event())
        with self.assertRaises(q.Unsettled) as caught: await self.call(timeout_seconds=.02)
        self.assertIn('TimeoutError', caught.exception.reason)
        self.assertTrue(q._LANE.locked()); self.assertEqual(len(self.factory.calls), 1)

    async def test_cancellation_uncertain(self):
        self.factory.response = Response(self.raw, wait=asyncio.Event())
        task = asyncio.create_task(self.call())
        await self.factory.dispatched.wait(); task.cancel()
        with self.assertRaises(q.Unsettled) as caught: await task
        self.assertEqual(caught.exception.reason, 'task_cancelled_after_dispatch')
        self.assertTrue(q._LANE.locked()); self.assertEqual(len(self.factory.calls), 1)

    async def test_oversize_response_uncertain(self):
        await self.assert_unsettled_and_no_replacement(Response(wire=b' ' * (q.LIMITS['max_response_bytes'] + 1)))

    async def test_input_and_budget_bounds_send_nothing(self):
        cases = ({'prompt': 'x' * 4001}, {'prompt': '\U0001f600' * 4000},
                 {'remaining_seconds': 0}, {'remaining_seconds': float('nan')},
                 {'remaining_seconds': float('inf')}, {'timeout_seconds': -1},
                 {'timeout_seconds': True}, {'request_id': ''}, {'request_id': 'x' * 129},
                 {'prompt': '\ud800'})
        for case in cases:
            with self.subTest(case=str(case)[:70]):
                with self.assertRaises(q.NotDispatched): await self.call(**case)
        self.assertEqual(self.factory.calls, [])

    async def test_budget_consumed_before_dispatch(self):
        original = q.authorization_from_installed_manifest
        async def delayed(path):
            await asyncio.sleep(.02)
            return await original(path)
        with patch.object(q, 'authorization_from_installed_manifest', delayed):
            with self.assertRaises(q.NotDispatched): await self.call(remaining_seconds=.005)
        self.assertEqual(self.factory.calls, [])

    async def test_setup_cancellation_sends_nothing(self):
        self.factory.enter_wait = asyncio.Event()
        task = asyncio.create_task(self.call())
        while not self.factory.options: await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(q.NotDispatched): await task
        self.assertEqual(self.factory.calls, []); self.assertFalse(q._LANE.locked())

    async def test_terminal_receipt_survives_cleanup_failure(self):
        async def broken_exit(session, *args): raise aiohttp.ClientError('cleanup failed')
        with patch.object(Session, '__aexit__', broken_exit):
            receipt = await self.call()
        self.assertTrue(receipt['confirmed_settled']); self.assertFalse(q._LANE.locked())


if __name__ == '__main__': unittest.main()
