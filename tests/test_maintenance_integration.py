import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from backend.routes import dispatch, register_routes, _store
from backend.library import Library
from backend.maintenance import Maintenance
from backend.maintenance_integration import get_runner, on_shutdown, CACHE_KEY
from tests.test_maintenance_runner import FakeNative


class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        @web.middleware
        async def auth(request, handler):
            user = request.headers.get('X-Test-User')
            if user: request['user'] = user
            return await handler(request)
        app = web.Application(middlewares=[auth]); app['state'] = object()
        self.ctx = SimpleNamespace(data_dir=Path(self.tmp.name), http_app=app, name='personal-hub', config={})
        async def handler(request): return await dispatch(request, self.ctx)
        for route in register_routes(self.ctx): app.router.add_route(route.method, '/api/apps/personal-hub' + route.path, handler)
        self.client = TestClient(TestServer(app)); await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.addAsyncCleanup(on_shutdown, self.ctx)
        self.store = _store(self.ctx, 'alice'); self.lib = Library(self.store)
        self.source = self.store.capture({'text': 'Evidence for shared dependency.'})
        self.a = self.lib.save({'title': 'A', 'sources': [self.source['id']]})
        self.b = self.lib.save({'title': 'B', 'sources': [self.source['id']]})

    async def post(self, action, data, user='alice', status=200):
        response = await self.client.post('/api/apps/personal-hub/' + action, json=data, headers={'X-Test-User': user})
        body = await response.json()
        self.assertEqual(response.status, status, body)
        return body

    def links(self):
        data = {'from': self.a['id'], 'to': self.b['id'], 'reason': 'Shared dependency',
                'citations': [{'id': self.source['id'], 'version': 1}]}
        return self.lib.relate(data), self.lib.relate(data)

    async def test_repository_metadata_and_equivalence_are_same_user_only(self):
        with self.store.db() as db:
            self.store._put(db, 'repository-collection', {'id': 'alice-repo', 'hidden': False})
        alice = await self.post('repository_sources', {})
        self.assertEqual(alice['collections'][0]['id'], 'alice-repo')
        self.assertEqual((await self.post('repository_sources', {}, user='bob'))['collections'], [])
        await self.post('repository_sources', {'op': 'hide', 'id': 'alice-repo'}, user='bob', status=400)
        await self.post('source_equivalence', {'id': self.source['id'], 'from_version': 1, 'to_version': 2}, user='bob', status=400)
        response = await self.client.post('/api/apps/personal-hub/repository_sources', json={})
        self.assertEqual(response.status, 401)

    async def test_legacy_autonomous_entrypoints_cannot_bypass_daily_cap(self):
        before=Maintenance(self.store).state()
        for action,operations in [('exploration',('start','resume','reserve')),('cleanup',('start','resume','scan'))]:
            for operation in operations:
                result=await self.post(action,{'operation':operation,'subject_id':self.a['id'],'id':'legacy'},status=400)
                self.assertIn('shared daily-budget',result['error'])
        self.assertEqual(Maintenance(self.store).state(),before)
        await self.post('exploration',{'operation':'view','subject_id':self.a['id']})
        await self.post('cleanup',{'operation':'view','subject_id':self.a['id']})
        self.assertEqual(Maintenance(self.store).state(),before)

    async def test_repository_scope_authenticated_roundtrip(self):
        scope={'version':1,'selected_ids':[],'excluded_ids':['explicit-optout']}
        result=await self.post('library_input',{'query':'Saved query','repository_scope':scope})
        self.assertEqual(result['repository_scope'],scope)
        response=await self.client.get('/api/apps/personal-hub/library_input',headers={'X-Test-User':'alice'})
        self.assertEqual((await response.json())['repository_scope'],scope)
        other=await self.client.get('/api/apps/personal-hub/library_input',headers={'X-Test-User':'bob'})
        self.assertNotIn('repository_scope',await other.json())
        self.assertEqual((await self.post('library_input',{'note':'Updated'}))['repository_scope'],scope)

    async def test_ui_navigation_authenticated_roundtrip(self):
        navigation={'version':1,'section':'Connect','subject_id':self.a['id'],'repository_query':'Agent Commander'}
        result=await self.post('library_input',{'ui_navigation':navigation})
        self.assertEqual(result['ui_navigation'],navigation)
        response=await self.client.get('/api/apps/personal-hub/library_input',headers={'X-Test-User':'alice'})
        self.assertEqual((await response.json())['ui_navigation'],navigation)
        other=await self.client.get('/api/apps/personal-hub/library_input',headers={'X-Test-User':'bob'})
        self.assertNotIn('ui_navigation',await other.json())
        await self.post('library_input',{'ui_navigation':navigation},user='bob',status=400)
        response=await self.client.post('/api/apps/personal-hub/library_input',json={'ui_navigation':navigation})
        self.assertEqual(response.status,401)
        self.assertEqual((await self.post('library_input',{'note':'Updated'}))['ui_navigation'],navigation)

    async def test_portable_collection_http_preview_apply_and_account_isolation(self):
        exported=await self.post('knowledge_export',{})
        bundle=exported['bundle']
        # An empty different account is a new physical app database, not native Knowledge.
        preview=await self.post('knowledge_import_preview',{'bundle':bundle},user='bob')
        self.assertTrue(preview['can_apply'])
        result=await self.post('knowledge_import_apply',{'bundle':bundle,'bundle_digest':preview['bundle_digest'],
                              'target_fingerprint':preview['target_fingerprint'],'confirm':True},user='bob')
        self.assertEqual(result['collection_id'],exported['collection_id'])
        status=await self.client.get('/api/apps/personal-hub/knowledge_exposure_status',headers={'X-Test-User':'bob'})
        self.assertFalse((await status.json())['enabled'])
        await self.post('knowledge_exposure_config',{'version':1,'enabled':True,'subject_ids':[self.a['id']],'run_ids':[]})
        response=await self.client.get('/api/apps/personal-hub/knowledge_exposure',headers={'X-Test-User':'alice'})
        body=await response.json(); self.assertEqual(response.status,200,body)
        self.assertEqual(body['records'][0]['body']['id'],self.a['id'])
        response=await self.client.get('/api/apps/personal-hub/knowledge_exposure',headers={'X-Test-User':'bob'})
        self.assertEqual(response.status,400)  # bob's explicit exposure is still off
        response=await self.client.get('/api/apps/personal-hub/knowledge_exposure')
        self.assertEqual(response.status,401)
        response=await self.client.post('/api/apps/personal-hub/knowledge_import_apply',json={'bundle':bundle})
        self.assertEqual(response.status,401)
        response=await self.client.get('/api/apps/personal-hub/knowledge_exposure?subject_ids=unselected',headers={'X-Test-User':'alice'})
        self.assertEqual(response.status,400)

    async def test_portable_http_rejects_duplicate_json_keys_and_nonfinite_payload(self):
        for body in ('{"bundle":{},"bundle":{}}','{"bundle":{"value":NaN}}'):
            response=await self.client.post('/api/apps/personal-hub/knowledge_import_preview',data=body,
                headers={'X-Test-User':'alice','Content-Type':'application/json'})
            self.assertEqual(response.status,400,await response.text())

    async def test_authenticated_runner_cache_and_cross_user_plan_refusal(self):
        config = await self.post('maintenance_config', {})
        self.assertEqual(config['settings']['dreaming']['budget_seconds'], 1800)
        first = get_runner(self.store, self.ctx)
        self.assertIs(first, get_runner(_store(self.ctx, 'alice'), self.ctx))
        plan = await self.post('maintenance_plan', {'mode': 'dreaming', 'subject_ids': [self.a['id']]})
        self.assertIn('id', plan['plan'])
        await self.post('maintenance_start', {'plan_id': plan['plan']['id'], 'operation_id': 'bad-user'}, user='bob', status=400)
        self.assertEqual((await self.post('maintenance_status', {}, user='bob'))['runs'], [])

    async def test_post_required_for_config_writes_and_no_unauthenticated_runner(self):
        response = await self.client.post('/api/apps/personal-hub/maintenance_plan', json={})
        self.assertEqual(response.status, 401)
        self.assertNotIn(CACHE_KEY, self.ctx.http_app)
        response = await self.client.get('/api/apps/personal-hub/maintenance_start', headers={'X-Test-User': 'alice'})
        self.assertEqual(response.status, 400)

    async def test_cleaning_normal_and_archived_library_views_restore_exact_originals(self):
        self.links()
        with self.store.db() as db:
            originals = {k: self.store._list(db, k) for k in ('source', 'subject', 'relation')}
        plan = (await self.post('maintenance_plan', {'mode': 'cleaning', 'subject_ids': [self.a['id'], self.b['id']]}))['plan']
        preview = await self.post('maintenance_cleanup', {'plan_id': plan['id']})
        candidate = preview['candidates'][0]
        await self.post('maintenance_archive', {'plan_id': plan['id'], 'ids': [candidate['id']]})
        normal = await self.post('library', {})
        self.assertEqual(len(normal['subjects'][0]['relations']), 1)
        self.assertEqual(len(normal['sources']), 1)
        archived = await self.post('library', {'include_archived': True})
        self.assertEqual(len(archived['subjects'][0]['relations']), 2)
        self.assertTrue(any(r['archived'] for r in archived['subjects'][0]['relations']))
        self.assertEqual(archived['archived_items'][0]['record']['id'], candidate['id'])
        await self.post('maintenance_restore', {'kind': 'relation', 'id': candidate['id']})
        restored = await self.post('library', {})
        self.assertEqual(len(restored['subjects'][0]['relations']), 2)
        self.assertEqual({h['action'] for h in restored['archive_history']}, {'archive', 'restore'})
        with self.store.db() as db:
            self.assertEqual({k: self.store._list(db, k) for k in originals}, originals)

    async def test_relation_accept_dismiss_later_history_and_current_citation_guard(self):
        relation, _ = self.links()
        before = self.store.state()['sources']
        for action, state in [('accept', 'accepted'), ('dismiss', 'dismissed'), ('later', 'proposed')]:
            result = await self.post('relation_review', {'id': relation['id'], 'action': action, 'rationale': 'Explicit test review'})
            self.assertEqual(result['relation']['state'], state)
            view = await self.post('library', {})
            edge = next(r for r in view['subjects'][0]['relations'] if r['id'] == relation['id'])
            self.assertEqual(edge['state'], state)
            self.assertEqual(edge['review_state'], state)
            self.assertEqual(edge['review_history'][-1]['action'], action)
        self.assertEqual(len(result['relation']['review_history']), 3)
        self.assertEqual(self.store.state()['sources'], before)
        self.store.capture({'key': self.source['key'], 'text': 'Changed evidence'})
        stale = await self.post('library', {})
        edge = next(r for r in stale['subjects'][0]['relations'] if r['id'] == relation['id'])
        self.assertEqual(edge['state'], 'needs_refresh')
        self.assertEqual(edge['review_state'], 'proposed')
        self.assertEqual(len(edge['review_history']), 3)
        await self.post('relation_review', {'id': relation['id'], 'action': 'accept'}, status=400)
        with self.store.db() as db:
            self.assertEqual(len(self.store._list(db, 'relation-review')), 3)

    async def test_accepted_relation_cannot_be_hidden_by_cleanup(self):
        relation, other = self.links()
        await self.post('relation_review', {'id': relation['id'], 'action': 'accept'})
        evidence = {'reason': 'duplicate_unreferenced', 'duplicate_id': other['id'], 'comparison': 'Exact duplicated fields'}
        with self.assertRaises(ValueError): Maintenance(self.store).archive('relation', relation['id'], evidence)

    async def test_async_start_stop_response_and_disable_cancel_owned_work(self):
        runner = get_runner(self.store, self.ctx)
        native = FakeNative(self.store); runner.transport = native
        plan = (await self.post('maintenance_plan', {'mode': 'dreaming', 'subject_ids': [self.a['id'], self.b['id']]}))['plan']
        start = await self.post('maintenance_start', {'plan_id': plan['id'], 'operation_id': 'click', 'seconds': 2})
        self.assertTrue(start['pending'])
        for _ in range(100):
            if native.launches: break
            await asyncio.sleep(.005)
        self.assertTrue(native.launches)
        stopped = await self.post('maintenance_stop', {'plan_id': plan['id']})
        self.assertIn(stopped['run']['status'], ('stopping', 'paused', 'stopped'))
        await runner.tasks[plan['id']]
        self.assertFalse(native.active)
        status = await self.post('maintenance_status', {'plan_id': plan['id']})
        self.assertFalse(status['budget']['active'])
        await self.post('maintenance_config', {'dreaming': {'enabled': False}})
        self.assertFalse((await self.post('maintenance_config', {}))['settings']['dreaming']['enabled'])

    async def test_legacy_draft_and_input_get_remain_available(self):
        for action in ('draft', 'library_input'):
            response = await self.client.get('/api/apps/personal-hub/' + action, headers={'X-Test-User': 'alice'})
            self.assertEqual(response.status, 200)


if __name__ == '__main__': unittest.main()
