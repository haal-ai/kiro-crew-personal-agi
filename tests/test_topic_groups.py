import concurrent.futures
import copy
import tempfile
import unittest
from pathlib import Path

from backend.library import Library
from backend.store import Store
from backend.topic_groups import TopicGroups
from backend.topic_knowledge import TopicKnowledge


class TopicGroupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / 'account-a')
        self.library = Library(self.store)
        self.groups = TopicGroups(self.store)
        self.a = self.store.capture({'key': 'a', 'title': 'Shared evidence', 'text': 'Original A'})
        self.b = self.store.capture({'key': 'b', 'title': 'Second evidence', 'text': 'Original B'})
        self.one = self.library.save({'title': 'ACP', 'sources': [self.a['id']]})
        self.two = self.library.save({'title': 'Agent Commander', 'sources': [self.a['id'], self.b['id']]})

    def preview(self, mode='consolidate', ids=None):
        return self.groups.preview({'subject_ids': ids or [self.one['id'], self.two['id']],
                                    'title': 'Chosen combined topic', 'purpose': 'Compare the selected studies', 'mode': mode})

    def apply(self, preview):
        return self.groups.apply({'preview_id': preview['id'], 'rationale': 'Reviewed exact selected topics'})

    def undo(self, group):
        return self.groups.undo({'group_id': group['id'], 'rationale': 'Restore separate topic visibility'})

    def get(self, kind, id):
        with self.store.db() as db:
            return self.store._get(db, kind, id)

    def test_consolidation_deduplicates_sources_and_keeps_parents_and_origins(self):
        ref = {'key': 'original', 'title': 'Unread original', 'url': 'https://example.invalid/original'}
        for topic in (self.one, self.two):
            self.library.reference({'id': topic['id'], 'reference': ref})
        parents = [self.get('subject', t['id']) for t in (self.one, self.two)]
        preview = self.preview()
        self.assertTrue(preview['can_apply'])
        self.assertEqual(preview['counts'], {'sources': 2, 'references': 1, 'topics': 2})
        self.assertEqual(preview['characters'], len('Original AOriginal B'))
        self.assertEqual(preview['sources'][0]['topic_ids'], [self.one['id'], self.two['id']])
        self.assertEqual(len(preview['references'][0]['origins']), 2)
        result = self.apply(preview)
        self.assertEqual(result['topic']['sources'], [self.a['id'], self.b['id']])
        self.assertEqual(result['topic']['parent_topic_ids'], [self.one['id'], self.two['id']])
        self.assertEqual([self.get('subject', t['id']) for t in parents], parents)
        self.assertEqual(result['group']['references'], preview['references'])
        self.assertEqual(self.store.state()['runs'], [])
        self.assertEqual(TopicKnowledge(self.store).status({'subject_id': result['topic']['id']})['current_version'], 0)
        self.assertFalse(result['group']['can_undo'])

    def test_concurrent_apply_is_idempotent_and_survives_reopen(self):
        preview = self.preview('merge')
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.apply(preview), range(2)))
        self.assertEqual(results[0], results[1])
        reopened = TopicGroups(Store(self.store.path.parent))
        self.assertEqual(reopened.apply({'preview_id': preview['id'], 'rationale': 'Retry reviewed selection'}), results[0])
        with self.store.db() as db:
            self.assertEqual(len(self.store._list(db, 'subject')), 3)
            self.assertEqual(len(self.store._list(db, 'topic-group')), 1)

    def test_merge_undo_keeps_all_history_and_later_parent_and_combined_edits(self):
        run = self.store.start({'workflow': 'consolidate', 'subject_id': self.one['id'], 'sources': self.one['sources']})
        refs = run['sources']
        while run['status'] == 'running':
            run = self.store.complete_stage(run['id'], {'index': len(run['outputs']), 'result': {
                'text': f"Original conclusion [S:{self.a['id']}@1]", 'citations': refs}})
        knowledge = TopicKnowledge(self.store)
        draft = knowledge.propose({'subject_id': self.one['id'], 'run_id': run['id'], 'base_version': 0})['proposals'][0]
        before = knowledge.review({'subject_id': self.one['id'], 'proposal_id': draft['id'], 'base_version': 0,
                                   'action': 'approve', 'rationale': 'Explicit prior review'})['history']
        run_before = copy.deepcopy(self.store.run(run['id']))
        originals = self.store.state()['sources']
        result = self.apply(self.preview('merge'))
        group, combined = result['group'], result['topic']
        self.assertEqual(self.get('subject', self.one['id'])['merged_into'], combined['id'])
        # Parents remain available to the existing library; UI alone groups visibility.
        self.assertEqual(len(self.library.view()['subjects']), 3)
        self.library.save({**self.get('subject', self.one['id']), 'title': 'Parent edited later'})
        self.library.save({**combined, 'purpose': 'Combined topic edited later'})
        newrun = self.store.start({'workflow': 'consolidate', 'subject_id': combined['id'], 'sources': combined['sources']})
        undone = self.undo(group)
        self.assertEqual(undone['group']['status'], 'undone')
        self.assertFalse(undone['topic']['topic_group']['can_undo'])
        self.assertEqual(undone['topic']['purpose'], 'Combined topic edited later')
        self.assertNotIn('merged_into', self.get('subject', self.one['id']))
        self.assertEqual(self.get('subject', self.one['id'])['title'], 'Parent edited later')
        self.assertEqual(knowledge.status({'subject_id': self.one['id']})['history'], before)
        self.assertEqual(self.store.run(run['id']), run_before)
        self.assertEqual(self.store.run(newrun['id']), newrun)
        self.assertEqual(self.store.state()['sources'], originals)
        self.assertEqual(self.undo(group), undone)
        self.assertEqual(self.apply(self.get('topic-group-preview', group['preview_id'])), undone)

    def test_stale_preview_rejects_topic_source_revision_and_withdrawal_changes(self):
        preview = self.preview()
        self.library.save({**self.one, 'purpose': 'Changed after preview'})
        with self.assertRaises(ValueError): self.apply(preview)
        preview = self.preview()
        self.store.capture({'key': 'a', 'text': 'Corrected evidence'})
        with self.assertRaises(ValueError): self.apply(preview)
        preview = self.preview()
        self.store.withdraw(self.b['id'])
        with self.assertRaises(ValueError): self.apply(preview)
        with self.store.db() as db:
            self.assertEqual(self.store._list(db, 'topic-group'), [])

    def test_withdrawn_sources_disclosed_and_excluded_from_new_links(self):
        self.store.withdraw(self.b['id'])
        preview = self.preview('merge')
        self.assertTrue(preview['can_apply'])
        withdrawn = next(s for s in preview['sources'] if s['id'] == self.b['id'])
        self.assertTrue(withdrawn['withdrawn'])
        self.assertFalse(withdrawn['included'])
        self.assertTrue(any('excluded' in warning for warning in preview['warnings']))
        self.assertEqual(self.apply(preview)['topic']['sources'], [self.a['id']])
        self.assertIn(self.b['id'], self.get('subject', self.two['id'])['sources'])

    def test_reference_identity_collision_and_mixed_scope_are_blocked(self):
        for topic, url in ((self.one, 'https://example.invalid/a'), (self.two, 'https://example.invalid/b')):
            self.library.reference({'id': topic['id'], 'reference': {'key': 'same-key', 'url': url}})
        preview = self.preview()
        self.assertFalse(preview['can_apply'])
        self.assertTrue(any('collision' in reason for reason in preview['blockers']))
        with self.assertRaises(ValueError): self.apply(preview)
        self.library.save({**self.two, 'scope': 'project', 'project': 'Different project'})
        self.assertTrue(any('same scope and project' in reason for reason in self.preview()['blockers']))

    def test_same_scope_different_project_and_budget_bounds(self):
        self.library.save({**self.one, 'scope': 'project', 'project': 'One'})
        self.library.save({**self.two, 'scope': 'project', 'project': 'Two'})
        self.assertFalse(self.preview()['can_apply'])
        self.library.save({**self.one, 'scope': 'personal'})
        self.library.save({**self.two, 'scope': 'personal'})
        self.store.capture({'key': 'a', 'text': 'x' * 100001})
        self.assertFalse(self.preview()['can_apply'])
        self.assertTrue(self.preview('merge')['can_apply'])
        self.assertTrue(any('run budget' in w for w in self.preview('merge')['warnings']))

    def test_source_count_access_check_and_archived_topic_revalidate(self):
        extra = [self.store.capture({'key': 'extra' + str(i), 'text': 'small'})['id'] for i in range(19)]
        self.library.save({**self.two, 'sources': self.two['sources'] + extra})
        self.assertFalse(self.preview()['can_apply'])
        self.library.save(self.two)
        preview = self.preview()
        with self.store.db() as db:
            self.store._put(db, 'exploration-run', {'id': 'access-failure', 'created': '9999',
                'sources': [{'source_id': self.a['id'], 'status': 'inaccessible'}]})
        with self.assertRaises(ValueError): self.apply(preview)
        preview = self.preview('merge')
        with self.store.db() as db:
            self.store._put(db, 'maintenance-visibility', {'id': 'subject:' + self.one['id'], 'archived': True})
        with self.assertRaises(ValueError): self.apply(preview)

    def test_account_namespace_and_client_tampering_are_refused(self):
        preview = self.preview('merge')
        other = TopicGroups(Store(Path(self.temp.name) / 'account-b'))
        with self.assertRaises(ValueError): other.preview({'subject_ids': preview['subject_ids'], 'title': 'Foreign', 'mode': 'merge'})
        with self.assertRaises(ValueError): other.apply({'preview_id': preview['id'], 'rationale': 'Foreign'})
        with self.assertRaises(ValueError): self.groups.apply({'preview_id': preview['id'], 'rationale': 'Review', 'subject_ids': []})
        result = self.apply(preview)
        with self.assertRaises(ValueError): other.undo({'group_id': result['group']['id'], 'rationale': 'Foreign'})
        for ids in ([self.one['id']], [self.one['id']] * 2, [self.one['id']] * 6):
            with self.assertRaises(ValueError): self.preview(ids=ids)

    def test_undo_refuses_conflicting_markers_and_nested_grouping_atomically(self):
        first = self.apply(self.preview('merge'))
        with self.store.db() as db:
            parent = self.store._get(db, 'subject', self.two['id'])
            parent['merged_group_id'] = 'different-event'
            self.store._put(db, 'subject', parent)
        with self.assertRaises(ValueError): self.undo(first['group'])
        self.assertIn('merged_into', self.get('subject', self.one['id']))
        with self.store.db() as db:
            parent['merged_group_id'] = first['group']['id']
            self.store._put(db, 'subject', parent)
        third = self.library.save({'title': 'Third topic', 'sources': [self.a['id']]})
        second = self.apply(self.preview('merge', [first['topic']['id'], third['id']]))
        with self.assertRaises(ValueError): self.undo(first['group'])
        self.undo(second['group'])
        self.assertEqual(self.undo(first['group'])['group']['status'], 'undone')


if __name__ == '__main__':
    unittest.main()
