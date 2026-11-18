import copy
import tempfile
import unittest
from pathlib import Path

from backend.brain import Brain
from backend.store import Store
from backend.initiatives import matches


def location(ident, name):
    return {'folder_id': ident, 'lineage': [{'id': ident, 'name': name}]}


class ArtifactLocationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name))
        self.brain = Brain(self.store)
        self.item = self.brain.capture({'items': [
            {'key': 'artifact:study', 'title': 'Study', 'kind': 'artifact', 'revision': '1',
             'text': 'Measured inference results.', 'location': location('old', 'Studies')}
        ]})['items'][0]
        with self.store.db() as db:
            self.store._put(db, 'brain-cluster', {'id': 'topic', 'title': 'Inference',
                            'source': 'topic-pages', 'status': 'active', 'item_ids': [self.item['id']]})

    def test_move_keeps_content_versions_fingerprints_and_topic_membership(self):
        result = self.brain.capture({'locations': [
            {'key': 'artifact:study', 'revision': '1', 'location': location('new', 'Published')}
        ]})
        with self.store.read() as db:
            row = self.store._get(db, 'brain-item', self.item['id'])
            topic = self.store._get(db, 'brain-cluster', 'topic')
        self.assertEqual(row['fingerprint'], self.item['fingerprint'])
        self.assertEqual(len(row['versions']), 1)
        self.assertEqual(row['location'], location('new', 'Published'))
        self.assertEqual([r['location'] for r in row['location_history']],
                         [location('old', 'Studies'), location('new', 'Published')])
        self.assertEqual((topic['status'], topic['item_ids']), ('active', [self.item['id']]))
        self.assertEqual(result['locations_updated'], 1)
        self.assertEqual(self.brain.capture({'locations': [
            {'key': 'artifact:study', 'revision': '1', 'location': location('new', 'Published')}
        ]})['locations_updated'], 0)

    def test_stale_catalogue_cannot_move_a_newer_or_archived_snapshot(self):
        self.brain.capture({'items': [{'key': 'artifact:study', 'kind': 'artifact',
                           'text': 'New result', 'revision': '2'}]})
        result = self.brain.capture({'locations': [
            {'key': 'artifact:study', 'revision': '1', 'location': location('new', 'Published')}
        ]})
        self.assertEqual((result['locations_updated'], result['locations_skipped']), (0, 1))
        with self.store.read() as db:
            self.assertEqual(self.store._get(db, 'brain-item', self.item['id'])['location'], location('old', 'Studies'))

    def test_bad_lineage_is_rejected_before_any_metadata_write(self):
        bad = copy.deepcopy(location('new', 'Published'))
        bad['lineage'].append({'id': 'elsewhere', 'name': 'Wrong leaf'})
        with self.assertRaises(ValueError):
            self.brain.capture({'locations': [
                {'key': 'artifact:study', 'revision': '1', 'location': location('new', 'Published')},
                {'key': 'artifact:other', 'revision': '1', 'location': bad}
            ]})
        with self.store.read() as db:
            self.assertEqual(self.store._get(db, 'brain-item', self.item['id'])['location'], location('old', 'Studies'))

    def test_library_folder_membership_uses_stable_ids_and_current_ancestors(self):
        item = {'location': {'folder_id': 'child', 'lineage': [
            {'id': 'parent', 'name': 'Studies'}, {'id': 'child', 'name': 'Cache'}]}}
        scope = {'provider': 'artifact_library', 'locator': 'parent', 'recursive': True}
        self.assertTrue(matches(scope, item))
        self.assertFalse(matches({**scope, 'recursive': False}, item))
        self.assertFalse(matches({**scope, 'locator': 'parent-other'}, item))
        item['location'] = location('elsewhere', 'Published')
        self.assertFalse(matches(scope, item))
