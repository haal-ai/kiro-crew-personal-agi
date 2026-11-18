import asyncio
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch

from backend.brain import Brain
from backend.brain_recovery import BrainRecovery
from backend.brain_runtime import BrainRunner
from backend.maintenance import Maintenance
from backend.processing_time import AwakeTimer,IdleSleepGuard,ProcessingDeadline,ProcessingSuspended
from backend.store import Store
from tests.test_brain_runtime import Transport


class ProcessingTimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_result_queued_after_sleep_is_rejected_even_if_already_done(self):
        clocks={'awake':10,'wall':100}
        timer=AwakeTimer(awake=lambda:clocks['awake'],wall=lambda:clocks['wall'])
        task=asyncio.create_task(asyncio.sleep(0,result={'ok':True}))
        await task
        clocks.update(awake=20,wall=3710)
        with self.assertRaises(ProcessingSuspended):await timer.wait(task,asyncio.Event(),120)
        self.assertEqual(timer.elapsed,10)

    async def test_finished_result_cannot_bypass_active_deadline(self):
        clocks={'awake':0,'wall':100}
        timer=AwakeTimer(awake=lambda:clocks['awake'],wall=lambda:clocks['wall'])
        task=asyncio.create_task(asyncio.sleep(0,result={}))
        await task;clocks.update(awake=121,wall=221)
        with self.assertRaises(ProcessingDeadline):await timer.wait(task,asyncio.Event(),120)

    async def test_user_stop_does_not_wait_for_model_completion(self):
        timer=AwakeTimer();event=asyncio.Event();event.set()
        task=asyncio.create_task(asyncio.sleep(60))
        try:
            with self.assertRaisesRegex(TimeoutError,'Stopped by user'):await timer.wait(task,event,120)
        finally:task.cancel();await asyncio.gather(task,return_exceptions=True)

    async def test_idle_guard_is_bounded_and_released_without_changing_power_preferences(self):
        process=SimpleNamespace(returncode=None,terminate=lambda:None,wait=AsyncMock(return_value=0))
        with patch('backend.processing_time.sys.platform','darwin'),patch('backend.processing_time.asyncio.create_subprocess_exec',AsyncMock(return_value=process)) as start:
            guard=await IdleSleepGuard().start(120)
            self.assertEqual(start.call_args.args,('/usr/bin/caffeinate','-i','-t','150'))
            await guard.close();await guard.close()
            self.assertIsNone(guard.process);process.wait.assert_awaited_once()

    async def test_sleep_failure_settles_awake_time_and_truthful_outcome_only_after_confirmed_stop(self):
        with tempfile.TemporaryDirectory() as root:
            store=Store(root);Brain(store).configure({})
            transport=Transport({})
            timer=SimpleNamespace(elapsed=16.1,check=lambda _:None,
                wait=AsyncMock(side_effect=ProcessingSuspended('The computer slept. Progress is saved; resume to continue.')))
            runner=BrainRunner(store,SimpleNamespace(),transport)
            with patch('backend.brain_runtime.AwakeTimer',return_value=timer):
                with self.assertRaises(ProcessingSuspended):await runner.infer('Test exact evidence')
            with store.read() as db:lease=store._list(db,'maintenance-lease')[0]
            self.assertEqual(lease['charged_seconds'],17);self.assertEqual(lease['state'],'failed')
            self.assertEqual(lease['accounting_basis'],'awake_elapsed');self.assertFalse(runner.fenced)
            self.assertEqual(transport.releases,1)

    async def test_unconfirmed_stop_keeps_full_reservation_despite_short_awake_measurement(self):
        with tempfile.TemporaryDirectory() as root:
            store=Store(root);Brain(store).configure({})
            transport=Transport({},False)
            timer=SimpleNamespace(elapsed=1,check=lambda _:None,
                wait=AsyncMock(side_effect=ProcessingSuspended('The computer slept')))
            runner=BrainRunner(store,SimpleNamespace(),transport)
            with patch('backend.brain_runtime.AwakeTimer',return_value=timer):
                with self.assertRaises(ProcessingSuspended):await runner.infer('Exact bounded prompt')
            self.assertTrue(runner.fenced)
            self.assertEqual(Maintenance(store).state()['days']['dreaming']['charged_seconds'],120)
            self.assertEqual(Maintenance(store).state()['active'][0]['state'],'active')
            self.assertEqual(transport.releases,0)

    def test_awake_accounting_excludes_sleep_but_legacy_wall_accounting_is_preserved(self):
        with tempfile.TemporaryDirectory() as root:
            store=Store(root);instant=datetime(2026,11,7,tzinfo=timezone.utc)
            clock=[instant];m=Maintenance(store,lambda:clock[0]);key='personal-hub-brain-time'
            m.claim_brain(key,key);clock[0]+=timedelta(seconds=3600)
            lease=m.finish(key,confirmed_stopped=True,outcome='failed',awake_seconds=19.1)
            self.assertEqual(lease['charged_seconds'],20);self.assertEqual(lease['wall_seconds'],3600)
            m.claim('cleaning','legacy','personal-hub-legacy');clock[0]+=timedelta(seconds=300)
            self.assertEqual(m.finish('legacy',confirmed_stopped=True)['charged_seconds'],300)
            with self.assertRaises(ValueError):m.finish('legacy',awake_seconds=1)
