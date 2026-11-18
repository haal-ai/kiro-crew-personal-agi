import hashlib
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone

from backend.initialization import Initialization
from backend.maintenance import Maintenance
from backend.brain_recovery import BrainRecovery
from backend.store import Store


class InitializationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(self.temp.name)
        self.now=datetime(2026,11,6,22,59,30,tzinfo=timezone.utc)
        self.init=Initialization(self.store,lambda:self.now)
        self.maintenance=Maintenance(self.store,lambda:self.now)

    def start(self,budget=14400,operation='initial-baseline'):
        return self.init.start(operation,budget)

    def claim(self,run,suffix='one'):
        slot='personal-hub-brain-init-'+suffix
        return self.maintenance.claim_initialization(slot,slot,run['id'])

    def finish(self,claim,elapsed=65):
        self.now+=timedelta(seconds=elapsed)
        return self.maintenance.finish(claim['id'],confirmed_stopped=True,outcome='completed')

    def test_start_is_idempotent_and_an_unfinished_run_cannot_gain_a_new_bank(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            runs=list(pool.map(lambda _:self.start(),range(4)))
        self.assertEqual(len({run['id'] for run in runs}),1)
        self.assertEqual(runs[0]['remaining_seconds'],14400)
        with self.assertRaises(ValueError):self.start(7200)
        with self.assertRaises(ValueError):self.start(operation='another')
        self.assertEqual(len(self.init.state()['runs']),1)
        for budget in (True,119,14401):
            with self.assertRaises(ValueError):self.init.start('invalid-'+str(budget),budget)

    def test_initialization_has_its_own_durable_allowance_and_daily_limit_is_unchanged(self):
        run=self.start();before=self.maintenance.state()['settings']
        claim=self.claim(run)
        self.assertTrue(claim['dispatch']);self.assertEqual(claim['reserved_seconds'],120)
        self.assertEqual(claim['day_id'],'initialization:'+run['id'])
        self.assertEqual(claim['initialization_id'],run['id'])
        self.assertEqual(self.maintenance.state()['days']['dreaming']['charged_seconds'],0)
        self.finish(claim,65)
        self.assertEqual(self.init.get(run['id'])['charged_seconds'],65)
        self.assertEqual(self.init.get(run['id'])['remaining_seconds'],14400-65)
        self.assertEqual(self.maintenance.state()['settings'],before)
        self.assertEqual(before['dreaming']['budget_seconds'],1800)
        self.assertFalse(self.maintenance.state()['active'])

    def test_bank_and_reservation_survive_midnight_without_reset_or_short_turn(self):
        run=self.start();claim=self.claim(run)
        self.assertEqual(claim['reserved_seconds'],120)
        self.assertEqual(claim['deadline'],'2026-11-06T23:01:30+00:00')
        self.finish(claim,65)  # crosses midnight Europe/Paris
        reopened=Initialization(Store(self.temp.name),lambda:self.now)
        self.assertEqual(reopened.get(run['id'])['remaining_seconds'],14400-65)
        self.assertEqual(self.maintenance.state()['days']['dreaming']['charged_seconds'],0)
        second=self.claim(run,'two');self.assertEqual(second['day_id'],claim['day_id'])
        self.finish(second,30)
        self.assertEqual(reopened.get(run['id'])['charged_seconds'],95)

    def test_every_native_lane_shares_the_active_lease_fence(self):
        run=self.start()
        ordinary=self.maintenance.claim('dreaming','daily','personal-hub-daily')
        self.assertEqual(self.claim(run)['reason'],'reconcile_active_slot')
        self.finish(ordinary,10)
        initial=self.claim(run)
        self.assertEqual(self.maintenance.claim('dreaming','later','personal-hub-later')['reason'],'reconcile_active_slot')
        self.assertEqual(self.maintenance.claim('cleaning','clean','personal-hub-clean')['reason'],'reconcile_active_slot')
        with self.assertRaises(ValueError):self.init.resume(run['id'])
        with self.assertRaises(ValueError):self.init.cancel(run['id'])
        retry=self.claim(run);self.assertFalse(retry['dispatch']);self.assertEqual(retry['reason'],'already_claimed')
        self.finish(initial,20)

    def test_stop_resume_and_restart_retain_charged_usage_and_capture_progress(self):
        run=self.start();claim=self.claim(run);self.finish(claim,45)
        cursor={'phase':'memory','memory_index':2,'artifact_slugs':['known-artifact']}
        self.init.update(run['id'],cursor=cursor,stage='capturing',capture_scope={'memories':True},local_sources={'refreshed':True},capture_coverage=[{'source':'Memory','read':13}],pending=24)
        self.init.pause(run['id'],'Stopped by user')
        self.assertEqual(self.claim(run,'paused')['reason'],'initialization_not_running')
        reopened=Initialization(Store(self.temp.name),lambda:self.now)
        resumed=reopened.resume(run['id'])
        self.assertEqual(resumed['charged_seconds'],45);self.assertEqual(resumed['cursor'],cursor)
        self.assertEqual(resumed['status'],'collecting')
        self.assertEqual(resumed['pending'],24);self.assertEqual(resumed['capture_scope'],{'memories':True});self.assertEqual(resumed['local_sources'],{'refreshed':True})
        self.assertEqual(self.maintenance.state()['days']['dreaming']['charged_seconds'],0)

    def test_tiny_allowances_never_dispatch_and_never_reset_the_bank(self):
        self.now=datetime(2026,11,6,12,tzinfo=timezone.utc)
        self.maintenance.settings({'dreaming':{'budget_seconds':119}})
        daily=self.maintenance.claim_brain('personal-hub-brain-small','personal-hub-brain-small')
        self.assertFalse(daily['dispatch']);self.assertEqual(daily['reason'],'minimum_allowance')
        self.assertEqual(self.maintenance.state()['days']['dreaming']['steps'],0)
        self.assertEqual(daily['minimum_seconds'],120)
        self.maintenance.settings({'dreaming':{'budget_seconds':120}})
        allowed=self.maintenance.claim_brain('personal-hub-brain-full','personal-hub-brain-full')
        self.assertTrue(allowed['dispatch']);self.assertEqual(allowed['reserved_seconds'],120)
        self.finish(allowed,1)
        self.assertEqual(self.maintenance.claim_brain('personal-hub-brain-short','personal-hub-brain-short')['reason'],'minimum_allowance')
        run=self.start(120);first=self.claim(run);self.assertEqual(first['reserved_seconds'],120);self.finish(first,5)
        refused=self.claim(run,'small')
        self.assertFalse(refused['dispatch']);self.assertEqual(refused['remaining_seconds'],115);self.assertEqual(refused['minimum_seconds'],120)
        self.assertEqual(self.init.get(run['id'])['charged_seconds'],5)
        self.assertFalse(self.maintenance.state()['active'])
        self.init.pause(run['id'],'Allowance nearly used',status='budget_paused')
        with self.assertRaises(ValueError):self.init.resume(run['id'])
        with self.assertRaises(ValueError):self.start(120,'reset-attempt')

    def test_completion_requires_a_finished_capture_and_settled_inference(self):
        run=self.start()
        with self.assertRaises(ValueError):self.init.complete(run['id'])
        self.init.update(run['id'],capture_complete=True,stage='organizing')
        claim=self.claim(run)
        with self.assertRaises(ValueError):self.init.complete(run['id'])
        self.finish(claim,10)
        done=self.init.complete(run['id'],'Baseline established')
        self.assertEqual(done['status'],'completed');self.assertIsNone(self.init.state()['active'])
        with self.assertRaises(ValueError):self.init.resume(run['id'])
        second=self.start(7200,'explicit-next-run');self.assertNotEqual(second['id'],run['id'])
        self.assertEqual(second['remaining_seconds'],7200)

    def test_progress_updates_cannot_edit_identity_or_allowance(self):
        run=self.start()
        for patch in ({'charged_seconds':0},{'budget_seconds':20000},{'id':'other'},{'pending':True},{'cursor':{'data':'x'*1_000_001}}):
            with self.assertRaises(ValueError):self.init.update(run['id'],**patch)
        with self.assertRaises(ValueError):self.maintenance.claim_initialization('wrong','personal-hub-brain-right',run['id'])
        with self.store.db() as db:
            ledger=self.store._get(db,'maintenance-day',run['ledger_id']);ledger['initialization_id']='foreign';self.store._put(db,'maintenance-day',ledger)
        with self.assertRaises(ValueError):self.claim(run)


class Transport:
    def __init__(self):self.receipt=None;self.cancels=0
    def inspect(self,key):return {'exists':True,'owner_matches':True,'expected_task_known':True,'same_task':True}
    async def reconcile(self,key,prompt,started):return self.receipt
    async def cancel(self,key):self.cancels+=1;return True
    async def release(self,key):pass


class InitializationRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_initialization_claim_recovers_using_native_terminal_time(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(folder);start=datetime.now(timezone.utc)-timedelta(minutes=3)
            initialization=Initialization(store,lambda:start);run=initialization.start('recover',14400)
            maintenance=Maintenance(store,lambda:start);slot='personal-hub-brain-initialization-recovery'
            transport=Transport();recovery=BrainRecovery(store,transport);prompt='Exact initial evidence'
            recovery.prepare(slot,prompt);claim=maintenance.claim_initialization(slot,slot,run['id'])
            with self.assertRaises(ValueError):recovery.claimed(slot,{**claim,'initialization_id':'foreign'})
            recovery.claimed(slot,claim);recovery.launched(slot)
            transport.receipt={'confirmed':True,'source':'native_stop_event','event_id':'native-owned','settlement_source':'native_done','turn_generation':1,'prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest(),'stopped_at':(start+timedelta(seconds=60)).isoformat()}
            result=await recovery.recover(allow_known_cancel=True)
            self.assertTrue(result['clear_fence']);self.assertEqual(transport.cancels,0)
            self.assertEqual(initialization.get(run['id'])['charged_seconds'],60)
            self.assertEqual(maintenance.state()['days']['dreaming']['charged_seconds'],0)


if __name__=='__main__':unittest.main()
