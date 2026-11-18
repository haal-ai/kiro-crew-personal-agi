import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from backend.brain import Brain
from backend.brain_runtime import BrainRunner
from backend.initialization_runner import capture_lease,validate_progress,knowledge_stats
from backend.maintenance import Maintenance
from tests.test_brain_runtime import Transport

class InitializationRunnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from backend.store import Store
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(Path(self.tmp.name));self.brain=Brain(self.store);self.brain.configure({})
        self.brain.capture({'items':[{'key':'note:'+str(i),'title':'Topic '+str(i),'text':'Knowledge '+str(i)} for i in range(25)]})
    def runner(self):
        def payload(prompt):
            rows=json.loads(prompt.split('\nEvidence excerpts: ')[1]);return {'clusters':[{'key':'topics','title':'Topics','summary':'Saved context','parent_key':None,'item_ids':[r['id'] for r in rows]}],'links':[],'summary':'Organized saved evidence.','gaps':[]}
        return BrainRunner(self.store,SimpleNamespace(),Transport(payload))
    async def test_four_hour_initial_run_completes_without_changing_used_daily_allowance(self):
        with self.store.db() as db:self.store._put(db,'maintenance-day',{'id':'dreaming:'+Maintenance(self.store)._now().astimezone(__import__('zoneinfo').ZoneInfo('Europe/Paris')).date().isoformat(),'mode':'dreaming','charged_seconds':1800,'steps':36,'scheduled_run':None})
        runner=self.runner();reply=await runner.initialization.action({'action':'start','operation_id':'four-hour','budget_seconds':14400});ident=reply['initialization']['id']
        await runner.io(runner.initialization.bank.update,ident,capture_complete=True,cursor={'phase':'done','checkpoint':1})
        await asyncio.wait_for(runner.task,10)
        result=runner.initialization.bank.get(ident)
        self.assertEqual(result['status'],'completed');self.assertEqual(result['remaining_seconds'],14400-result['charged_seconds']);self.assertGreater(result['charged_seconds'],0)
        self.assertEqual(Maintenance(self.store).state()['days']['dreaming']['charged_seconds'],1800)
        self.assertEqual(knowledge_stats(self.store)['pending'],0);self.assertEqual(runner.transport.launches,2)
    async def test_stop_preserves_capture_cursor_and_can_resume_the_same_bank(self):
        runner=self.runner();run=runner.initialization.bank.start('saved',14400)
        runner.initialization.bank.update(run['id'],cursor={'phase':'memories','checkpoint':7},capture_scope={'artifacts':True,'sessions':True,'memories':True,'folders':[]})
        runner.initialization.bank.pause(run['id'],'Paused by user')
        reply=await runner.initialization.action({'action':'resume','id':run['id']})
        self.assertEqual(reply['initialization']['cursor']['checkpoint'],7)
        await runner.initialization.action({'action':'stop','id':run['id']});await asyncio.wait_for(runner.task,10)
        saved=runner.initialization.bank.get(run['id']);self.assertEqual(saved['status'],'paused');self.assertEqual(saved['budget_seconds'],14400)
    async def test_daily_budget_pause_never_opens_a_native_slot_or_creates_failed_run(self):
        runner=self.runner();Maintenance(self.store).settings({'dreaming':{'budget_seconds':0}})
        reply=await runner.start();self.assertTrue(reply['paused']);self.assertEqual(runner.transport.launches,0)
        self.assertEqual(self.brain.state()['reports'],[])
        brief=await runner.brief_status();self.assertEqual(brief['runtime']['status'],'paused_budget');self.assertIsNone(brief['runtime']['error']);self.assertTrue(brief['runtime']['next_run'])
    async def test_source_window_lease_and_checkpoint_prevent_duplicate_collectors(self):
        runner=self.runner();run=runner.initialization.bank.start('lease',14400);ident=run['id']
        self.assertTrue(capture_lease(self.store,ident,'one',claim=True)['acquired'])
        self.assertFalse(capture_lease(self.store,ident,'two',claim=True)['acquired'])
        with self.assertRaises(ValueError):capture_lease(self.store,ident,'two')
        cursor,progress,coverage=validate_progress({'cursor':{'phase':'memories','checkpoint':3},'source_progress':{'stage':'Collecting saved memories','read':24}},run)
        runner.initialization.bank.update(ident,cursor=cursor)
        with self.assertRaises(ValueError):validate_progress({'cursor':{'checkpoint':2}},runner.initialization.bank.get(ident))
    async def test_completion_requires_source_sweep_and_does_not_accept_early_done(self):
        runner=self.runner();run=runner.initialization.bank.start('source',14400);ident=run['id']
        capture_lease(self.store,ident,'one',claim=True)
        with self.assertRaises(ValueError):await runner.initialization.action({'action':'capture_complete','id':ident,'capture_owner':'one','cursor':{'phase':'memories','checkpoint':1},'source_progress':{'read':2}})
        self.assertFalse(runner.initialization.bank.get(ident)['capture_complete'])
        with self.assertRaises(ValueError):runner.initialization.bank.complete(ident)

    def analyze_saved_items(self):
        items=self.brain.state()['items']
        self.brain.apply_analysis({'clusters':[{'key':'topics','title':'Topics','summary':'Saved context',
            'parent_key':None,'item_ids':[item['id'] for item in items]}],
            'links':[],'summary':'Organized existing evidence','gaps':[]},items)

    async def test_exhaustion_after_a_failed_pass_is_budget_paused_and_preserves_bank(self):
        runner=self.runner();bank=runner.initialization.bank
        run=bank.start('exhaustion-after-failure',14400);ident=run['id']
        bank.update(ident,capture_complete=True,local_sources={'done':True})
        async def fail(*args,**kwargs):
            with self.store.db() as db:
                day=self.store._get(db,'maintenance-day',run['ledger_id'])
                day['charged_seconds']=14400;self.store._put(db,'maintenance-day',day)
            return {'status':'failed','summary':'AI reached the bounded time allowance','covered_items':0}
        with patch.object(runner,'execute',side_effect=fail):await runner.initialization.run(ident)
        saved=bank.get(ident)
        self.assertEqual(saved['status'],'budget_paused');self.assertEqual(saved['id'],ident)
        self.assertEqual(saved['budget_seconds'],14400);self.assertEqual(saved['remaining_seconds'],0)

    async def test_computer_sleep_pauses_without_retry_or_false_failure(self):
        runner=self.runner();bank=runner.initialization.bank
        run=bank.start('suspended',14400);ident=run['id']
        bank.update(ident,capture_complete=True,local_sources={'done':True})
        with patch.object(runner,'execute',return_value={'status':'paused','summary':'The computer slept; resume saved progress'}) as execute:
            await runner.initialization.run(ident)
            self.assertEqual(execute.call_count,1)
        saved=bank.get(ident)
        self.assertEqual(saved['status'],'paused');self.assertEqual(saved['remaining_seconds'],14400)

    async def test_settled_timeouts_shrink_subject_batch_and_resume_keeps_size_and_queue(self):
        self.analyze_saved_items();self.brain.configure({'economical':True})
        runner=self.runner();bank=runner.initialization.bank;run=bank.start('shrink-subject',14400);ident=run['id']
        snapshot=self.brain.state();members=[i['id'] for i in snapshot['items']]
        bank.update(ident,capture_complete=True,local_sources={'done':True},progress={
            'catalogue_ready':True,'clusters_reviewed':0,
            'cluster_queue':[{'id':snapshot['clusters'][0]['id'],'title':'Topics','remaining':members}]})
        calls=[];covered=[]
        async def execute(*args,**kwargs):
            calls.append((kwargs['batch_limit'],kwargs['semantic_characters']))
            if len(calls)<=2:return {'status':'failed','summary':'AI reached the bounded time allowance'}
            batch=self.brain.model_input(kwargs['batch_limit'],include_current=True,
                max_characters=kwargs['semantic_characters'],item_ids=kwargs['focus_ids'])
            applied=self.brain.apply_analysis({'clusters':[{'key':'topics','title':'Topics','summary':'Reviewed knowledge',
                'parent_key':None,'item_ids':[i['id'] for i in batch]}],'links':[],
                'summary':'Reviewed supplied evidence','gaps':[]},batch)
            covered.extend(applied['covered_ids'])
            if len(calls)==3:runner.stop_event.set()
            return {'status':'partial','covered_ids':applied['covered_ids'],'covered_items':len(applied['covered_ids'])}
        with patch.object(runner,'execute',side_effect=execute),patch('backend.knowledge_domains.organize_domains',return_value=0):
            await runner.initialization.run(ident)
            saved=bank.get(ident)
            self.assertEqual(calls,[(40,40000),(8,12000),(2,4000)])
            self.assertEqual(saved['status'],'paused');self.assertEqual(saved['progress']['batch_retry']['level'],2)
            self.assertEqual(len(saved['progress']['cluster_queue'][0]['remaining']),len(members)-2)
            self.assertEqual(saved['charged_seconds'],0);self.assertEqual(saved['budget_seconds'],14400)
            runner.stop_event.clear();bank.resume(ident)
            await runner.initialization.run(ident)
        saved=bank.get(ident)
        self.assertEqual(saved['status'],'completed');self.assertEqual(saved['progress']['cluster_queue'],[])
        self.assertEqual(saved['progress']['clusters_reviewed'],1)
        self.assertTrue(all(size==(2,4000) for size in calls[2:5]),'the small size holds for three successes')
        self.assertTrue(all(size in ((2,4000),(8,12000),(40,40000)) for size in calls),'sizes only step between the defined levels')
        self.assertCountEqual(covered,members);self.assertEqual(len(covered),len(set(covered)))

    async def test_smallest_batch_failure_and_unconfirmed_stop_never_retry_forever(self):
        for fenced in (False,True):
            with self.subTest(fenced=fenced):
                runner=self.runner();bank=runner.initialization.bank
                run=bank.start('bounded-failure-'+str(fenced),14400);ident=run['id']
                bank.update(ident,capture_complete=True,local_sources={'done':True})
                async def fail(*args,**kwargs):
                    runner.fenced=fenced
                    return {'status':'failed','summary':'AI reached the bounded time allowance'}
                with patch.object(runner,'execute',side_effect=fail) as execute:
                    await runner.initialization.run(ident)
                self.assertEqual(execute.call_count,1 if fenced else 3)
                self.assertEqual(bank.get(ident)['status'],'interrupted' if fenced else 'failed')
                if not fenced:
                    # Retire only this isolated test fixture so a second test
                    # bank can be created; no production accounting is reset.
                    bank.cancel(ident)

    async def test_initial_ai_runs_between_bounded_documentation_pages(self):
        runner=self.runner();events=[];pages=[]
        original=runner.transport.payload
        def payload(prompt):
            events.append(('ai',len(pages)))
            return original(prompt)
        runner.transport.payload=payload
        def documentation(store,max_files):
            self.assertEqual(max_files,8)
            page=len(pages);pages.append(page);events.append(('read',page+1))
            return {'items':[{'key':'repository:page-'+str(page)+'-'+str(i),
                             'title':'Documentation '+str(i),'text':'Documented knowledge '+str(page)+' '+str(i)}
                            for i in range(8)],
                    'coverage':[{'source':'Selected repository refresh','attempted':8,'eligible':24}]}
        with patch('backend.brain_legacy.refresh_repositories',side_effect=documentation):
            reply=await runner.initialization.action({'action':'start','operation_id':'interleave','budget_seconds':14400})
            ident=reply['initialization']['id']
            await runner.io(runner.initialization.bank.update,ident,capture_complete=True)
            await asyncio.wait_for(runner.task,10)
        self.assertEqual(events[0],('read',1))
        self.assertIn(('ai',1),events)
        self.assertLess(events.index(('ai',1)),events.index(('read',2)))
        saved=runner.initialization.bank.get(ident)
        self.assertEqual(saved['status'],'completed')
        self.assertTrue(saved['local_sources']['done'])
        self.assertEqual(saved['local_sources']['repository_attempted'],24)
        self.assertGreater(saved['charged_seconds'],0)

    async def test_completion_waits_for_every_local_page_even_without_pending_ai(self):
        self.analyze_saved_items();runner=self.runner();pages=[]
        def documentation(store,max_files):
            pages.append(max_files)
            return {'items':[],'coverage':[{'source':'Selected repository refresh','attempted':8,'eligible':16}]}
        with patch('backend.brain_legacy.refresh_repositories',side_effect=documentation):
            reply=await runner.initialization.action({'action':'start','operation_id':'local-complete','budget_seconds':14400})
            ident=reply['initialization']['id']
            await runner.io(runner.initialization.bank.update,ident,capture_complete=True)
            await asyncio.wait_for(runner.task,10)
        saved=runner.initialization.bank.get(ident)
        self.assertEqual(pages,[8,8])
        self.assertEqual(saved['status'],'completed')
        self.assertTrue(saved['local_sources']['done'])
        self.assertEqual(runner.transport.launches,0)

    async def test_local_completion_cannot_finish_before_browser_capture(self):
        self.analyze_saved_items();runner=self.runner()
        reply=await runner.initialization.action({'action':'start','operation_id':'capture-wait','budget_seconds':14400})
        ident=reply['initialization']['id']
        for _ in range(100):
            saved=runner.initialization.bank.get(ident)
            if saved.get('local_sources',{}).get('done'):break
            await asyncio.sleep(.01)
        self.assertTrue(saved['local_sources']['done'])
        self.assertNotEqual(saved['status'],'completed')
        self.assertFalse(saved['capture_complete'])
        await runner.initialization.action({'action':'stop','id':ident})
        await asyncio.wait_for(runner.task,4)
        self.assertEqual(runner.initialization.bank.get(ident)['status'],'paused')
        self.assertEqual(runner.transport.launches,0)

    async def test_resume_continues_saved_page_count_without_reimport_or_bank_reset(self):
        self.analyze_saved_items();runner=self.runner();bank=runner.initialization.bank
        run=bank.start('resume-documents',14400);ident=run['id']
        bank.update(ident,capture_complete=True,
                    capture_scope={'artifacts':True,'sessions':True,'memories':True,'folders':[]},
                    local_sources={'imported_existing':True,'repository_attempted':80,'repository_target':96})
        bank.pause(ident,'Saved source sweep')
        calls=[]
        def documentation(store,max_files):
            calls.append(max_files)
            if len(calls)==1:runner.stop_event.set()
            return {'items':[],'coverage':[{'source':'Selected repository refresh','attempted':8,'eligible':96}]}
        with patch('backend.brain_legacy.refresh_repositories',side_effect=documentation), \
             patch.object(runner.brain,'import_existing') as imported:
            await runner.initialization.action({'action':'resume','id':ident})
            await asyncio.wait_for(runner.task,4)
            paused=bank.get(ident)
            self.assertEqual(paused['status'],'paused')
            self.assertEqual(paused['local_sources']['repository_attempted'],88)
            self.assertEqual(calls,[8])
            await runner.initialization.action({'action':'resume','id':ident})
            await asyncio.wait_for(runner.task,4)
            imported.assert_not_called()
        saved=bank.get(ident)
        self.assertEqual(saved['id'],run['id'])
        self.assertEqual(saved['budget_seconds'],14400)
        self.assertEqual(saved['charged_seconds'],0)
        self.assertEqual(saved['local_sources']['repository_attempted'],96)
        self.assertTrue(saved['local_sources']['done'])
        self.assertEqual(saved['status'],'completed')
        self.assertEqual(calls,[8,8])

    async def test_status_reports_actual_worker_without_dispatch_or_allowance_refund(self):
        runner=self.runner();bank=runner.initialization.bank
        run=bank.start('worker-status',14400);ident=run['id']
        bank.update(ident,status='running',capture_complete=True)
        key='personal-hub-brain-status'
        claim=runner.maintenance.claim_initialization(key,key,ident)
        self.assertTrue(claim['dispatch'])
        before=bank.get(ident)
        runner.initialization_id=ident
        orphan=(await runner.initialization.status())['initialization']
        self.assertFalse(orphan['worker_active'])
        self.assertTrue(orphan['active_inference'])
        completed=asyncio.Event();runner.task=asyncio.create_task(completed.wait())
        try:
            running=(await runner.initialization.status())['initialization']
            self.assertTrue(running['worker_active'])
            runner.initialization_id='another-run'
            self.assertFalse((await runner.initialization.status())['initialization']['worker_active'])
            runner.initialization_id=ident
        finally:
            completed.set();await runner.task
        self.assertFalse((await runner.initialization.status())['initialization']['worker_active'])
        after=bank.get(ident)
        self.assertEqual(after['status'],'running')
        self.assertEqual(after['charged_seconds'],before['charged_seconds'])
        self.assertEqual(after['remaining_seconds'],before['remaining_seconds'])
        self.assertTrue(runner.maintenance.state()['active'])
        self.assertEqual(runner.transport.launches,0)


