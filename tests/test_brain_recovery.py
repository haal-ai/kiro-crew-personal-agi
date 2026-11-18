import hashlib
import tempfile
import unittest
from datetime import datetime, timezone

from backend.brain_recovery import BrainRecovery
from backend.maintenance import Maintenance
from backend.store import Store


class Transport:
    def __init__(self):
        self.receipt = None
        self.inspection = {'exists': False}
        self.cancels = 0
        self.released = []
        self.reconciled = []

    def inspect(self, slot):
        return self.inspection

    async def reconcile(self, slot, prompt, started):
        self.reconciled.append((slot, prompt, started))
        return self.receipt

    async def cancel(self, slot):
        self.cancels += 1
        return True

    async def release(self, slot):
        self.released.append(slot)


class BrainRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name)
        self.transport = Transport()
        self.recovery = BrainRecovery(self.store, self.transport)
        self.maintenance = Maintenance(self.store)
        self.slot = 'personal-hub-brain-test-turn'
        self.prompt = 'Exact private source content: do not reveal in status'

    def launch_record(self):
        self.recovery.prepare(self.slot, self.prompt)
        claim = self.maintenance.claim('dreaming', self.slot, self.slot)
        self.recovery.claimed(self.slot, claim)
        self.recovery.launched(self.slot)
        return claim

    def receipt(self):
        return {'confirmed': True, 'source': 'native_stop_event', 'event_id': 'event-owned',
                'settlement_source': 'native_done', 'turn_generation': 1,
                'prompt_sha256': hashlib.sha256(self.prompt.encode()).hexdigest(),
                'stopped_at': datetime.now(timezone.utc).isoformat()}

    async def test_restart_uses_exact_prompt_receipt_and_preserves_accounting(self):
        claim = self.launch_record()
        self.transport.receipt = self.receipt()
        recovered = await BrainRecovery(Store(self.temp.name), self.transport).recover()
        self.assertTrue(recovered['clear_fence'])
        self.assertEqual(recovered['recovered'], [self.slot])
        self.assertEqual(self.transport.reconciled, [(self.slot, self.prompt, claim['started'])])
        self.assertEqual(self.transport.cancels, 0)
        self.assertFalse(self.maintenance.state()['active'])
        self.assertNotIn(self.prompt, str(recovered))

    async def test_missing_or_wrong_receipt_keeps_fence_lease_and_no_refund(self):
        self.launch_record()
        before = self.maintenance.state()['days']['dreaming']['charged_seconds']
        for receipt in (None, {**self.receipt(), 'prompt_sha256': 'foreign'}, {**self.receipt(), 'turn_generation': 2}):
            self.transport.receipt = receipt
            result = await self.recovery.recover()
            self.assertFalse(result['clear_fence'])
            self.assertTrue(result['blocked'])
            self.assertEqual(self.maintenance.state()['days']['dreaming']['charged_seconds'], before)
            self.assertTrue(self.maintenance.state()['active'])
        self.assertEqual(self.transport.released, [])

    async def test_same_instance_cancels_only_exact_known_owned_task(self):
        self.launch_record()
        self.transport.inspection = {'exists': True, 'owner_matches': True, 'expected_task_known': True, 'same_task': False}
        refused = await self.recovery.recover(allow_known_cancel=True)
        self.assertFalse(refused['clear_fence'])
        self.assertEqual(self.transport.cancels, 0)
        self.transport.inspection['same_task'] = True
        result = await self.recovery.recover(allow_known_cancel=True)
        self.assertTrue(result['clear_fence'])
        self.assertEqual(self.transport.cancels, 1)

    async def test_already_settled_lease_and_local_phase_can_clear(self):
        self.launch_record()
        self.maintenance.finish(self.slot, confirmed_stopped=True, outcome='completed')
        result = await self.recovery.recover()
        self.assertTrue(result['clear_fence'])
        self.assertEqual(self.transport.reconciled, [])
        self.assertTrue((await self.recovery.recover())['phase_only'])

    async def test_prepared_never_dispatched_turn_can_clear_only_when_idle(self):
        self.recovery.prepare(self.slot, self.prompt)
        self.transport.inspection = {'exists': True, 'owner_matches': True, 'running': True}
        self.assertFalse((await self.recovery.recover())['clear_fence'])
        self.transport.inspection = {'exists': False}
        self.assertTrue((await self.recovery.recover())['clear_fence'])

    async def test_unrelated_legacy_reservation_remains_blocked(self):
        self.maintenance.claim('dreaming', 'legacy-id', 'personal-hub-maintenance-legacy')
        result = await self.recovery.recover()
        self.assertFalse(result['clear_fence'])
        self.assertEqual(result['unrelated_active'][0]['id'], 'legacy-id')
        self.assertEqual(self.transport.cancels, 0)
        self.assertEqual(self.transport.reconciled, [])

    async def test_status_is_prompt_free_and_active_claim_cannot_be_cleared(self):
        self.launch_record()
        status = self.recovery.metadata()
        self.assertNotIn(self.prompt, str(status))
        self.assertNotIn('prompt', status['pending'][0])
        with self.assertRaises(ValueError):
            self.recovery.settled(self.slot)
        with self.assertRaises(ValueError):
            self.recovery.prepare('personal-hub-brain-another', 'Another prompt')

    async def test_claim_write_crash_can_rebind_exact_never_dispatched_slot(self):
        self.recovery.prepare(self.slot, self.prompt)
        self.maintenance.claim('dreaming', self.slot, self.slot)
        with self.assertRaises(ValueError):
            self.recovery.settled(self.slot)
        result = await BrainRecovery(Store(self.temp.name), self.transport).recover()
        self.assertTrue(result['clear_fence'])
        self.assertFalse(self.maintenance.state()['active'])
        self.assertEqual(self.transport.reconciled, [])
        self.assertEqual(self.transport.cancels, 0)

    async def test_restart_killed_worker_clears_only_with_known_cancel(self):
        # A dispatched, launched worker whose owned slot vanished across a gateway
        # restart: no native stop receipt can ever exist, so the ordinary restart
        # path must stay fenced, while the operator "Check interrupted work" path
        # (allow_known_cancel) settles the exact owned reservation and keeps charge.
        claim = self.launch_record()
        self.transport.inspection = {'exists': False}
        self.transport.receipt = None
        before = self.maintenance.state()['days']['dreaming']['charged_seconds']

        blocked = await BrainRecovery(Store(self.temp.name), self.transport).recover()
        self.assertFalse(blocked['clear_fence'])
        self.assertTrue(self.maintenance.state()['active'])
        self.assertEqual(self.maintenance.state()['days']['dreaming']['charged_seconds'], before)

        cleared = await BrainRecovery(Store(self.temp.name), self.transport).recover(allow_known_cancel=True)
        self.assertTrue(cleared['clear_fence'])
        self.assertEqual(cleared['recovered'], [self.slot])
        self.assertFalse(self.maintenance.state()['active'])
        self.assertEqual(self.transport.cancels, 0)
        self.assertIn((self.slot, self.prompt, claim['started']), self.transport.reconciled)
        self.assertNotIn(self.prompt, str(cleared))

    async def test_changed_durable_prompt_cannot_reconcile_a_turn(self):
        self.launch_record()
        with self.store.db() as db:
            turn = self.store._get(db, 'brain-turn', self.slot)
            turn['prompt'] = 'Different prompt without matching digest'
            self.store._put(db, 'brain-turn', turn)
        self.transport.receipt = self.receipt()
        result = await self.recovery.recover()
        self.assertFalse(result['clear_fence'])
        self.assertEqual(self.transport.reconciled, [])


if __name__ == '__main__':
    unittest.main()
