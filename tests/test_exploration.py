import copy
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from backend.store import Store
from backend.library import Library
from backend.exploration import Exploration

class ExplorationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(self.tmp.name);self.lib=Library(self.store)
        self.source=self.store.capture({'key':'a','text':'Original evidence','title':'Original'})
        self.subject=self.lib.save({'title':'Study','sources':[self.source['id']]})
        self.other=self.lib.save({'title':'Related study','sources':[self.source['id']]})
        self.time=datetime(2026,10,28,tzinfo=timezone.utc)
        self.e=Exploration(self.store,clock=lambda:self.time)
    def action(self,op,**data):return self.e.action({'subject_id':self.subject['id'],'operation':op,**data})
    def configure(self,**settings):return self.action('configure',settings=settings)
    def start(self):return self.action('start')['run']
    def ref(self,key='a',**extra):return {'key':key,'source_id':self.source['id'],'version':1,'status':'present','fingerprint':'v1','linked_change':'unchanged',**extra}

    def test_source_cap_is_persisted_and_duplicate_anchors_do_not_charge_twice(self):
        self.configure(max_sources=2);r=self.start()
        self.action('observe',id=r['id'],references=[self.ref(),self.ref()])
        self.assertEqual(len(self.action('view')['runs'][0]['sources']),1)
        with self.assertRaisesRegex(ValueError,'Source cap'):
            self.action('observe',id=r['id'],references=[self.ref('b'),self.ref('c')])
        self.assertEqual(len(self.action('view')['runs'][0]['sources']),1)

    def test_reservation_idempotency_native_stage_cap_and_resume_survive_reopen(self):
        self.configure(max_steps=1);r=self.start()
        first=self.action('reserve',id=r['id'],operation_id='same')
        self.assertTrue(first['dispatch'])
        again=self.action('reserve',id=r['id'],operation_id='same')
        self.assertFalse(again['dispatch']);self.assertEqual(again['run']['steps_used'],1)
        self.action('stop',id=r['id'])
        self.e=Exploration(Store(self.tmp.name),clock=lambda:self.time)
        with self.assertRaisesRegex(ValueError,'existing native'):
            self.action('resume',id=r['id'])
        self.action('settle',id=r['id'],slot=first['slot'],native_idle=True)
        with self.assertRaisesRegex(ValueError,'budget exhausted'):self.action('resume',id=r['id'])
        self.configure(max_steps=10)
        with self.assertRaisesRegex(ValueError,'budget exhausted'):self.action('resume',id=r['id'])

    def test_elapsed_limit_and_stop_resume_do_not_reset_cap(self):
        self.configure(max_seconds=10,max_steps=2);r=self.start()
        self.time+=timedelta(seconds=4);self.action('stop',id=r['id'])
        self.time+=timedelta(hours=1)
        resumed=self.action('resume',id=r['id'])['run'];self.assertEqual(resumed['elapsed_seconds'],4)
        self.time+=timedelta(seconds=7)
        v=self.action('view')['runs'][0];self.assertEqual(v['stop_reason'],'elapsed_time_limit')
        self.assertEqual(self.action('checkpoint',id=r['id'])['run']['stop_reason'],'elapsed_time_limit')
        with self.assertRaises(ValueError):self.action('reserve',id=r['id'],operation_id='late')

    def test_missing_and_inaccessible_are_distinct_and_not_truth_verdicts(self):
        r=self.start();self.action('observe',id=r['id'],references=[self.ref(status='inaccessible')])
        d=self.action('view')['runs'][0]['diff'][0]
        self.assertEqual(d['change'],'inaccessible');self.assertFalse(d['truth_verified'])
        self.action('observe',id=r['id'],references=[self.ref(status='missing')])
        self.assertEqual(self.action('view')['runs'][0]['diff'][0]['change'],'missing')

    def test_unconfirmed_native_stop_retains_pending_identity_and_elapsed_overrun(self):
        self.configure(max_seconds=5);r=self.start()
        launch=self.action('reserve',id=r['id'],operation_id='pending')
        self.time+=timedelta(seconds=2);self.action('stop',id=r['id'])
        self.time+=timedelta(seconds=5)
        pending=self.action('checkpoint',id=r['id'])['run']
        self.assertEqual(pending['pending_slot'],launch['slot']);self.assertEqual(pending['elapsed_seconds'],7)
        self.assertEqual(pending['stop_reason'],'elapsed_time_limit')
        with self.assertRaises(ValueError):self.action('resume',id=r['id'])
        with self.assertRaises(ValueError):self.action('settle',id=r['id'],slot=launch['slot'],native_idle=False)

    def test_relation_archive_undo_and_checks_preserve_originals(self):
        relation=self.lib.relate({'from':self.subject['id'],'to':self.other['id'],'reason':'Shared evidence','relation_type':'supports','citations':[{'id':self.source['id'],'version':1}]})
        before=copy.deepcopy(self.store.state()['sources'])
        self.e.edge({'subject_id':self.subject['id'],'id':relation['id'],'reason':'Explicitly retire this unsupported association'})
        self.assertFalse(self.lib.view()['subjects'][0]['relations'])
        self.e.edge({'subject_id':self.subject['id'],'id':relation['id'],'undo':True})
        restored=self.lib.view()['subjects'][0]['relations'][0]
        self.assertEqual(restored['relation_type'],'supports');self.assertEqual(restored['reason'],'Shared evidence')
        self.assertEqual(self.store.state()['sources'],before)
        r=self.start();self.action('observe',id=r['id'],references=[self.ref(linked_change='changed',fingerprint='v2')])
        self.assertEqual(self.lib.view()['subjects'][0]['relations'][0]['state'],'needs_refresh')
        self.assertEqual(self.store.state()['sources'],before)

    def test_tracking_is_opt_in_no_native_schedule_or_fake_spend_cap(self):
        default=self.action('view')['config'];self.assertFalse(default['track']);self.assertFalse(default['schedule_active'])
        tracked=self.configure(track=True,interval_days=3)['config']
        self.assertTrue(tracked['track']);self.assertFalse(tracked['schedule_active']);self.assertIsNone(tracked['cost_estimate']);self.assertFalse(tracked['hard_spend_cap'])
        subject=next(s for s in self.lib.view()['subjects'] if s['id']==self.subject['id'])
        self.assertTrue(any(c['kind']=='tracked_review' for c in subject['revisit']))
        with self.assertRaises(ValueError):self.configure(max_sources=0)
