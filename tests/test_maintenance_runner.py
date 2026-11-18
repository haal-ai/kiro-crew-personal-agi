import asyncio
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from backend.store import Store
from backend.library import Library
from backend.maintenance_runner import MaintenanceRunner, NativeSlotTransport


class FakeNative:
    """Independent native turn lifetime; canceling result wait does NOT stop it."""
    def __init__(self, store):
        self.store = store; self.launches = []; self.stopped = []; self.released = []
        self.active = set(); self.event = asyncio.Event(); self.payload = None
        self.confirm = True; self.error = None

    async def open(self, key): return key

    async def launch(self, key, prompt):
        with self.store.db() as db:
            leases = self.store._list(db, 'maintenance-lease')
        assert any(l['slot'] == key and l['state'] == 'active' for l in leases), 'dispatch preceded reservation'
        self.launches.append((key, prompt)); self.active.add(key)
        return key

    async def result(self, handle):
        await self.event.wait()
        if self.error: raise self.error
        self.active.discard(handle)
        return self.payload

    async def cancel(self, key):
        self.stopped.append(key)
        if self.confirm:
            self.active.discard(key)
            return True
        return False

    async def release(self, key): self.released.append(key)


class FakeCron:
    def __init__(self): self.jobs = []; self.updated = []; self.enabled = []
    def list_jobs(self): return self.jobs[:]
    async def add_job_if_absent_async(self, name, **kwargs):
        if any(j.name == name for j in self.jobs): return None
        job = SimpleNamespace(id=str(len(self.jobs) + 1), name=name, **kwargs)
        self.jobs.append(job)
        return job
    async def update_job_async(self, id, **kwargs): self.updated.append((id, kwargs))
    async def set_enabled_async(self, id, enabled): self.enabled.append((id, enabled))


class RunnerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name)
        self.ctx = SimpleNamespace(name='personal-hub', config={}, cron=FakeCron(), data_dir=Path(self.tmp.name) / 'data')
        self.native = FakeNative(self.store)
        self.runner = MaintenanceRunner(self.store, self.ctx, transport=self.native)
        self.source = self.store.capture({'text': 'A common requirement connects the two topics.'})
        lib = Library(self.store)
        self.a = lib.save({'title': 'A', 'sources': [self.source['id']]})
        self.b = lib.save({'title': 'B', 'sources': [self.source['id']]})
        self.plan = await self.runner.plan('dreaming', [self.a['id'], self.b['id']])
        ref = {'id': self.source['id'], 'version': 1}
        self.native.payload = {'text': 'Proposed shared requirement', 'citations': [ref],
                               'links': [{'from': self.a['id'], 'to': self.b['id'], 'reason': 'Shared requirement', 'citations': [ref]}]}

    async def settle(self):
        task = self.runner.tasks[self.plan['id']]
        await asyncio.wait_for(asyncio.shield(task), timeout=4)
        return (await self.runner.status(self.plan['id']))['runs'][0]

    async def launched(self):
        for _ in range(100):
            if self.native.launches: return
            await asyncio.sleep(.005)
        self.fail('Native dispatch did not occur')

    async def test_01_fake_native_claim_before_dispatch_and_cited_persistence(self):
        await self.runner.start(self.plan['id'], 'click-1', seconds=2)
        await self.launched(); self.native.event.set()
        run = await self.settle()
        self.assertEqual(run['status'], 'completed')
        self.assertFalse(self.native.active)
        with self.store.db() as db:
            relation = self.store._get(db, 'relation', run['results'][0]['relation_ids'][0])
            proposal = self.store._get(db, 'proposal', run['results'][0]['proposal_id'])
        self.assertEqual(relation['state'], 'proposed')
        self.assertEqual(proposal['state'], 'proposed')
        self.assertEqual(relation['citations'], [{'id': self.source['id'], 'version': 1}])
        retry = await self.runner.start(self.plan['id'], 'click-1', seconds=2)
        self.assertFalse(retry['dispatch'])
        self.assertEqual(len(self.native.launches), 1)

    async def test_timeout_cancels_native_and_exhaustion_prevents_new_launch(self):
        self.runner.maintenance.settings({'dreaming': {'budget_seconds': 1}})
        await self.runner.start(self.plan['id'], 'timeout', seconds=1)
        run = await self.settle()
        self.assertEqual(run['status'], 'stopped')
        self.assertEqual(run['error'], 'deadline reached')
        self.assertTrue(self.native.stopped)
        self.assertFalse(self.native.active)
        retry = await self.runner.start(self.plan['id'], 'after-cap', seconds=1)
        self.assertEqual(retry['refusal']['reason'], 'exhausted')
        self.assertEqual(len(self.native.launches), 1)

    async def test_stop_and_restart_keep_budget_then_resume_new_step(self):
        self.runner.maintenance.settings({'dreaming': {'budget_seconds': 5}})
        await self.runner.start(self.plan['id'], 'first', seconds=2)
        await self.launched()
        await self.runner.stop(self.plan['id'])
        state = self.runner.maintenance.state()
        charged = state['days']['dreaming']['charged_seconds']
        self.assertGreaterEqual(charged, 1)
        restarted = MaintenanceRunner(Store(self.tmp.name), self.ctx, transport=self.native)
        self.assertEqual(restarted.maintenance.state()['days']['dreaming']['charged_seconds'], charged)
        resumed = await restarted.start(self.plan['id'], 'resume', seconds=2)
        self.assertTrue(resumed['dispatch'])
        self.native.event.set()
        await asyncio.wait_for(restarted.tasks[self.plan['id']], 3)
        self.assertEqual(len(self.native.launches), 2)

    async def test_unconfirmed_native_stop_fences_restart_and_retains_lease(self):
        self.native.confirm = False
        await self.runner.start(self.plan['id'], 'uncertain', seconds=2)
        await self.launched()
        run = await self.runner.stop(self.plan['id'])
        self.assertEqual(run['status'], 'fenced')
        self.assertTrue(self.runner.maintenance.state()['active'])
        self.assertEqual(self.native.released, [])
        restarted = MaintenanceRunner(self.store, self.ctx, transport=self.native)
        run = await restarted.stop(self.plan['id'])
        self.assertEqual(run['status'], 'fenced')
        with self.assertRaises(ValueError): await restarted.start(self.plan['id'], 'new')
        self.native.confirm = True
        self.assertEqual((await restarted.stop(self.plan['id']))['status'], 'stopped')
        self.assertFalse(restarted.maintenance.state()['active'])

    async def test_changed_or_invented_evidence_never_persists(self):
        self.store.capture({'key': self.source['key'], 'text': 'Changed source revision'})
        with self.assertRaisesRegex(ValueError,'Pinned evidence changed'):
            await self.runner.start(self.plan['id'], 'stale', seconds=2)
        self.assertEqual(self.native.launches,[])
        with self.store.db() as db:
            self.assertEqual(self.store._list(db, 'relation'), [])
            self.assertEqual(self.store._list(db, 'proposal'), [])

    async def test_invalid_second_link_rolls_back_all_results(self):
        self.native.payload['links'].append({'from': self.a['id'], 'to': 'not-selected', 'reason': 'Bad', 'citations': self.native.payload['citations']})
        await self.runner.start(self.plan['id'], 'bad-link', seconds=2)
        await self.launched(); self.native.event.set()
        self.assertEqual((await self.settle())['status'], 'failed')
        with self.store.db() as db: self.assertEqual(self.store._list(db, 'relation'), [])

    async def test_concurrent_start_and_duplicate_are_single_launch(self):
        results = await asyncio.gather(self.runner.start(self.plan['id'], 'same', seconds=2),
                                       self.runner.start(self.plan['id'], 'same', seconds=2))
        await self.launched()
        self.assertEqual(sum(bool(r.get('dispatch')) for r in results), 1)
        self.native.event.set(); await self.settle()
        self.assertEqual(len(self.native.launches), 1)

    async def test_cleaning_preview_archive_restore_without_native_or_original_mutation(self):
        lib = Library(self.store)
        link = {'from': self.a['id'], 'to': self.b['id'], 'reason': 'Duplicate', 'citations': [{'id': self.source['id'], 'version': 1}]}
        lib.relate(link); lib.relate(link)
        with self.store.db() as db:
            originals = {k: self.store._list(db, k) for k in ('source', 'subject', 'relation')}
        plan = await self.runner.plan('cleaning', [self.a['id'], self.b['id']])
        preview = await self.runner.start(plan['id'], 'preview')
        self.assertEqual(preview['status'], 'preview_ready')
        self.assertEqual(self.native.launches, [])
        candidate = preview['candidates'][0]
        await self.runner.archive_selected(plan['id'], [candidate['id']])
        self.assertTrue(any(r['archived'] for r in self.runner.maintenance.discovery()['items']))
        await self.runner.restore('relation', candidate['id'])
        with self.store.db() as db:
            self.assertEqual({k: self.store._list(db, k) for k in originals}, originals)
        self.assertEqual(self.runner.maintenance.state()['days']['dreaming']['charged_seconds'], 0)

    async def test_optional_web_refuses_instead_of_new_network_stack(self):
        with self.assertRaisesRegex(ValueError, 'native read-only connector'):
            await self.runner.plan('dreaming', [self.a['id']], web=True)

    async def test_native_adapter_never_stops_foreign_or_replacement_task(self):
        called = []
        module = types.ModuleType('kiro_crew.dashboard.chat_handlers')
        async def native_stop(*args, **kwargs): called.append(kwargs)
        module.stop_slot_turn = native_stop
        module._cancel_target = lambda slot: slot.key
        task = asyncio.create_task(asyncio.sleep(60))
        old = asyncio.create_task(asyncio.sleep(60))
        try:
            slot = SimpleNamespace(_app='another-app', running=True, queue_depth=0, task=task)
            state = SimpleNamespace(get_slot=lambda key: slot)
            ctx = SimpleNamespace(http_app={'state': state}, name='personal-hub')
            adapter = NativeSlotTransport(self.store, ctx)
            with patch.dict(sys.modules, {'kiro_crew.dashboard.chat_handlers': module}):
                self.assertFalse(await adapter.cancel('personal-hub-test'))
                slot._app = 'personal-hub'
                adapter.turns['personal-hub-test'] = old
                self.assertFalse(await adapter.cancel('personal-hub-test'))
                adapter.turns.clear()  # restart cannot prove current task identity
                self.assertFalse(await adapter.cancel('personal-hub-test'))
            self.assertEqual(called, [])
            self.assertFalse(task.done())
        finally:
            task.cancel(); old.cancel()
            await asyncio.gather(task, old, return_exceptions=True)

    async def test_observed_native_stop_receipt_reconciles_fence_without_downtime_charge(self):
        # Mirrors the installed receipt: 19s completed, then 10s reservation,
        # native soft stop at 0.210770s, idle/empty queue/one original turn.
        m = self.runner.maintenance
        instant = datetime(2026, 10, 28, 16, 8, tzinfo=timezone.utc)
        m.clock = lambda: instant
        m.claim('dreaming', 'previous', 'personal-hub-previous', seconds=60)
        instant += timedelta(seconds=19)
        m.finish('previous', confirmed_stopped=True, outcome='completed')
        prepared, _ = self.runner._prepare(self.plan['id'], 'observed-stop')
        instant = datetime.fromisoformat('2026-10-28T16:09:10.120225+00:00')
        lease = m.claim('dreaming', prepared['request_id'], prepared['slot'], seconds=10)
        self.runner._update(self.plan['id'], status='fenced', claim=lease, stop_requested=True)
        with self.store.db() as db:
            proposal = {'id': 'preserved-proposal', 'text': 'Earlier useful proposed insight', 'state': 'proposed', 'citations': []}
            self.store._put(db, 'proposal', proposal)
        settled = asyncio.get_running_loop().create_future(); settled.set_result(None)
        slot = SimpleNamespace(_app='personal-hub', running=False, queue_depth=0,
            _turn_generation=1, task=settled, messages=[
                {'role': 'user', 'content': self.runner._prompt(prepared), 'ts': '2026-10-28T16:09:10.140895+00:00'},
                {'role': 'system', 'meta': {'mid':'actual-row-id'}, 'cls':json.dumps({'kind': 'stop_event', 'id': 'observed-stop-card', 'state': 'stopped',
                    'outcome': 'soft', 'ts_start': '2026-10-28T16:09:10.330423+00:00', 'ts_end': '2026-10-28T16:09:10.330995+00:00'})},
                {'role':'done','ts':'2026-10-28T16:09:20.412318+00:00','cls':'done'}])
        native_ctx = SimpleNamespace(name='personal-hub', http_app={'state': SimpleNamespace(get_slot=lambda key: slot)})
        self.runner.transport = NativeSlotTransport(self.store, native_ctx)
        instant += timedelta(seconds=1195)
        m.finish(prepared['request_id'],confirmed_stopped=True,outcome='stopped')
        self.assertEqual(m.state()['days']['dreaming']['charged_seconds'],1214)
        instant += timedelta(hours=1)  # reconciliation delay must not become model work
        result = await self.runner.reconcile(self.plan['id'])
        self.assertEqual(result['status'], 'stopped')
        self.assertEqual(result['stop_receipt']['event_id'], 'observed-stop-card')
        self.assertEqual(m.state()['days']['dreaming']['charged_seconds'], 30)
        self.assertEqual(m.state()['days']['dreaming']['remaining_seconds'], 1770)
        self.assertEqual(result['stop_receipt']['settlement_source'],'native_done')
        await self.runner.reconcile(self.plan['id'])
        self.assertEqual(m.state()['days']['dreaming']['charged_seconds'],30)
        with self.store.db() as db:
            self.assertEqual(len(self.store._list(db,'maintenance-reconciliation')),1)
        self.assertFalse(m.state()['active'])
        self.assertEqual(m.state()['days']['cleaning']['charged_seconds'], 0)
        with self.store.db() as db: self.assertEqual(self.store._get(db, 'proposal', proposal['id']), proposal)

    async def test_native_receipt_refuses_new_turn_wrong_prompt_queue_and_forged_content(self):
        started = datetime.now(timezone.utc) - timedelta(seconds=2)
        ended = started + timedelta(seconds=1)
        event = {'kind': 'stop_event', 'id': 'native-card', 'state': 'stopped', 'outcome': 'soft',
                 'ts_start': ended.isoformat(), 'ts_end': ended.isoformat()}
        slot = SimpleNamespace(_app='personal-hub', running=False, queue_depth=0, _turn_generation=1, task=None,
                               messages=[{'role': 'user', 'content': 'exact prompt', 'ts': started.isoformat()},
                                         {'role': 'system', 'meta': event},
                                         {'role':'done','ts':ended.isoformat(),'cls':'done'}])
        ctx = SimpleNamespace(name='personal-hub', http_app={'state': SimpleNamespace(get_slot=lambda key: slot)})
        adapter = NativeSlotTransport(self.store, ctx)
        self.assertIsNotNone(await adapter.reconcile('key', 'exact prompt', started.isoformat()))
        # Actual native live window: append(system, card, card), no meta.
        # HTTP derives meta, which the old fixture incorrectly assumed present.
        slot.messages[1] = {'role': 'system', 'content': json.dumps(event), 'cls': json.dumps(event)}
        self.assertIsNotNone(await adapter.reconcile('key', 'exact prompt', started.isoformat()))
        for field, bad, good in [('_app','other-app','personal-hub'),('running',True,False),('queue_depth',1,0),('_turn_generation',2,1)]:
            setattr(slot, field, bad)
            self.assertIsNone(await adapter.reconcile('key', 'exact prompt', started.isoformat()))
            setattr(slot, field, good)
        self.assertIsNone(await adapter.reconcile('key', 'different prompt', started.isoformat()))
        slot.messages[1] = {'role': 'assistant', 'content': json.dumps(event)}
        self.assertIsNone(await adapter.reconcile('key', 'exact prompt', started.isoformat()))
        slot.messages[1] = {'role': 'assistant', 'cls': json.dumps(event), 'content': json.dumps(event)}
        self.assertIsNone(await adapter.reconcile('key', 'exact prompt', started.isoformat()))
        slot.messages[1] = {'role': 'system', 'cls': '{malformed'}
        self.assertIsNone(await adapter.reconcile('key', 'exact prompt', started.isoformat()))
        slot.messages[1]={'role':'system','meta':event,'cls':json.dumps({**event,'id':'different-card'})}
        self.assertIsNone(await adapter.reconcile('key','exact prompt',started.isoformat()))

    async def test_stop_during_native_acquire_prevents_late_dispatch(self):
        entered = asyncio.Event(); allow = asyncio.Event()
        async def delayed_open(key):
            entered.set()
            await allow.wait()
            return key
        self.native.open = delayed_open
        starting = asyncio.create_task(self.runner.start(self.plan['id'], 'slow-acquire', seconds=2))
        await entered.wait()
        await self.runner.stop(self.plan['id'])
        allow.set(); await starting
        await self.settle()
        self.assertEqual(self.native.launches, [])
        self.assertFalse(self.runner.maintenance.state()['active'])

    async def test_readonly_diagnostic_exposes_carrier_precedence_without_reconciling(self):
        started=datetime.now(timezone.utc)-timedelta(seconds=2)
        ended=started+timedelta(seconds=1)
        event={'kind':'stop_event','id':'host-card','state':'stopped','outcome':'soft',
               'ts_start':ended.isoformat(),'ts_end':ended.isoformat()}
        slot=SimpleNamespace(_app='personal-hub',running=False,queue_depth=0,_turn_generation=1,task=None,
            messages=[{'role':'user','content':'exact','ts':started.isoformat()},
                      {'role':'system','meta':{'mid':'row-id'},'cls':json.dumps(event)}])
        ctx=SimpleNamespace(name='personal-hub',http_app={'state':SimpleNamespace(get_slot=lambda key:slot)})
        transport=NativeSlotTransport(self.store,ctx)
        before=json.dumps(slot.messages,sort_keys=True)
        detail=await transport.diagnose_reconciliation('owned','exact',started.isoformat())
        self.assertEqual(detail['failed_predicate'],'one_native_done')
        self.assertEqual(detail['row_shapes'][1]['cls_stop']['id'],'host-card')
        self.assertEqual(detail['row_shapes'][1]['meta_keys'],['mid'])
        self.assertIsNone(await transport.reconcile('owned','exact',started.isoformat()))
        self.assertEqual(json.dumps(slot.messages,sort_keys=True),before)
        self.assertNotIn('content',detail['row_shapes'][0])

    async def test_native_wake_daily_idempotence_uses_configured_scope(self):
        self.runner.maintenance.settings({'dreaming': {'start': '00:00'}})
        await self.runner.configure_schedule('dreaming', self.plan['id'])
        first = await self.runner.wake('dreaming')
        again = await self.runner.wake('dreaming')
        self.assertEqual(first['id'], again['id'])
        self.assertFalse(again['dispatch'])
        self.native.event.set()
        await asyncio.wait_for(self.runner.tasks[first['id']], 3)
        self.assertEqual(len(self.native.launches), 1)

    async def test_large_source_stop_restart_cursor_and_immutable_snapshots(self):
        source=self.store.capture({'key':'large','text':'A'*43609})
        subject=Library(self.store).save({'title':'Large selected study','sources':[source['id']]})
        self.plan=await self.runner.plan('dreaming',[subject['id']])
        self.assertEqual(len(self.plan['sources'][0]['text']),32000)
        self.assertEqual(self.plan['sources'][0]['hash'],source['versions'][0]['hash'])
        self.native.payload={'text':'Excerpt-only hypothesis','citations':[{'id':source['id'],'version':1}],'links':[]}
        first=await self.runner.start(self.plan['id'],'pause-first',seconds=2)
        await self.launched(); await self.runner.stop(self.plan['id'])
        paused=self.runner._read(self.plan['id'])
        self.assertEqual(paused['cursor'],{'source_index':0,'offset':0})
        immutable=paused['step_snapshots'][first['request_id']]
        self.runner=MaintenanceRunner(self.store,self.ctx,transport=self.native)
        again=await self.runner.start(self.plan['id'],'pause-first',seconds=2)
        self.assertFalse(again['dispatch'])
        await self.runner.start(self.plan['id'],'resume-first',seconds=2)
        self.native.event.set(); run=await self.settle()
        self.assertEqual(run['cursor'],{'source_index':0,'offset':32000})
        self.assertEqual(run['step_snapshots'][first['request_id']],immutable)
        prompt_after=self.runner._prompt(run)
        result=self.runner._persist_result(self.plan['id'],self.native.payload)
        self.assertEqual(result['request_id'],run['request_id'])
        self.assertEqual(self.runner._read(self.plan['id'])['coverage']['covered_characters'],32000)
        self.assertEqual(self.runner._prompt(self.runner._read(self.plan['id'])),prompt_after)
        await self.runner.start(self.plan['id'],'remaining-excerpt',seconds=2)
        complete=await self.settle()
        self.assertEqual(complete['sources'][0]['excerpt_start'],32000)
        self.assertEqual(complete['sources'][0]['excerpt_end'],43609)
        self.assertTrue(complete['coverage']['complete'])
        self.assertEqual(complete['coverage']['covered_characters'],43609)
        with self.store.db() as db:
            proposals=self.store._list(db,'proposal')
            self.assertEqual(len(proposals),2)
            self.assertTrue(all(p['analysis_scope']=='selected_excerpts_only' for p in proposals))
            self.assertEqual(self.store._get(db,'source',source['id']),source)
        with self.assertRaisesRegex(ValueError,'coverage complete'):
            await self.runner.start(self.plan['id'],'no-more',seconds=2)

    async def test_excerpt_step_cap_and_midflight_changed_evidence_do_not_advance(self):
        source=self.store.capture({'key':'large','text':'B'*43609})
        subject=Library(self.store).save({'title':'Selected','sources':[source['id']]})
        self.plan=await self.runner.plan('dreaming',[subject['id']])
        self.native.payload={'text':'Bounded','citations':[{'id':source['id'],'version':1}],'links':[]}
        self.runner._update(self.plan['id'],max_steps=1)
        await self.runner.start(self.plan['id'],'one',seconds=2)
        await self.launched(); self.native.event.set(); run=await self.settle()
        self.assertFalse(run['coverage']['complete'])
        with self.assertRaisesRegex(ValueError,'step cap'):
            await self.runner.start(self.plan['id'],'two',seconds=2)
        self.plan=await self.runner.plan('dreaming',[subject['id']])
        self.native.event.clear()
        await self.runner.start(self.plan['id'],'changed-midflight',seconds=2)
        self.store.capture({'key':'large','text':'Changed original'})
        self.native.event.set(); failed=await self.settle()
        self.assertEqual(failed['status'],'failed')
        self.assertEqual(failed['coverage']['covered_characters'],0)
        self.assertEqual(failed['cursor'],{'source_index':0,'offset':0})

    async def test_excerpt_tampering_and_unsettled_legacy_work_refused(self):
        prepared,_=self.runner._prepare(self.plan['id'],'tampered')
        bad=[{**s,'excerpt_end':s['excerpt_end']+1} for s in prepared['sources']]
        self.runner._update(self.plan['id'],sources=bad)
        # This small source's extra boundary would slice to the same end; a
        # changed digest is also forbidden, even with correct full-source hash.
        bad[0]['excerpt_hash']='incorrect'
        self.runner._update(self.plan['id'],sources=bad)
        with self.assertRaisesRegex(ValueError,'Immutable request snapshot'):
            self.runner._persist_result(self.plan['id'],self.native.payload)
        self.assertEqual(self.runner._read(self.plan['id'])['coverage']['covered_characters'],0)
        fresh=await self.runner.plan('dreaming',[self.a['id']])
        with self.store.db() as db:
            self.store._put(db,'exploration-run',{'id':'legacy-pending','pending_slot':'personal-hub-explore-existing'})
        with self.assertRaisesRegex(ValueError,'legacy native work'):
            await self.runner.start(fresh['id'],'must-not-dispatch')
        self.assertFalse(self.native.launches)
        self.assertFalse(self.runner.maintenance.state()['active'])

    async def test_schedule_activation_requires_proven_entries_then_two_owned_jobs_and_updates(self):
        module = types.ModuleType('kiro_crew.cron_script')
        module.resolve_script_path = lambda spec, **kwargs: ('/installed/runner.py', 'run')
        manager = types.ModuleType('kiro_crew.apps.manager')
        manager.app_dir = lambda name: Path('/installed') / name
        async def no(mode, spec): return False
        async def yes(mode, spec): return True
        entries = {'dreaming': 'dream.py:run', 'cleaning': 'clean.py:run'}
        with patch.dict(sys.modules, {'kiro_crew.cron_script': module, 'kiro_crew.apps.manager': manager}):
            with self.assertRaisesRegex(ValueError, 'not proven runnable'):
                await self.runner.activate_schedules(entries, entry_probe=no)
            self.assertEqual(self.ctx.cron.jobs, [])
            await self.runner.configure_schedule('dreaming', self.plan['id'])
            cleaning = await self.runner.plan('cleaning', [self.a['id'], self.b['id']])
            await self.runner.configure_schedule('cleaning', cleaning['id'])
            jobs = await self.runner.activate_schedules(entries, entry_probe=yes)
            self.assertEqual(len(jobs), 2)
            self.assertEqual([j.cron_expr for j in self.ctx.cron.jobs], ['0 2 * * *', '30 2 * * *'])
            self.assertTrue(all(j.timezone == 'Europe/Paris' and j.strict_schedule for j in self.ctx.cron.jobs))
            await self.runner.activate_schedules(entries, entry_probe=yes)
            self.assertEqual(len(self.ctx.cron.jobs), 2)
            self.assertEqual(len(self.ctx.cron.updated), 2)


if __name__ == '__main__': unittest.main()