class ContinueBuildingTests(unittest.IsolatedAsyncioTestCase):
    """Continue building takes priority over a routine refresh/daily-care cycle."""
    setUp = InitializationRunnerTests.setUp
    runner = InitializationRunnerTests.runner

    def paused_run(self, runner):
        run = runner.initialization.bank.start('continue', 14400)
        runner.initialization.bank.update(run['id'], cursor={'phase': 'memories', 'checkpoint': 3},
                                          capture_scope={'artifacts': True, 'sessions': True, 'memories': True, 'folders': []})
        runner.initialization.bank.pause(run['id'], 'Paused by user')
        return run

    async def test_continue_stops_a_routine_cycle_then_resumes_the_build(self):
        runner = self.runner(); run = self.paused_run(runner)
        runner.stop_event = asyncio.Event()
        stopped = runner.stop_event

        async def routine():
            await stopped.wait()  # a routine cycle that honours Stop
        runner.task = asyncio.create_task(routine()); runner.initialization_id = None

        reply = await runner.initialization.action({'action': 'resume', 'id': run['id']})
        self.assertTrue(stopped.is_set(), 'the routine cycle was asked to stop')
        self.assertEqual(reply['initialization']['status'], 'collecting')
        self.assertEqual(runner.initialization_id, run['id'])
        await runner.initialization.action({'action': 'stop', 'id': run['id']}); await asyncio.wait_for(runner.task, 10)
        self.assertEqual(runner.initialization.bank.get(run['id'])['status'], 'paused')

    async def test_continue_reports_plainly_when_a_routine_cycle_does_not_settle(self):
        runner = self.runner(); run = self.paused_run(runner)
        runner.stop_event = asyncio.Event(); release = asyncio.Event()

        async def stubborn():
            await release.wait()  # still finishing a bounded step
        runner.task = asyncio.create_task(stubborn()); runner.initialization_id = None
        with patch('backend.initialization_runner.ROUTINE_STOP_WAIT', 0.05):
            with self.assertRaisesRegex(ValueError, 'Press Continue building again'):
                await runner.initialization.action({'action': 'resume', 'id': run['id']})
        self.assertEqual(runner.initialization.bank.get(run['id'])['status'], 'paused', 'the build is untouched')
        release.set(); await runner.task

    async def test_an_active_build_still_refuses_a_second_start(self):
        runner = self.runner(); run = self.paused_run(runner)
        runner.task = asyncio.create_task(asyncio.sleep(5)); runner.initialization_id = 'another-run'
        with self.assertRaisesRegex(ValueError, 'Wait for the current cycle'):
            await runner.initialization.action({'action': 'resume', 'id': run['id']})
        runner.task.cancel()


