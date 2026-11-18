"""Regression from native identical-body text/markdown capture defect."""
import copy
import tempfile
import unittest

from backend.store import Store
from backend.library import Library


class CaptureIdempotenceDiagnosisTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name)
        self.library = Library(self.store)
        self.payload = dict(key='artifact:study', title='Study', kind='artifact',
                            text='Evidence for a bounded study.', subject='First subject',
                            url='/artifacts/study', slug='study', native_id='study',
                            artifact_version=1, source_timestamp='2026-10-28T14:55:45+00:00',
                            evidence_level='text_extracted')
        self.source = self.store.capture(self.payload)
        self.ref = {'id': self.source['id'], 'version': 1}
        self.first = self.library.save({'title': 'First subject', 'sources': [self.source['id']]})
        self.second = self.library.save({'title': 'Second subject', 'sources': [self.source['id']]})

    def normalized_capture(self):
        return self.store.capture({**self.payload, 'subject': 'Second subject',
                                   'media_type': 'markdown', 'native_source_uri': None})

    def test_observed_media_normalization_invalidates_existing_outputs(self):
        run = self.store.start({'workflow': 'consolidate', 'sources': [self.source['id']],
                                'subject_id': self.first['id']})
        run = self.store.complete_stage(run['id'], {'index': 0, 'result': {
            'text': 'Evidence [S:' + self.source['id'] + '@1]', 'citations': [self.ref],
            'proposals': [{'text': 'An open question', 'category': 'question', 'citations': [self.ref]}]}})
        outputs = copy.deepcopy(run['outputs'])
        relation = self.library.relate({'from': self.first['id'], 'to': self.second['id'],
                                        'reason': 'Shared cited material', 'citations': [self.ref]})
        # Preserve an already-created legacy revision and its invalidations.
        with self.store.db() as db:
            later = copy.deepcopy(self.source)
            later['versions'].append({**later['versions'][0], 'version': 2, 'media_type': 'markdown'})
            self.store._put(db, 'source', later)
            self.store._invalidate(db, later['id'], 'source corrected')
        reopened = Store(self.temp.name)
        self.assertEqual(len(later['versions']), 2)
        self.assertEqual(later['versions'][0], self.source['versions'][0])
        self.assertEqual(later['versions'][0]['hash'], later['versions'][1]['hash'])
        self.assertEqual(reopened.run(run['id'])['outputs'], outputs)
        self.assertEqual(reopened.run(run['id'])['invalidated'], 'source corrected')
        self.assertTrue(reopened.run(run['id'])['stale'])
        self.assertEqual(reopened.state()['proposals'][0]['state'], 'superseded')
        with self.assertRaisesRegex(ValueError, 'evidence changed'):
            self.library.review_relation(relation['id'], 'accept')
        edge = next(s for s in self.library.view()['subjects'] if s['id'] == self.first['id'])['relations'][0]
        self.assertEqual(edge['state'], 'needs_refresh')
        self.assertEqual(edge['review_state'], 'proposed')
        record = self.store.assess_equivalence({'id': later['id'], 'from_version': 1, 'to_version': 2})
        self.assertFalse(record['lifecycle_restored'])
        self.assertEqual(self.store.assess_equivalence({'id': later['id'], 'from_version': 1, 'to_version': 2}), record)
        self.assertTrue(self.store.run(run['id'])['stale'])
        self.assertEqual(self.store.state()['proposals'][0]['state'], 'superseded')
        self.assertEqual(self.library.review_relation(relation['id'], 'accept')['state'], 'accepted')
        self.assertEqual(self.store.run(run['id'])['outputs'], outputs)

    def test_desired_identical_native_anchor_and_text_do_not_create_revision(self):
        later = self.normalized_capture()
        self.assertEqual(len(later['versions']), 1)
        self.assertEqual(later, self.source)

    def test_competing_normalized_captures_are_idempotent(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.normalized_capture(), range(8)))
        self.assertTrue(all(len(s['versions']) == 1 for s in results))

    def test_equivalent_capture_keeps_existing_run_and_proposals_exact(self):
        run = self.store.start({'workflow': 'consolidate', 'sources': [self.source['id']]})
        self.store.complete_stage(run['id'], {'index': 0, 'result': {
            'text': 'Evidence [S:' + self.source['id'] + '@1]', 'citations': [self.ref],
            'proposals': [{'text': 'A hypothesis', 'category': 'hypothesis', 'citations': [self.ref]}]}})
        before = self.store.state()
        self.normalized_capture()
        self.assertEqual(self.store.state(), before)

    def test_audit_refuses_real_version_change_and_withdrawal_boundary(self):
        changed = self.store.capture({**self.payload, 'artifact_version': 2})
        with self.assertRaisesRegex(ValueError, 'anchors differ'):
            self.store.assess_equivalence({'id': changed['id'], 'from_version': 1, 'to_version': 2})
        self.store.withdraw(changed['id'])
        self.store.capture({**self.payload, 'artifact_version': 2, 'media_type': 'markdown'})
        with self.assertRaisesRegex(ValueError, 'Withdrawal boundary'):
            self.store.assess_equivalence({'id': changed['id'], 'from_version': 2, 'to_version': 3})

    def test_subject_only_relink_already_is_idempotent(self):
        later = self.store.capture({**self.payload, 'subject': 'Second subject'})
        self.assertEqual(later, self.source)
        self.assertEqual(len(later['versions']), 1)
        self.assertEqual(set(self.first['sources']), set(self.second['sources']))

    def test_real_text_native_version_and_anchor_changes_preserve_history(self):
        for change in ({'text': 'Corrected evidence.'}, {'artifact_version': 2},
                       {'native_id': 'different-native'}, {'url': '/artifacts/other'}):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as root:
                store = Store(root)
                first = store.capture(self.payload)
                second = store.capture({**self.payload, **change})
                self.assertEqual(len(second['versions']), 2)
                self.assertEqual(first['versions'][0], second['versions'][0])

    def test_withdrawn_source_never_becomes_active_by_equivalence_alone(self):
        self.store.withdraw(self.source['id'])
        self.assertEqual(self.store.search(''), [])
        with self.assertRaisesRegex(ValueError, 'active sources'):
            self.store.start({'workflow': 'consolidate', 'sources': [self.source['id']]})
        # Current explicit capture restores visibility and appends a revision;
        # equivalence must never erase this withdrawal/reactivation boundary.
        active = self.store.capture(self.payload)
        self.assertFalse(active['withdrawn'])
        self.assertEqual(len(active['versions']), 2)
        self.assertEqual(active['versions'][0], self.source['versions'][0])
