import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from backend.store import Store
from backend.library import Library
from backend.maintenance import Maintenance


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name)
        self.now = datetime(2026, 10, 28, 1, tzinfo=timezone.utc)
        self.m = Maintenance(self.store, lambda: self.now)

    def claim(self, id='one', mode='dreaming', **kwargs):
        return self.m.claim(mode, id, 'personal-hub-' + id, **kwargs)

    def test_brain_pass_keeps_shared_daily_budget_and_legacy_step_limit(self):
        with self.assertRaises(ValueError):self.claim(seconds=120)
        with self.assertRaises(ValueError):self.m.claim_brain('one','personal-hub-other')
        key='personal-hub-brain-test'
        lease=self.m.claim_brain(key,key)
        self.assertEqual(lease['reserved_seconds'],120)
        self.assertEqual(self.claim('other')['reason'],'reconcile_active_slot')
        self.now+=timedelta(seconds=65)
        self.m.finish(key,confirmed_stopped=True)
        self.assertEqual(self.m.state()['days']['dreaming']['charged_seconds'],65)

    def stop(self, id='one', seconds=10):
        self.now += timedelta(seconds=seconds)
        return self.m.finish(id, confirmed_stopped=True)

    def test_defaults_and_isolated_store(self):
        self.assertEqual(self.m.settings()['cleaning']['budget_seconds'], 1800)
        self.claim(); self.stop()
        with tempfile.TemporaryDirectory() as other:
            self.assertEqual(Maintenance(Store(other)).state()['days']['dreaming']['charged_seconds'], 0)

    def test_competing_claims(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda i: self.claim(str(i)), range(8)))
        self.assertEqual(sum(r['dispatch'] for r in results), 1)
        self.assertEqual(self.m.state()['days']['dreaming']['charged_seconds'], 60)

    def test_restart_idempotence_and_ambiguous_launch(self):
        self.claim()
        self.m = Maintenance(Store(self.tmp.name), lambda: self.now)
        self.assertFalse(self.claim()['dispatch'])
        self.now += timedelta(hours=1)
        self.assertEqual(self.claim('two')['reason'], 'reconcile_active_slot')
        with self.assertRaises(ValueError): self.m.finish('one')
        self.m.finish('one', confirmed_stopped=True)
        self.assertEqual(self.claim('three')['reason'], 'exhausted')

    def test_partial_resume_modes_and_exhaustion(self):
        self.m.settings({'dreaming': {'budget_seconds': 30}})
        self.assertEqual(self.claim()['reserved_seconds'], 30)
        self.stop(seconds=12)
        self.assertEqual(self.claim('two')['reserved_seconds'], 18)
        self.stop('two', 18)
        self.assertEqual(self.claim('three')['reason'], 'exhausted')
        self.assertTrue(self.claim('clean', mode='cleaning')['dispatch'])
        self.assertEqual(self.m.state()['days']['dreaming']['charged_seconds'], 30)

    def test_midnight_clipping_and_next_day(self):
        self.now = datetime(2026, 10, 28, 22, 59, 50, tzinfo=timezone.utc)
        lease = self.claim()
        self.assertEqual(lease['reserved_seconds'], 10)
        self.stop(seconds=10)
        self.assertTrue(self.claim('next')['dispatch'])
        self.assertIn('2026-10-29', self.m.state()['days']['dreaming']['id'])

    def test_dst_fold_single_scheduled_run(self):
        self.now = datetime(2026, 10, 25, 0, 5, tzinfo=timezone.utc)
        self.assertTrue(self.claim(scheduled=True, run_id='daily-a')['dispatch'])
        self.stop()
        self.now = datetime(2026, 10, 25, 1, 5, tzinfo=timezone.utc)
        self.assertEqual(self.claim('fold', scheduled=True, run_id='daily-b')['reason'], 'scheduled_day_already_claimed')
        self.assertTrue(self.claim('resume', scheduled=True, run_id='daily-a')['dispatch'])

    def test_dst_spring_forward_and_zone(self):
        self.now = datetime(2026, 3, 29, 0, 59, tzinfo=timezone.utc)
        self.assertEqual(self.claim(scheduled=True, run_id='spring')['reason'], 'before_start')
        self.now += timedelta(minutes=2)
        self.assertTrue(self.claim(scheduled=True, run_id='spring')['dispatch'])
        with self.assertRaises(ValueError): self.m.settings({'zone': 'UTC'})

    def test_disabled_and_clock_rollback(self):
        self.m.settings({'dreaming': {'enabled': False}})
        self.assertEqual(self.claim()['reason'], 'disabled')
        self.m.settings({'dreaming': {'enabled': True}})
        self.claim(); self.now -= timedelta(seconds=30)
        self.assertEqual(self.m.finish('one', confirmed_stopped=True)['charged_seconds'], 60)

    def test_cleanup_protection_restore_and_source_immutability(self):
        source = self.store.capture({'text': 'Original evidence'})
        subject = Library(self.store).save({'title': 'Topic', 'sources': [source['id']]})
        evidence = {'reason': 'measured_low_use', 'measurement': {'window_start': '2026-09-01', 'window_end': '2026-10-01', 'uses': 0, 'source': 'app read counters'}}
        with self.store.db() as db:
            before = self.store._get(db, 'source', source['id'])
        with self.assertRaises(ValueError): self.m.archive('source', source['id'], evidence)
        self.assertFalse(self.m.candidate('subject', subject['id'])['eligible'])
        self.m.archive('subject', subject['id'], evidence, action='tombstone')
        self.assertFalse(self.m.discovery(False)['items'])
        self.assertTrue(self.m.discovery()['items'][0]['archived'])
        self.m = Maintenance(Store(self.tmp.name), lambda: self.now)
        self.m.restore('subject', subject['id'])
        self.assertEqual(len(self.m.discovery()['history']), 2)
        self.assertFalse(self.m.discovery()['items'][0]['archived'])
        with self.store.db() as db:
            self.assertEqual(self.store._get(db, 'source', source['id']), before)
            self.assertEqual(self.store._get(db, 'subject', subject['id']), subject)

    def test_live_reference_and_adopted_understanding_protected(self):
        with self.store.db() as db:
            self.store._put(db, 'proposal', {'id': 'p', 'state': 'superseded'})
            self.store._put(db, 'proposal', {'id': 'replacement', 'state': 'proposed'})
            self.store._put(db, 'relation', {'id': 'edge', 'citations': [{'id': 'p'}]})
            self.store._put(db, 'run', {'id': 'adopted', 'decision': 'approved', 'stale': False})
        evidence = {'reason': 'superseded', 'replacement_id': 'replacement'}
        self.assertEqual(self.m.candidate('proposal', 'p', evidence)['protection'], 'live citation/reference')
        with self.assertRaises(ValueError): self.m.archive('proposal', 'p', evidence)
        self.assertFalse(self.m.candidate('run', 'adopted', {'reason': 'expired_status', 'expired': True, 'verified_at': 'today', 'verification': 'checked'})['eligible'])

    def test_plan_caps(self):
        source = self.store.capture({'text': 'Evidence'})
        subject = Library(self.store).save({'title': 'Topic', 'sources': [source['id']]})
        plan = self.m.dreaming_plan([subject['id']], web=True)
        self.assertEqual(plan['sources'], [source['id']])
        self.assertFalse(plan['dispatch'])
        with self.assertRaises(ValueError): self.m.dreaming_plan([])

    def test_native_stop_evidence_corrects_old_shutdown_downtime_only_once(self):
        self.claim('first', seconds=60); self.stop('first', seconds=19)
        began = self.now
        self.claim('resume', seconds=10)
        self.now += timedelta(hours=1)
        self.m.finish('resume', confirmed_stopped=True, outcome='stopped')
        self.assertEqual(self.m.state()['days']['dreaming']['charged_seconds'], 3619)
        receipt = {'confirmed': True, 'source': 'native_stop_event', 'event_id': 'host-soft-stop',
                   'stopped_at': (began + timedelta(seconds=.211)).isoformat()}
        corrected = self.m.reconcile_finish('resume', receipt)
        self.assertEqual(corrected['charged_seconds'], 1)
        self.assertEqual(self.m.state()['days']['dreaming']['charged_seconds'], 20)
        self.m.reconcile_finish('resume', receipt)
        self.assertEqual(self.m.state()['days']['dreaming']['charged_seconds'], 20)
        with self.store.db() as db:
            audit = self.store._list(db, 'maintenance-reconciliation')
            self.assertEqual(len(audit), 1)
            self.assertEqual(audit[0]['previous_charge'], 3600)
            self.assertEqual(audit[0]['verified_charge'], 1)

    def test_01_dreaming_acceptance_persisted_cited_proposal_and_budget(self):
        source = self.store.capture({'text': 'Both topics depend on the same verified requirement.'})
        library = Library(self.store)
        a = library.save({'title': 'Requirement', 'sources': [source['id']]})
        b = library.save({'title': 'Implementation', 'sources': [source['id']]})
        self.m.settings({'dreaming': {'budget_seconds': 12}})
        lease = self.claim(seconds=12)
        self.assertEqual(lease['deadline'], (self.now + timedelta(seconds=12)).isoformat())
        self.assertFalse(self.claim()['dispatch'])
        # Deterministic component substitute for a returned native model proposal.
        # This does not claim a model turn or cancellation was tested.
        relation = library.relate({'from': a['id'], 'to': b['id'],
                                  'reason': 'Shared requirement evidence; proposed link for human review',
                                  'citations': [{'id': source['id'], 'version': 1}]})
        self.stop(seconds=5)
        self.m = Maintenance(Store(self.tmp.name), lambda: self.now)
        self.assertEqual(self.m.state()['days']['dreaming']['remaining_seconds'], 7)
        with self.store.db() as db:
            saved = self.store._get(db, 'relation', relation['id'])
        self.assertEqual(saved['state'], 'proposed')
        self.assertEqual(saved['citations'], [{'id': source['id'], 'version': 1}])
        resumed = self.claim('resume', seconds=12)
        self.assertEqual(resumed['reserved_seconds'], 7)
        self.stop('resume', seconds=7)
        self.assertEqual(self.claim('exhausted')['reason'], 'exhausted')
        self.assertEqual(self.m.state()['days']['cleaning']['charged_seconds'], 0)

    def test_repeated_archive_restore_preserves_four_unique_audit_events(self):
        source=self.store.capture({'text':'Original native evidence snapshot; never modify.'})
        library=Library(self.store)
        a=library.save({'title':'A','sources':[source['id']]})
        b=library.save({'title':'B','sources':[source['id']]})
        data={'from':a['id'],'to':b['id'],'reason':'Same cited dependency',
              'citations':[{'id':source['id'],'version':1}]}
        target=library.relate(data);retained=library.relate(data)
        evidence={'reason':'duplicate_unreferenced','duplicate_id':retained['id'],
                  'comparison':'Exact same app-owned relation endpoints and citation'}
        with self.store.db() as db:
            originals=list(db.execute("SELECT kind,id,body FROM records WHERE kind IN ('source','subject','relation','run','proposal') ORDER BY kind,id"))
            originals=[tuple(r) for r in originals]
        earlier={};event_ids=[]
        for _ in range(2):
            overlay=self.m.archive('relation',target['id'],evidence)
            archive_id=overlay['event_id'];event_ids.append(archive_id)
            self.assertNotEqual(archive_id,target['id'])
            self.assertEqual(overlay['item_id'],target['id'])
            self.m=Maintenance(Store(self.tmp.name),lambda:self.now)
            restored=self.m.restore('relation',target['id'])
            event_ids.append(restored['event_id'])
            self.assertFalse(restored['archived'])
            with self.store.db() as db:
                events={r['id']:r['body'] for r in db.execute("SELECT id,body FROM records WHERE kind='maintenance-history'")}
                for id,body in earlier.items():self.assertEqual(events[id],body)
                archive=json.loads(events[archive_id]);undo=json.loads(events[restored['event_id']])
                self.assertEqual(archive['item_id'],target['id'])
                self.assertEqual(archive['target'],'relation:'+target['id'])
                self.assertEqual(undo['undoes'],archive_id)
                self.assertEqual(undo['target'],archive['target'])
                self.assertEqual([tuple(r) for r in db.execute("SELECT kind,id,body FROM records WHERE kind IN ('source','subject','relation','run','proposal') ORDER BY kind,id")],originals)
            earlier=events
        self.assertEqual(len(event_ids),4)
        self.assertEqual(len(set(event_ids)),4)
        self.assertEqual(len(self.m.discovery()['history']),4)
        self.assertEqual(self.store.state()['sources'],[source])

    def test_02_cleaning_acceptance_preview_selected_archive_restore_originals(self):
        source = self.store.capture({'text': 'Keep this original source exactly as captured.'})
        library = Library(self.store)
        a = library.save({'title': 'Topic A', 'sources': [source['id']]})
        b = library.save({'title': 'Topic B', 'sources': [source['id']]})
        data = {'from': a['id'], 'to': b['id'], 'reason': 'Same cited dependency',
                'citations': [{'id': source['id'], 'version': 1}]}
        selected = library.relate(data); retained = library.relate(data)
        with self.store.db() as db:
            originals = {kind: self.store._list(db, kind) for kind in ('source', 'subject', 'relation')}
        evidence = {'reason': 'duplicate_unreferenced', 'duplicate_id': retained['id'],
                    'comparison': 'Same endpoints, reason and source revision, checked against both records'}
        preview = self.m.candidate('relation', selected['id'], evidence)
        self.assertTrue(preview['eligible'])
        self.assertEqual(self.m.discovery()['history'], [])
        self.m.archive('relation', selected['id'], evidence)
        archived = self.m.discovery()['items']
        self.assertEqual([r['record']['id'] for r in archived if r['archived']], [selected['id']])
        self.m = Maintenance(Store(self.tmp.name), lambda: self.now)
        self.m.restore('relation', selected['id'])
        self.assertFalse(any(r['archived'] for r in self.m.discovery()['items']))
        self.assertEqual({r['action'] for r in self.m.discovery()['history']}, {'archive', 'restore'})
        with self.store.db() as db:
            self.assertEqual({kind: self.store._list(db, kind) for kind in originals}, originals)


if __name__ == '__main__': unittest.main()
