"""Recovery uses a captured task boundary, never restored idle status alone."""
import asyncio
import tempfile
import sys
import types
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from backend.brain_recovery import BrainRecovery
from backend.brain_runtime import BrainRunner
from backend.maintenance import Maintenance
from backend.maintenance_runner import NativeSlotTransport
from backend.store import Store


class NativeSettlementTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name)
        self.key = 'personal-hub-brain-settlement'
        self.prompt = 'Private evidence for one owned turn'
        self.slot = SimpleNamespace(_app='personal-hub', running=False, queue_depth=0,
                                    task=None, _turn_generation=1, project=str(self.store.path.parent),
                                    messages=[{'role': 'user', 'content': self.prompt}])
        self.live = self.slot
        self.state = SimpleNamespace(get_slot=lambda key: self.live if key == self.key else None)
        self.ctx = SimpleNamespace(name='personal-hub', http_app={'state': self.state})
        self.transport = NativeSlotTransport(self.store, self.ctx)
        self.recovery = BrainRecovery(self.store, self.transport)
        self.recovery.prepare(self.key, self.prompt)
        self.claim = Maintenance(self.store).claim('dreaming', self.key, self.key)
        self.recovery.claimed(self.key, self.claim)
        self.recovery.launched(self.key)

    async def completed_task(self):
        task = asyncio.create_task(asyncio.sleep(0))
        await task
        return task

    async def capture(self):
        task = await self.completed_task()
        await self.transport._record_settlement(self.key, self.slot, task, self.prompt, 1,
                                                datetime.now(timezone.utc).isoformat())

    async def test_restart_recovers_without_wire_done_and_preserves_original_evidence(self):
        await self.capture()
        # Host restores generation zero and omits all wire-only done rows.
        self.slot._turn_generation = 0
        restarted = NativeSlotTransport(Store(self.temp.name), self.ctx)
        result = await BrainRecovery(Store(self.temp.name), restarted).recover()
        self.assertTrue(result['clear_fence'])
        state = Maintenance(self.store).state()
        self.assertFalse(state['active'])
        with self.store.read() as db:
            receipts = self.store._list(db, 'maintenance-reconciliation')
        self.assertEqual(receipts[0]['evidence']['settlement_source'], 'observed_native_task')
        self.assertNotIn(self.prompt, str(result))

    async def test_real_launch_callback_persists_boundary_before_release(self):
        self.slot.messages = []
        self.slot._turn_generation = 0
        async def execute():
            await asyncio.sleep(0)
            self.slot.messages.append({'role': 'assistant', 'content': '{"ok": true}'})
            self.slot.running = False
        def dispatch(prompt, runner, state):
            self.slot.messages.append({'role': 'user', 'content': prompt})
            self.slot._turn_generation = 1
            self.slot.running = True
            self.slot.task = asyncio.create_task(execute())
            return True
        released = []
        async def release():
            released.append(True)
        self.slot.enqueue_or_run_prompt = dispatch
        self.transport.held[self.key] = SimpleNamespace(slot=self.slot, release=release)
        module = types.ModuleType('kiro_crew.dashboard.chat_runner')
        module._run_chat = object()
        with patch.dict(sys.modules, {'kiro_crew.dashboard.chat_runner': module}):
            handle = await self.transport.launch(self.key, self.prompt)
        self.assertEqual(await self.transport.result(handle), {'ok': True})
        await self.transport.release(self.key)
        self.assertEqual(released, [True])
        self.slot.task = None
        self.slot._turn_generation = 0
        restarted = NativeSlotTransport(Store(self.temp.name), self.ctx)
        self.assertIsNotNone(await restarted.reconcile(self.key, self.prompt, self.claim['started']))

    async def test_legacy_missing_receipt_remains_blocked_with_repair_required(self):
        self.transport.retire_interrupted = None  # host without supported archival
        self.slot._turn_generation = 0
        result = await self.recovery.recover(allow_known_cancel=True)
        self.assertFalse(result['clear_fence'])
        self.assertTrue(result['blocked'][0]['repair_required'])
        self.assertTrue(Maintenance(self.store).state()['active'])
        runner = BrainRunner(self.store, self.ctx, self.transport)
        reply = await runner.recover()
        self.assertFalse(reply['recovered'])
        self.assertIn('Repeating this check or reinstalling cannot reconstruct it', reply['message'])
        self.assertNotIn('try again after it stops', reply['message'])

    def close_module(self, *, fail=False, replace=False):
        module = types.ModuleType('kiro_crew.dashboard.chat_handlers')
        class SlotCloseError(ValueError):
            def __init__(self, message, **kwargs): super().__init__(message)
        module.SlotCloseError = SlotCloseError
        async def close(state, slot, key, *, pre_pop_check):
            if replace: self.live = object()
            pre_pop_check()
            if fail: raise ValueError('Host archival failed')
            if slot.task is not None and not slot.task.done():
                slot.task.cancel()
            self.live = None
        module.close_slot = close
        return module

    async def test_explicit_legacy_retirement_preserves_reservation_charge(self):
        self.slot._turn_generation = 0
        before = Maintenance(self.store).state()['days']['dreaming']['charged_seconds']
        with patch.dict(sys.modules, {'kiro_crew.dashboard.chat_handlers': self.close_module()}):
            result = await self.recovery.recover(allow_known_cancel=True)
        self.assertTrue(result['clear_fence'])
        self.assertIsNone(self.live)
        after = Maintenance(self.store).state()
        self.assertEqual(after['days']['dreaming']['charged_seconds'], before)
        self.assertFalse(after['active'])
        with self.store.read() as db:
            lease = self.store._get(db, 'maintenance-lease', self.key)
        self.assertTrue(lease['historical_end_unknown'])
        self.assertEqual(lease['accounting_basis'], 'existing_reservation_retained')

    async def test_no_explicit_recovery_does_not_retire_legacy_worker(self):
        with patch.dict(sys.modules, {'kiro_crew.dashboard.chat_handlers': self.close_module()}):
            result = await self.recovery.recover()
        self.assertFalse(result['clear_fence'])
        self.assertIs(self.live, self.slot)

    async def test_explicit_retirement_awaits_exact_active_original_task(self):
        self.slot.task = asyncio.create_task(asyncio.Event().wait())
        self.slot.running = True
        task = self.slot.task
        with patch.dict(sys.modules, {'kiro_crew.dashboard.chat_handlers': self.close_module()}):
            result = await self.recovery.recover(allow_known_cancel=True)
        self.assertTrue(result['clear_fence'])
        self.assertTrue(task.done())
        self.assertTrue(task.cancelled())

    async def test_archival_failure_or_replacement_retains_reservation(self):
        for kwargs in ({'fail': True}, {'replace': True}):
            self.live = self.slot
            with patch.dict(sys.modules, {'kiro_crew.dashboard.chat_handlers': self.close_module(**kwargs)}):
                result = await self.recovery.recover(allow_known_cancel=True)
            self.assertFalse(result['clear_fence'])
            self.assertTrue(Maintenance(self.store).state()['active'])

    async def test_foreign_project_and_changed_prompt_cannot_be_retired(self):
        for field, value in (('project', '/different/account'), ('messages', [{'role': 'user', 'content': 'other'}])):
            original = getattr(self.slot, field)
            setattr(self.slot, field, value)
            with patch.dict(sys.modules, {'kiro_crew.dashboard.chat_handlers': self.close_module()}):
                result = await self.recovery.recover(allow_known_cancel=True)
            self.assertFalse(result['clear_fence'])
            self.assertIs(self.live, self.slot)
            setattr(self.slot, field, original)

    async def test_crash_after_archival_receipt_can_finish_without_repeating_close(self):
        with patch.dict(sys.modules, {'kiro_crew.dashboard.chat_handlers': self.close_module()}):
            await self.transport.retire_interrupted(self.key, self.prompt, self.claim['started'])
        restarted = NativeSlotTransport(Store(self.temp.name), self.ctx)
        result = await BrainRecovery(Store(self.temp.name), restarted).recover()
        self.assertTrue(result['clear_fence'])

    async def test_foreign_owner_replaced_task_and_new_generation_cannot_record(self):
        task = await self.completed_task()
        for field, value in (('_app', 'foreign-app'), ('_turn_generation', 2), ('task', object())):
            original = getattr(self.slot, field)
            setattr(self.slot, field, value)
            await self.transport._record_settlement(self.key, self.slot, task, self.prompt, 1,
                                                    datetime.now(timezone.utc).isoformat())
            setattr(self.slot, field, original)
        with self.store.read() as db:
            self.assertFalse(self.store._list(db, 'native-settlement'))

    async def test_unfinished_task_cannot_attest_settlement(self):
        event = asyncio.Event()
        task = asyncio.create_task(event.wait())
        try:
            await self.transport._record_settlement(self.key, self.slot, task, self.prompt, 1,
                                                    datetime.now(timezone.utc).isoformat())
            self.assertIsNone(await self.transport._saved_settlement(self.key, self.prompt, self.claim['started']))
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_wrong_prompt_new_turn_and_foreign_account_cannot_reuse_receipt(self):
        await self.capture()
        self.assertIsNone(await self.transport.reconcile(self.key, 'Different prompt', self.claim['started']))
        self.slot._turn_generation = 2
        self.assertIsNone(await self.transport.reconcile(self.key, self.prompt, self.claim['started']))
        self.slot._turn_generation = 0
        with tempfile.TemporaryDirectory() as foreign:
            transport = NativeSlotTransport(Store(foreign), self.ctx)
            self.assertIsNone(await transport.reconcile(self.key, self.prompt, self.claim['started']))

    async def test_running_or_queued_slot_keeps_fence_even_with_receipt(self):
        await self.capture()
        for field, value in (('running', True), ('queue_depth', 1)):
            original = getattr(self.slot, field)
            setattr(self.slot, field, value)
            result = await self.recovery.recover()
            self.assertFalse(result['clear_fence'])
            setattr(self.slot, field, original)

    async def test_reload_releases_only_durably_settled_account_owned_worker_lease(self):
        released = []
        async def release(): released.append(self.key)
        lease = SimpleNamespace(app='personal-hub', key=self.key, slot=self.slot, release=release)
        worker = types.ModuleType('kiro_crew.apps.worker_slots')
        worker._registry = SimpleNamespace(leases={self.key: lease})
        apps = types.ModuleType('kiro_crew.apps')
        apps.worker_slots = worker
        with patch.dict(sys.modules, {'kiro_crew.apps': apps, 'kiro_crew.apps.worker_slots': worker}):
            await self.transport._release_settled_worker_leases()
            self.assertEqual(released, [])
            Maintenance(self.store).finish(self.key, confirmed_stopped=True, outcome='stopped')
            self.recovery.settled(self.key)
            self.slot.running = True
            await self.transport._release_settled_worker_leases()
            self.assertEqual(released, [])
            self.slot.running = False
            original = self.slot.project
            self.slot.project = '/foreign/account'
            await self.transport._release_settled_worker_leases()
            self.assertEqual(released, [])
            self.slot.project = original
            await self.transport._release_settled_worker_leases()
            self.assertEqual(released, [self.key])


    async def test_lease_whose_turn_record_was_removed_is_released_once_its_claim_is_terminal(self):
        released = []
        async def release(): released.append(self.key)
        lease = SimpleNamespace(app='personal-hub', key=self.key, slot=self.slot, release=release)
        worker = types.ModuleType('kiro_crew.apps.worker_slots')
        worker._registry = SimpleNamespace(leases={self.key: lease})
        apps = types.ModuleType('kiro_crew.apps'); apps.worker_slots = worker
        with self.store.db() as db:
            db.execute("DELETE FROM records WHERE kind='brain-turn'")  # removed by an old cleanup
        with patch.dict(sys.modules, {'kiro_crew.apps': apps, 'kiro_crew.apps.worker_slots': worker}):
            await self.transport._release_settled_worker_leases()
            self.assertEqual(released, [], 'an active claim is never released')
            Maintenance(self.store).finish(self.key, confirmed_stopped=True, outcome='stopped')
            self.slot.running = True
            await self.transport._release_settled_worker_leases()
            self.assertEqual(released, [], 'a running slot is never released')
            self.slot.running = False
            await self.transport._release_settled_worker_leases()
            self.assertEqual(released, [self.key])


if __name__ == '__main__':
    unittest.main()
