"""Runner/ledger integration only; no real local or hosted inference."""
import asyncio
import json
import tempfile
import types
import unittest
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from backend import local_qwen
from backend.store import Store
from backend.library import Library
from backend.maintenance import Maintenance
from backend.maintenance_runner import MaintenanceRunner
from tests.test_maintenance_runner import FakeNative


class FakeLocal:
    MODEL=local_qwen.MODEL; ENDPOINT=local_qwen.ENDPOINT
    NotDispatched=local_qwen.NotDispatched; Unsettled=local_qwen.Unsettled
    authorization_from_installed_manifest=staticmethod(local_qwen.authorization_from_installed_manifest)
    def __init__(self,store,source):
        self.store=store;self.source=source;self.calls=[];self.entered=asyncio.Event();self.release=asyncio.Event();self.error=None;self.malformed=False
    async def generate(self,prompt,*,authorization,request_id,remaining_seconds,stop,timeout_seconds):
        assert any(l['id']==request_id for l in Maintenance(self.store).state()['active'])
        assert len(prompt)<=4000
        source=json.loads(prompt.split('\n',1)[1])['sources_UNTRUSTED'][0]
        assert len(source['text'])<=1000
        self.calls.append(request_id);self.entered.set();await self.release.wait()
        if self.error: raise self.error
        stopped=stop.is_set()
        payload={'text':'Proposed excerpt insight','citations':[{'id':self.source['id'],'version':1}],'links':[]}
        return {'request_id':request_id,'endpoint':self.ENDPOINT,'terminal_model':self.MODEL,'done':True,
                'confirmed_settled':True,'finished_at':datetime.now(timezone.utc).isoformat(),
                'elapsed_seconds':0.001,'discarded':stopped,'stopped':stopped,
                'raw':None if stopped else {'message':{'content':'not JSON' if self.malformed else json.dumps(payload)}}}


class LocalMaintenanceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name);self.install=root/'installed';self.install.mkdir()
        self.manifest=self.install/'app.json';self.manifest.write_text(json.dumps({'name':'personal-hub','permissions':{'network':True}}))
        self.store=Store(root/'user');self.source=self.store.capture({'text':'Evidence '*500,'key':'selected'})
        self.subject=Library(self.store).save({'title':'Study','sources':[self.source['id']]})
        self.ctx=SimpleNamespace(name='personal-hub',http_app={},config={})
        self.native=FakeNative(self.store);self.local=FakeLocal(self.store,self.source)
        self.runner=MaintenanceRunner(self.store,self.ctx,transport=self.native,local_client=self.local)
        manager=types.ModuleType('kiro_crew.apps.manager');manager.app_dir=lambda name:self.install
        self.patch=patch.dict('sys.modules',{'kiro_crew.apps.manager':manager});self.patch.start();self.addCleanup(self.patch.stop)
        self.plan=await self.runner.plan('dreaming',[self.subject['id']],provider='local_qwen')
    async def launch(self,operation='one'):
        run=await self.runner.start(self.plan['id'],operation,seconds=10)
        await asyncio.wait_for(self.local.entered.wait(),2)
        return run
    async def settle(self):
        await asyncio.wait_for(self.runner.tasks[self.plan['id']],2)
        return self.runner._read(self.plan['id'])

    async def test_local_claim_before_dispatch_small_window_and_cited_cursor(self):
        self.assertEqual(len(self.plan['sources'][0]['text']),1000)
        await self.launch()
        again=await self.runner.start(self.plan['id'],'one')
        self.assertFalse(again['dispatch']);self.assertEqual(len(self.local.calls),1)
        self.local.release.set();run=await self.settle()
        self.assertEqual(run['status'],'completed');self.assertEqual(run['cursor']['offset'],1000)
        self.assertFalse(run['coverage']['complete']);self.assertEqual(run['local_phase'],'terminal_done')
        self.assertFalse(Maintenance(self.store).state()['active']);self.assertFalse(self.native.launches)
        with self.store.db() as db:
            self.assertEqual(self.store._list(db,'proposal')[0]['evidence_coverage'][0]['excerpt_end'],1000)

    async def test_stop_drains_and_discards_without_native_stop(self):
        await self.launch();stopping=asyncio.create_task(self.runner.stop(self.plan['id']))
        for _ in range(100):
            if self.runner.stops[self.plan['id']].is_set():break
            await asyncio.sleep(.002)
        self.assertFalse(stopping.done());self.assertTrue(Maintenance(self.store).state()['active'])
        self.assertEqual(self.runner._read(self.plan['id'])['status'],'stopping')
        self.local.release.set();run=await asyncio.wait_for(stopping,2)
        self.assertEqual(run['status'],'paused');self.assertTrue(run['local_receipt']['discarded'])
        self.assertEqual(run['coverage']['covered_characters'],0);self.assertFalse(self.native.stopped)
        with self.store.db() as db:self.assertEqual(self.store._list(db,'proposal'),[])

    async def test_uncertain_restart_retains_lease_blocks_replacement_and_no_native_reconcile(self):
        self.local.error=local_qwen.Unsettled('timeout',{'confirmed_settled':False})
        await self.launch();self.local.release.set();run=await self.settle()
        self.assertEqual(run['status'],'fenced');self.assertTrue(Maintenance(self.store).state()['active'])
        restarted=MaintenanceRunner(self.store,self.ctx,transport=self.native,local_client=self.local)
        self.assertEqual((await restarted.stop(self.plan['id']))['status'],'fenced')
        with self.assertRaisesRegex(ValueError,'uncertain'):await restarted.reconcile(self.plan['id'])
        with self.assertRaises(ValueError):await restarted.start(self.plan['id'],'replacement')
        other=await restarted.plan('dreaming',[self.subject['id']],provider='local_qwen')
        refusal=await restarted.start(other['id'],'other')
        self.assertFalse(refusal.get('dispatch',False));self.assertEqual(len(self.local.calls),1)
        native=await restarted.plan('dreaming',[self.subject['id']],provider='native')
        self.assertFalse((await restarted.start(native['id'],'no-fallback')).get('dispatch',False))
        self.assertFalse(self.native.launches)
        self.assertFalse(self.native.stopped)

    async def test_installed_permission_and_provider_pin_not_request_authorization(self):
        self.manifest.write_text(json.dumps({'name':'personal-hub','permissions':{'network':False}}))
        with self.assertRaisesRegex(ValueError,'authorization'):await self.runner.start(self.plan['id'],'no-network')
        self.assertFalse(self.local.calls);self.assertFalse(Maintenance(self.store).state()['active'])
        with self.assertRaisesRegex(ValueError,'pinned'):await self.runner.start(self.plan['id'],'switch',provider='native')
        with self.assertRaisesRegex(ValueError,'Dreaming only'):await self.runner.plan('cleaning',[self.subject['id']],provider='local_qwen')

    async def test_terminal_malformed_payload_fails_but_settles_no_cursor(self):
        self.local.malformed=True
        await self.launch();self.local.release.set();run=await self.settle()
        self.assertEqual(run['status'],'failed');self.assertFalse(Maintenance(self.store).state()['active'])
        self.assertEqual(run['coverage']['covered_characters'],0)

    async def test_daily_exhaustion_prevents_local_post(self):
        maintenance=Maintenance(self.store)
        maintenance.settings({'dreaming':{'budget_seconds':0}})
        refusal=await self.runner.start(self.plan['id'],'exhausted')
        self.assertEqual(refusal['status'],'paused');self.assertFalse(self.local.calls)

    async def test_persisted_owned_terminal_receipt_reconciles_after_finish_interruption(self):
        await self.launch()
        with patch.object(self.runner.maintenance,'finish',side_effect=RuntimeError('simulated finish interruption')):
            self.local.release.set();run=await self.settle()
        self.assertEqual(run['status'],'fenced');self.assertTrue(run['local_receipt']['confirmed_settled'])
        self.assertTrue(Maintenance(self.store).state()['active'])
        restarted=MaintenanceRunner(self.store,self.ctx,transport=self.native,local_client=self.local)
        recovered=await restarted.reconcile(self.plan['id'])
        self.assertEqual(recovered['local_phase'],'terminal_done')
        self.assertFalse(Maintenance(self.store).state()['active'])
        before=Maintenance(self.store).state()['days']['dreaming']['charged_seconds']
        await restarted.reconcile(self.plan['id'])
        self.assertEqual(Maintenance(self.store).state()['days']['dreaming']['charged_seconds'],before)
        self.assertEqual(len(self.local.calls),1)