class BuildIgnoresDailySwitchTests(unittest.IsolatedAsyncioTestCase):
    """Turning daily care off must never stop the build from organizing."""
    setUp = InitializationRunnerTests.setUp
    runner = InitializationRunnerTests.runner

    async def test_build_organizes_with_dreaming_and_daily_care_off(self):
        self.brain.configure({'dreaming': False, 'cleaning': False, 'daily_enabled': False})
        runner = self.runner()
        reply = await runner.initialization.action({'action': 'start', 'operation_id': 'switch-off', 'budget_seconds': 14400})
        ident = reply['initialization']['id']
        await runner.io(runner.initialization.bank.update, ident, capture_complete=True, cursor={'phase': 'done', 'checkpoint': 1})
        await asyncio.wait_for(runner.task, 10)
        result = runner.initialization.bank.get(ident)
        self.assertEqual(result['status'], 'completed', result.get('error'))
        self.assertGreater(runner.transport.launches, 0, 'the build used AI even though daily Dreaming is off')
        self.assertEqual(knowledge_stats(self.store)['pending'], 0)


class BatchStepUpTests(unittest.IsolatedAsyncioTestCase):
    """One old timeout must not keep every later batch small."""
    setUp = InitializationRunnerTests.setUp
    runner = InitializationRunnerTests.runner

    async def test_three_successes_step_back_up_one_size(self):
        self.brain.configure({'economical': True})
        runner = self.runner(); bank = runner.initialization.bank; run = bank.start('step-up', 14400); ident = run['id']
        bank.update(ident, capture_complete=True, local_sources={'done': True},
                    progress={'catalogue_ready': True, 'clusters_reviewed': 0, 'cluster_queue': [],
                              'batch_retry': {'scope': 'remaining-evidence', 'level': 2}})
        calls = []
        async def execute(*args, **kwargs):
            calls.append(kwargs['batch_limit'])
            batch = self.brain.model_input(1, max_characters=kwargs['semantic_characters'])
            applied = self.brain.apply_analysis({'clusters': [{'key': 'topics', 'title': 'Topics', 'summary': 'Knowledge',
                'parent_key': None, 'item_ids': [i['id'] for i in batch]}], 'links': [], 'summary': 'ok', 'gaps': []}, batch)
            if len(calls) == 7: runner.stop_event.set()
            return {'status': 'partial', 'covered_ids': applied['covered_ids'], 'covered_items': len(applied['covered_ids'])}
        with patch.object(runner, 'execute', side_effect=execute), patch('backend.knowledge_domains.organize_domains', return_value=0):
            await runner.initialization.run(ident)
        self.assertEqual(calls, [2, 2, 2, 8, 8, 8, 40])
        self.assertNotIn('batch_retry', bank.get(ident)['progress'])


