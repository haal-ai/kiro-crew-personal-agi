import tempfile
import unittest
from types import SimpleNamespace
from backend.store import Store
from backend.maintenance import Maintenance
from backend.schedule_status import schedule_status

class ScheduleStatusTests(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.store=Store(self.tmp.name)
 def test_defaults_are_desired_not_fabricated_jobs_or_due_times(self):
    s=schedule_status(self.store,SimpleNamespace(cron=None))
    self.assertFalse(s['activation_supported']);self.assertIn('app_owned_cron_caller',s['activation_blocker'])
    self.assertEqual(s['timezone'],'Europe/Paris')
    self.assertEqual([m['desired_local_start'] for m in s['modes']],['02:00','02:30'])
    for m in s['modes']:
        self.assertEqual(m['daily_budget_seconds'],1800);self.assertIsNone(m['native_job_id']);self.assertIsNone(m['next_due_utc']);self.assertIsNone(m['next_due_local']);self.assertFalse(m['native_enabled'])
    self.assertFalse(s['jobs_created_by_status_read'])
 def test_separate_budget_settings_and_actual_ledger_values(self):
    m=Maintenance(self.store);m.settings({'dreaming':{'budget_seconds':90,'start':'03:15'},'cleaning':{'enabled':False}})
    m.claim('dreaming','status-read-only-claim','personal-hub-status-fixture',seconds=20)
    s=schedule_status(self.store);d,c=s['modes']
    self.assertEqual(d['daily_budget_seconds'],90);self.assertEqual(d['used_seconds'],20);self.assertEqual(d['remaining_seconds'],70)
    self.assertEqual(c['used_seconds'],0);self.assertFalse(c['enabled_preference']);self.assertEqual(d['desired_local_start'],'03:15')
    self.assertEqual(d['active_reservations'],['status-read-only-claim'])
 def test_native_lookup_failure_never_becomes_success_or_synthetic_schedule(self):
    class Refused:
        def list_jobs(self):raise PermissionError('native access refused')
    s=schedule_status(self.store,SimpleNamespace(cron=Refused()))
    self.assertEqual(s['modes'][0]['native_lookup'],'native_job_lookup_unavailable');self.assertIsNone(s['modes'][0]['native_job_id'])
