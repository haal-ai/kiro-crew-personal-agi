import asyncio
import json
import sqlite3
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from backend.routes import dispatch, register_routes
from backend.store import Store


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.ctx=SimpleNamespace(data_dir=Path(self.temp.name),scrub=None)
        self.auth_flags={}
        @web.middleware
        async def auth(request,handler):
            user=request.headers.get('X-Test-User')
            if user:request['user']=user
            request.update(self.auth_flags)
            return await handler(request)
        app=web.Application(middlewares=[auth])
        async def handle(request):return await dispatch(request,self.ctx)
        for route in register_routes(self.ctx):app.router.add_route(route.method,'/api/apps/personal-hub'+route.path,handle)
        self.client=TestClient(TestServer(app));await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def test_unauthenticated_reads_and_writes_fail_closed(self):
        for method,path in [('get','state'),('post','capture'),('post','decision'),('post','export'),
                            ('get','initiatives'),('post','initiative_save'),('post','initiative_folder_save'),
                            ('post','initiative_mapping_suggest'),('post','initiative_mapping_review')]:
            response=await getattr(self.client,method)('/api/apps/personal-hub/'+path,json={})
            self.assertEqual(response.status,401)
        self.assertEqual(list(Path(self.temp.name).iterdir()),[])

    async def test_initiative_routes_are_account_scoped_and_saves_require_post(self):
        headers = {'X-Test-User': 'alice'}
        root = '/api/apps/personal-hub/'
        response = await self.client.post(root+'initiative_save', headers=headers,
                                          json={'title': 'Local AI', 'why': 'Test private inference.'})
        self.assertEqual(response.status, 200)
        initiative = await response.json()
        response = await self.client.post(root+'initiative_folder_save', headers=headers, json={
            'label': 'Private studies', 'provider': 'local', 'locator': '/work/studies',
            'initiative_ids': [initiative['id']], 'all_initiatives': False, 'recursive': True})
        self.assertEqual(response.status, 200)
        for user, count in [('alice', 1), ('bob', 0)]:
            response = await self.client.get(root+'initiatives', headers={'X-Test-User': user})
            view = await response.json()
            self.assertEqual(len(view['initiatives']), count)
            self.assertEqual(len(view['folders']), count)
        response = await self.client.post(root+'initiative_save', headers={'X-Test-User': 'bob'},
                                          json={**initiative, 'why': 'Cannot edit Alice.'})
        self.assertEqual(response.status, 400)
        for action in ('initiative_save', 'initiative_folder_save'):
            response = await self.client.get(root+action, headers=headers)
            self.assertEqual(response.status, 400)

    async def test_authenticated_users_cannot_read_each_others_sources(self):
        r=await self.client.post('/api/apps/personal-hub/capture',json={'text':'Alice private source'},headers={'X-Test-User':'alice'})
        self.assertEqual(r.status,200)
        for user,count in [('alice',1),('bob',0)]:
            r=await self.client.get('/api/apps/personal-hub/state',headers={'X-Test-User':user})
            self.assertEqual(len((await r.json())['sources']),count)

    async def test_coding_history_needs_a_dashboard_owner_session_before_any_file_read(self):
        with patch('backend.coding_history.CodingHistory.action') as reader:
            for user in ('alice', 'bob'):
                response = await self.client.post('/api/apps/personal-hub/coding_history',
                    json={'action': 'search', 'providers': ['codex', 'devin'], 'query': 'Personal AGI',
                          'is_dashboard_user': True, 'owner': True},
                    headers={'X-Test-User': user})
                self.assertEqual(response.status, 403)
            reader.assert_not_called()

    async def test_coding_history_accepts_owner_cookie_but_not_app_or_agent_credentials(self):
        self.auth_flags={'is_dashboard_user':True,'auth_from_query_token':False}
        payload={'action':'search','providers':['codex'],'query':'Personal AGI'}
        with patch('kiro_crew.dashboard.handlers.source_providers.is_owner_dashboard_request',return_value=True), \
             patch('backend.coding_history.CodingHistory.action',return_value={'items':[]}) as reader:
            response=await self.client.post('/api/apps/personal-hub/coding_history',
                                           json=payload,headers={'X-Test-User':'owner'})
            self.assertEqual(response.status,200)
            reader.assert_called_once()
            for changed in ({'app':'an-app'},{'internal_auth':True},{'auth_from_query_token':True}):
                reader.reset_mock()
                self.auth_flags={'is_dashboard_user':True,'auth_from_query_token':False,**changed}
                response=await self.client.post('/api/apps/personal-hub/coding_history',
                                               json=payload,headers={'X-Test-User':'owner'})
                self.assertEqual(response.status,403)
                reader.assert_not_called()

    async def test_slow_store_does_not_block_gateway_loop(self):
        import time
        original=Store.state
        def slow(store):time.sleep(.12);return original(store)
        with patch.object(Store,'state',slow):
            request=asyncio.create_task(self.client.get('/api/apps/personal-hub/state',headers={'X-Test-User':'alice'}))
            start=asyncio.get_running_loop().time()
            await asyncio.sleep(.02)
            self.assertLess(asyncio.get_running_loop().time()-start,.08)
            self.assertEqual((await request).status,200)

    async def test_invalid_payload_returns_reviewable_error(self):
        r=await self.client.post('/api/apps/personal-hub/capture',json={'text':''},headers={'X-Test-User':'alice'})
        self.assertEqual(r.status,400)
        self.assertIn('error',await r.json())

    async def test_database_contention_returns_retryable_status_without_replaying_action(self):
        error=sqlite3.OperationalError('database is locked')
        error.sqlite_errorcode=sqlite3.SQLITE_BUSY | (2 << 8)
        with patch.object(Store,'capture',side_effect=error) as capture:
            response=await self.client.post('/api/apps/personal-hub/capture',json={'text':'Save this once'},headers={'X-Test-User':'alice'})
        self.assertEqual(response.status,503)
        self.assertEqual(response.headers['Retry-After'],'2')
        body=await response.json()
        self.assertEqual(body['code'],'knowledge_store_busy')
        self.assertNotIn('OperationalError',body['error'])
        self.assertEqual(capture.call_count,1)

    async def test_database_busy_read_has_a_clear_retry_hint(self):
        with patch.object(Store,'state',side_effect=sqlite3.OperationalError('database table is locked')):
            response=await self.client.get('/api/apps/personal-hub/state',headers={'X-Test-User':'alice'})
        self.assertEqual(response.status,503)
        self.assertEqual((await response.json())['retry_after_seconds'],2)


