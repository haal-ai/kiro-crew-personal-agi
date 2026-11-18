import copy
from pathlib import Path
import tempfile
import unittest

from backend.brain import Brain
from backend.initiatives import Initiatives
from backend.store import Store


class InitiativeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name))
        self.service = Initiatives(self.store)
        self.brain = Brain(self.store)
        self.items = self.brain.capture({'items': [
            {'key': 'file:a', 'kind': 'file', 'text': 'Cache study',
             'origin': {'path': '/work/studies/cache/a.md'}},
            {'key': 'file:b', 'kind': 'file', 'text': 'Other study',
             'origin': {'path': '/work/studies/b.md'}},
            {'key': 'file:c', 'kind': 'file', 'text': 'Not in this folder',
             'origin': {'path': '/work/studies-other/c.md'}},
            {'key': 'artifact:cache', 'kind': 'artifact', 'text': 'Artifact study',
             'origin': {'artifact_slug': 'cache'}},
        ]})['items']
        with self.store.db() as db:
            self.store._put(db, 'brain-cluster', {
                'id': 'topic-cache', 'title': 'KV cache', 'source': 'topic-pages',
                'status': 'active', 'item_ids': [self.items[3]['id']]})

    def initiative(self, title='Local AI', **extra):
        return self.service.save({'title': title, 'why': 'Test private inference.', **extra})

    def folder(self, initiatives, **extra):
        return self.service.save_folder({
            'label': 'Studies', 'provider': 'local', 'locator': '/work/studies',
            'recursive': True, 'initiative_ids': [i['id'] for i in initiatives],
            'all_initiatives': False, **extra})

    def test_topics_and_folder_membership_are_independent_and_persist(self):
        one = self.initiative(topic_ids=['topic-cache'])
        two = self.initiative('Training', topic_ids=['topic-cache'])
        self.folder([one, two])
        view = Initiatives(Store(self.store.path.parent)).view()
        for row in view['initiatives']:
            self.assertEqual(row['folder_item_ids'], [self.items[0]['id'], self.items[1]['id']])
            self.assertEqual(row['topic_item_ids'], [self.items[3]['id']])
            self.assertEqual(row['topic_ids'], ['topic-cache'])
            self.assertEqual(row['item_count'], 3)
        # Folder matches never create topic links.
        three = self.initiative('Unclassified')
        self.folder([three], locator='/work/studies/cache')
        row = next(i for i in self.service.view()['initiatives'] if i['id'] == three['id'])
        self.assertEqual(row['topic_ids'], [])

    def test_status_separates_draft_purposes_saved_links_and_candidates(self):
        one = self.initiative(topic_ids=['topic-cache'])
        self.initiative('Unmapped')
        self.folder([one])
        with self.store.db() as db:
            self.store._put(db, 'initiative-mapping', {'id': 'pending', 'status': 'proposed'})
            self.store._put(db, 'initiative-mapping', {'id': 'rejected', 'status': 'rejected'})
        status = self.brain.state()['initiative_status']
        self.assertEqual(status, {'total': 2, 'draft': 2, 'topic_links': 1,
                                  'folder_links': 1, 'unmapped': 1, 'pending': 1})

    def test_subfolders_exact_folder_and_all_initiatives_are_distinct(self):
        one = self.initiative()
        self.folder([one], recursive=False)
        self.folder([], label='Shared cache', locator='/work/studies/cache', all_initiatives=True)
        two = self.initiative('Added later')
        rows = {r['id']: r for r in self.service.view()['initiatives']}
        self.assertEqual(set(rows[one['id']]['folder_item_ids']),
                         {self.items[0]['id'], self.items[1]['id']})
        self.assertEqual(rows[two['id']]['folder_item_ids'], [self.items[0]['id']])

    def test_artifact_and_url_folders_use_exact_component_boundaries(self):
        one = self.initiative()
        self.folder([one], provider='artifact', locator='cache')
        self.folder([one], provider='sharepoint',
                    locator='https://tenant.sharepoint.com/docs/Published%20Work/')
        extra = self.brain.capture({'items': [
            {'key': 'web:1', 'kind': 'file', 'text': 'Published',
             'url': 'https://tenant.sharepoint.com/docs/Published%20Work/a.html?web=1'},
            {'key': 'web:2', 'kind': 'file', 'text': 'Different folder',
             'url': 'https://tenant.sharepoint.com/docs/Published%20Work-other/a.html'},
            {'key': 'web:3', 'kind': 'file', 'text': 'Different host',
             'url': 'https://other.sharepoint.com/docs/Published%20Work/a.html'},
            {'key': 'web:4', 'kind': 'artifact', 'text': 'Imported document',
             'url': '/artifacts/imported',
             'origin': {'source_url': 'https://tenant.sharepoint.com/docs/Published%20Work/b.html'}},
        ]})['items']
        row = self.service.view()['initiatives'][0]
        self.assertEqual(set(row['folder_item_ids']), {self.items[3]['id'], extra[0]['id'], extra[3]['id']})

    def test_overlapping_folders_and_topics_do_not_duplicate_evidence(self):
        one = self.initiative(topic_ids=['topic-cache'])
        self.folder([one], locator='/work/studies')
        self.folder([one], locator='/work/studies/cache')
        self.folder([one], provider='artifact', locator='cache')
        row = self.service.view()['initiatives'][0]
        self.assertEqual(row['item_count'], 3)

    def test_stale_edits_fail_without_losing_saved_changes(self):
        one = self.initiative()
        updated = self.service.save({**one, 'why': 'Updated reason.'})
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.service.save({**one, 'why': 'Stale reason.'})
        self.assertEqual(self.service.view()['initiatives'][0]['why'], updated['why'])
        folder = self.folder([one])
        self.service.save_folder({**folder, 'label': 'Changed'})
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.service.save_folder({**folder, 'label': 'Lost change'})

    def test_archived_evidence_does_not_match_and_folder_edits_remove_old_membership(self):
        one = self.initiative()
        two = self.initiative('Other')
        folder = self.folder([one])
        self.brain.capture({'items': [{'key': 'file:a', 'kind': 'file', 'status': 'withdrawn'}]})
        view = self.service.view()
        self.assertEqual(next(i for i in view['initiatives'] if i['id'] == one['id'])['item_count'], 1)
        self.service.save_folder({**folder, 'initiative_ids': [two['id']]})
        rows = {i['id']: i for i in self.service.view()['initiatives']}
        self.assertEqual(rows[one['id']]['item_count'], 0)
        self.assertEqual(rows[two['id']]['folder_item_ids'], [self.items[1]['id']])

    def test_windows_folder_locations_match_without_host_filesystem_access(self):
        one = self.initiative()
        folder = self.folder([one], locator='C:\\Work', recursive=False)
        item = self.brain.capture({'items': [{'key': 'file:windows', 'kind': 'file',
            'text': 'Windows note', 'origin': {'path': 'c:\\work\\Note.md'}}]})['items'][0]
        self.assertEqual(self.service.view()['initiatives'][0]['folder_item_ids'], [item['id']])
        self.service.save_folder({**folder, 'locator': 'c:\\', 'recursive': True})
        self.assertIn(item['id'], self.service.view()['initiatives'][0]['folder_item_ids'])

    def test_missing_or_archived_topic_links_stay_visible_for_review(self):
        one = self.initiative(topic_ids=['topic-cache'])
        with self.store.db() as db:
            topic = self.store._get(db, 'brain-cluster', 'topic-cache')
            topic['status'] = 'archived'
            self.store._put(db, 'brain-cluster', topic)
        view = self.service.view()
        self.assertEqual(view['initiatives'][0]['unavailable_topic_ids'], ['topic-cache'])
        self.assertEqual(view['initiatives'][0]['topic_item_ids'], [])
        self.service.save({**one, 'why': 'Still keep this link for review.'})
        with self.assertRaises(ValueError):
            self.initiative('No invented topics', topic_ids=['made-up'])

    def test_validation_is_atomic_and_scopes_never_grant_capture_access(self):
        one = self.initiative()
        before = copy.deepcopy(self.brain.state())
        for patch in ({'why': ''}, {'topic_ids': ['unknown']}, {'topic_ids': 'bad'}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.service.save({'title': 'Invalid', 'why': 'Reason', **patch})
        for patch in ({'locator': 'relative/path'}, {'locator': '/work/../secret'},
                      {'recursive': 'false'}, {'initiative_ids': ['unknown']},
                      {'all_initiatives': True},
                      {'provider': 'sharepoint', 'locator': 'https://user:pass@host/docs'},
                      {'provider': 'sharepoint', 'locator': 'https://host/docs?id=other'},
                      {'provider': 'sharepoint', 'locator': 'https://host/docs/%2e%2e/secret'}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.folder([one], **patch)
        self.folder([one], locator='/not/read/or/scanned')
        self.assertEqual(self.brain.state()['config'], before['config'])
        self.assertEqual(self.brain.state()['items'], before['items'])

    def test_evidence_counts_separate_retained_records_from_topic_evidence(self):
        self.brain.capture({'items': [
            {'key': 'session:one', 'kind': 'session', 'text': 'A retained talk'},
            {'key': 'memory:one', 'kind': 'memory', 'text': 'Use bounded contexts',
             'origin': {'memory_kind': 'fact'}},
            {'key': 'memory:two', 'kind': 'memory', 'text': 'Past activity',
             'origin': {'memory_kind': 'episode'}},
        ]})
        counts = self.brain.state()['evidence_counts']
        self.assertEqual(counts['stored'], 7)
        self.assertEqual(counts['active'], 7)
        self.assertEqual(counts['in_topics'], 1)
        self.assertEqual(counts['eligible_for_topics'], 2)
        self.assertEqual(counts['eligible_not_in_topics'], 1)


if __name__ == '__main__':
    unittest.main()