class RejectedAnswerRetryTests(unittest.IsolatedAsyncioTestCase):
    setUp = InitializationRunnerTests.setUp
    runner = InitializationRunnerTests.runner

    async def test_any_rejected_answer_retries_smaller_then_continues(self):
        self.brain.configure({'economical': True})
        runner = self.runner(); bank = runner.initialization.bank; run = bank.start('reject', 14400); ident = run['id']
        bank.update(ident, capture_complete=True, local_sources={'done': True},
                    progress={'catalogue_ready': True, 'clusters_reviewed': 0, 'cluster_queue': []})
        calls = []
        async def execute(*args, **kwargs):
            calls.append(kwargs['batch_limit'])
            if len(calls) == 1: return {'status': 'failed', 'summary': 'Some new validation message'}
            batch = self.brain.model_input(1, max_characters=kwargs['semantic_characters'])
            applied = self.brain.apply_analysis({'clusters': [{'key': 't', 'title': 'T', 'summary': 'K',
                'parent_key': None, 'item_ids': [i['id'] for i in batch]}], 'links': [], 'summary': 'ok', 'gaps': []}, batch)
            if len(calls) == 2: runner.stop_event.set()
            return {'status': 'partial', 'covered_ids': applied['covered_ids'], 'covered_items': len(applied['covered_ids'])}
        with patch.object(runner, 'execute', side_effect=execute), patch('backend.knowledge_domains.organize_domains', return_value=0):
            await runner.initialization.run(ident)
        self.assertEqual(calls[:2], [40, 8])
        self.assertEqual(bank.get(ident)['status'], 'paused', 'stopped by the user, not failed')