if __name__=='__main__':unittest.main()


class SessionStatusRouteTests(unittest.IsolatedAsyncioTestCase):
    """Evidence links to a conversation report whether it can still be opened."""
    async def asyncSetUp(self):
        from backend.routes import _store
        from backend.brain import Brain
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        live = {'open-one'}
        state = SimpleNamespace(get_slot=lambda key: object() if key in live else None)
        app = web.Application()
        self.ctx = SimpleNamespace(data_dir=Path(self.temp.name), http_app={'state': state}, name='personal-hub', config={},
                                   logger=SimpleNamespace(warning=lambda *a, **k: None))
        brain = Brain(_store(self.ctx, 'alice')); brain.configure({})
        brain.capture({'items': [
            {'key': 'session:open-one', 'title': 'Open talk', 'text': 'Saved text one', 'kind': 'session', 'url': '/chat?sid=open-one'},
            {'key': 'session:closed-one', 'title': 'Closed talk', 'text': 'Saved text two', 'kind': 'session', 'url': '/chat?sid=closed-one'}]})

        @web.middleware
        async def auth(request, handler):
            user = request.headers.get('X-Test-User')
            if user: request['user'] = user
            return await handler(request)
        app = web.Application(middlewares=[auth])
        async def handle(request): return await dispatch(request, self.ctx)
        for route in register_routes(self.ctx): app.router.add_route(route.method, '/api/apps/personal-hub' + route.path, handle)
        self.client = TestClient(TestServer(app)); await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        from backend.brain_runtime import shutdown
        self.addAsyncCleanup(shutdown, self.ctx)

    async def status(self, key, user='alice'):
        r = await self.client.post('/api/apps/personal-hub/brain_session_status', json={'key': key}, headers={'X-Test-User': user})
        return r.status, await r.json()

    async def test_open_and_closed_conversations_are_reported(self):
        self.assertEqual(await self.status('open-one'), (200, {'open': True}))
        self.assertEqual(await self.status('closed-one'), (200, {'open': False}))

    async def test_only_cited_conversations_of_this_user_can_be_checked(self):
        code, body = await self.status('not-cited')
        self.assertNotEqual(code, 200); self.assertIn('not part of your evidence', body.get('error', ''))
        code, _ = await self.status('open-one', user='bob')
        self.assertNotEqual(code, 200)
        for bad in ('', 'a b', 'x' * 201):
            code, _ = await self.status(bad)
            self.assertNotEqual(code, 200)
