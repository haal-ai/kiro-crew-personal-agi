import concurrent.futures
import copy
import tempfile
import unittest
from pathlib import Path

from backend.library import Library
from backend.store import Store
from backend.topic_knowledge import TopicKnowledge


class TopicKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / 'account-a')
        self.library = Library(self.store)
        self.source = self.store.capture({'key': 'study', 'title': 'Original study',
                                          'text': 'Source assertion', 'url': 'https://example.invalid/study'})
        self.subject = self.library.save({'title': 'Topic', 'sources': [self.source['id']]})
        self.knowledge = TopicKnowledge(self.store)

    def finish(self, subject=None, workflow='consolidate', text='Conclusion'):
        subject = subject or self.subject
        run = self.store.start({'workflow': workflow, 'subject_id': subject['id'], 'sources': subject['sources']})
        refs = run['sources']
        while run['status'] == 'running':
            citation = f"[S:{refs[0]['id']}@{refs[0]['version']}]"
            run = self.store.complete_stage(run['id'], {'index': len(run['outputs']), 'result': {
                'text': text + ' ' + citation, 'citations': refs,
                'proposals': [{'text': 'Resolve conflicting accounts', 'category': 'conflict', 'citations': refs},
                              {'text': 'What remains unknown?', 'category': 'question', 'citations': refs}]}})
        return run

    def propose(self, run, base=0, subject=None):
        subject = subject or self.subject
        return self.knowledge.propose({'subject_id': subject['id'], 'run_id': run['id'], 'base_version': base})

    def review(self, proposal, base=0, action='approve', subject=None):
        return self.knowledge.review({'subject_id': (subject or self.subject)['id'], 'proposal_id': proposal['id'],
                                      'base_version': base, 'action': action, 'rationale': 'Reviewed original evidence'})

    def test_read_original_is_not_relisted_as_unread_reference(self):
        self.library.reference({'id': self.subject['id'], 'reference': {
            'key': 'session:original', 'title': 'Original conversation',
            'url': '/chat?sid=original', 'sourceType': 'session_reference'}})
        captured = self.store.capture({'key': 'topic-read:original', 'title': 'Original conversation',
            'kind': 'conversation_excerpt', 'text': 'Bounded captured text',
            'native_source_uri': 'session:original', 'url': '/chat?sid=original',
            'evidence_level': 'bounded_text_excerpt_partial_not_full_document'})
        subject = self.library.save({**self.subject, 'sources': [captured['id']]})
        draft = self.propose(self.finish(subject=subject), subject=subject)['proposals'][0]
        self.assertEqual(len(draft['documents']), 1)
        self.assertEqual(draft['documents'][0]['evidence_level'], 'bounded_text_excerpt_partial_not_full_document')
        self.assertEqual(draft['documents'][0]['action'], 'retain')

    def test_versions_persist_and_prior_snapshots_and_drafts_remain_immutable(self):
        first = self.finish(text='Version one')
        status = self.propose(first)
        self.assertIsNone(status['current'])
        self.assertEqual(self.store.run(first['id'])['decision'], 'proposed')
        draft = copy.deepcopy(status['proposals'][0])
        status = self.review(draft)
        version_one = copy.deepcopy(status['current'])
        self.assertEqual(status['current_version'], 1)
        self.assertEqual(self.store.run(first['id'])['decision'], 'approved')
        self.assertTrue(all(p['state'] == 'approved' for p in self.store.state()['proposals']))
        self.store.capture({'key': 'study', 'title': 'Corrected study', 'text': 'New evidence'})
        stale = self.knowledge.status({'subject_id': self.subject['id']})
        self.assertTrue(stale['needs_refresh'])
        self.assertEqual(stale['current'], version_one)
        second = self.finish(text='Version two')
        proposed = self.propose(second, 1)
        second_draft = next(p for p in proposed['proposals'] if p['run_id'] == second['id'])
        status = self.review(second_draft, 1)
        reopened = TopicKnowledge(Store(self.store.path.parent)).status({'subject_id': self.subject['id']})
        self.assertEqual(reopened, status)
        self.assertEqual(reopened['current_version'], 2)
        self.assertFalse(reopened['needs_refresh'])
        self.assertEqual(reopened['history'][0], version_one)
        self.assertEqual([v['version'] for v in reopened['history']], [1, 2])
        with self.store.db() as db:
            stored_draft = self.store._get(db, 'topic-knowledge-proposal', draft['id'])
            self.assertEqual(stored_draft['text'], draft['text'])
            self.assertEqual(stored_draft['source_manifest'], draft['source_manifest'])
            self.assertNotIn('state', stored_draft)
            original = self.store._get(db, 'source', self.source['id'])
        self.assertEqual(original['versions'][0]['text'], 'Source assertion')

    def test_library_summary_tracks_draft_approval_and_stale_snapshot_after_reopen(self):
        def summary():
            library = Library(Store(self.store.path.parent))
            return next(s for s in library.view()['subjects'] if s['id'] == self.subject['id'])['knowledge_summary']

        self.assertEqual(summary(), {'current_version': 0, 'proposal_count': 0, 'needs_refresh': False})
        draft = self.propose(self.finish())['proposals'][0]
        self.assertEqual(summary(), {'current_version': 0, 'proposal_count': 1, 'needs_refresh': False})
        self.review(draft)
        self.assertEqual(summary(), {'current_version': 1, 'proposal_count': 0, 'needs_refresh': False})
        self.store.capture({'key': 'study', 'title': 'Corrected study', 'text': 'Changed source evidence'})
        self.assertEqual(summary(), {'current_version': 1, 'proposal_count': 0, 'needs_refresh': True})

    def test_fresh_remaining_inputs_can_replace_knowledge_after_withdrawal(self):
        extra = self.store.capture({'key': 'remaining', 'title': 'Remaining active evidence', 'text': 'Still current'})
        self.subject = self.library.save({**self.subject, 'sources': [self.source['id'], extra['id']]})
        first = self.review(self.propose(self.finish())['proposals'][0])
        original = copy.deepcopy(first['current'])
        self.store.withdraw(self.source['id'])
        stale = self.knowledge.status({'subject_id': self.subject['id']})
        self.assertTrue(stale['needs_refresh'])
        self.assertEqual(stale['history'], [original])
        # Keep withdrawn inventory linked for historical coverage, but supply
        # only active source text to the replacement consolidation.
        fresh_run = self.finish(subject={**self.subject, 'sources': [extra['id']]}, text='Updated understanding')
        status = self.propose(fresh_run, 1)
        draft = next(p for p in status['proposals'] if p['run_id'] == fresh_run['id'])
        self.assertFalse(draft['needs_refresh'])
        self.assertEqual(draft['citations'], [{'id': extra['id'], 'version': 1}])
        withdrawn = next(d for d in draft['documents'] if d['id'] == self.source['id'])
        self.assertFalse(withdrawn['selected'])
        self.assertEqual(withdrawn['assessment'], 'unassessed')
        self.assertTrue(any(g.get('document_id') == self.source['id'] for g in draft['gaps']))
        approved = self.review(draft, 1)
        self.assertEqual(approved['current_version'], 2)
        self.assertFalse(approved['needs_refresh'])
        self.assertEqual(approved['history'][0], original)
        self.assertTrue(self.store.run(original['run_id'])['stale'])
        self.assertEqual(approved['current']['citations'], [{'id': extra['id'], 'version': 1}])
        self.assertEqual(TopicKnowledge(Store(self.store.path.parent)).status({'subject_id': self.subject['id']}), approved)

    def test_idempotent_proposal_and_concurrent_approval_uses_one_version(self):
        run = self.finish()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(lambda _: self.propose(run), range(2)))
        self.assertEqual(statuses[0], statuses[1])
        proposal = statuses[0]['proposals'][0]

        def approve(_):
            try:
                return self.review(proposal)['current_version']
            except ValueError as exc:
                return str(exc)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(approve, range(2)))
        self.assertEqual(outcomes.count(1), 1)
        self.assertEqual(len(self.knowledge.status({'subject_id': self.subject['id']})['history']), 1)
        self.assertEqual(len(self.propose(run)['proposals']), 1)
        self.assertEqual(self.propose(run)['current_version'], 1)
        with self.assertRaises(ValueError): self.review(proposal, 1)

    def test_rejection_is_durable_and_does_not_approve_run_or_replace_current(self):
        initial = self.review(self.propose(self.finish())['proposals'][0])['current']
        run = self.finish(text='Rejected revision')
        draft = next(p for p in self.propose(run, 1)['proposals'] if p['run_id'] == run['id'])
        status = self.review(draft, 1, 'reject')
        self.assertEqual(status['current'], initial)
        self.assertEqual(status['current_version'], 1)
        rejected = next(p for p in status['proposals'] if p['id'] == draft['id'])
        self.assertEqual(rejected['status'], 'rejected')
        self.assertEqual(self.store.run(run['id'])['decision'], 'proposed')
        self.assertEqual(TopicKnowledge(Store(self.store.path.parent)).status({'subject_id': self.subject['id']}), status)
        with self.assertRaises(ValueError): self.review(draft, 1)

    def test_foreign_incomplete_wrong_workflow_imported_and_stale_runs_refused(self):
        other = self.library.save({'title': 'Other', 'sources': [self.source['id']]})
        foreign = self.finish(subject=other)
        with self.assertRaises(ValueError): self.propose(foreign)
        incomplete = self.store.start({'workflow': 'consolidate', 'subject_id': self.subject['id'], 'sources': self.subject['sources']})
        with self.assertRaises(ValueError): self.propose(incomplete)
        with self.assertRaises(ValueError): self.propose(self.finish(workflow='briefing'))
        imported = self.finish()
        with self.store.db() as db:
            imported['portable_import'] = True
            self.store._put(db, 'run', imported)
        with self.assertRaises(ValueError): self.propose(imported)
        stale = self.finish()
        self.store.capture({'key': 'study', 'text': 'Changed evidence'})
        with self.assertRaises(ValueError): self.propose(stale)

    def test_source_withdrawal_and_access_failure_block_new_proposal_and_approval(self):
        run = self.finish()
        draft = self.propose(run)['proposals'][0]
        self.store.withdraw(self.source['id'])
        with self.assertRaises(ValueError): self.review(draft)
        with self.assertRaises(ValueError): self.propose(run)
        with self.assertRaises(ValueError): self.propose(self.finish())

    def test_access_check_blocks_approval_without_deleting_review_history(self):
        version = self.review(self.propose(self.finish())['proposals'][0])['current']
        run = self.finish()
        draft = next(p for p in self.propose(run, 1)['proposals'] if p['run_id'] == run['id'])
        with self.store.db() as db:
            self.store._put(db, 'exploration-run', {'id': 'access-check', 'created': '9999',
                'sources': [{'source_id': self.source['id'], 'status': 'inaccessible'}]})
        with self.assertRaises(ValueError): self.review(draft, 1)
        status = self.knowledge.status({'subject_id': self.subject['id']})
        self.assertTrue(status['needs_refresh'])
        self.assertEqual(status['history'], [version])

    def test_added_source_and_reference_link_change_require_fresh_review(self):
        run = self.finish()
        draft = self.propose(run)['proposals'][0]
        self.library.reference({'id': self.subject['id'], 'reference': {
            'key': 'paper', 'title': 'Unread paper', 'url': 'https://example.invalid/paper'}})
        with self.assertRaises(ValueError): self.review(draft)
        # Legacy runs did not pin references. New drafts refuse post-start topic changes.
        untouched = self.finish()
        self.library.reference({'id': self.subject['id'], 'reference': {
            'key': 'second-paper', 'title': 'Second paper', 'url': 'https://example.invalid/second'}})
        with self.assertRaises(ValueError): self.propose(untouched)
        refreshed = self.finish()
        newer = next(p for p in self.propose(refreshed)['proposals'] if p['run_id'] == refreshed['id'])
        self.assertEqual(newer['documents'][-1]['assessment'], 'unassessed')
        self.assertEqual(newer['documents'][-1]['action'], 'review-unread')
        extra = self.store.capture({'key': 'extra', 'text': 'Extra evidence'})
        self.library.save({**self.subject, 'sources': self.subject['sources'] + [extra['id']]})
        with self.assertRaises(ValueError): self.review(newer)

    def test_inventory_includes_unselected_sources_originals_reference_links_and_gaps(self):
        extra = self.store.capture({'key': 'file', 'title': 'Unread original file', 'text': 'Extract only',
                                    'native_source_uri': 'https://example.invalid/original', 'evidence_level': 'excerpt_only'})
        self.subject = self.library.save({**self.subject, 'sources': self.subject['sources'] + [extra['id']]})
        self.library.reference({'id': self.subject['id'], 'reference': {
            'key': 'reference', 'title': 'External original', 'url': 'https://example.invalid/original'}})
        subset = {**self.subject, 'sources': [self.source['id']]}
        draft = self.propose(self.finish(subject=subset))['proposals'][0]
        documents = {d['id']: d for d in draft['documents']}
        self.assertEqual(documents[self.source['id']]['assessment'], 'selected_text_only')
        self.assertEqual(documents[extra['id']]['assessment'], 'unassessed')
        self.assertEqual(documents[extra['id']]['original']['native_source_uri'], 'https://example.invalid/original')
        self.assertEqual(documents['reference']['original']['url'], 'https://example.invalid/original')
        self.assertEqual({g['kind'] for g in draft['gaps']}, {'question', 'conflict', 'coverage'})
        with self.store.db() as db:
            self.assertEqual(self.knowledge.summary(db, self.store._get(db, 'subject', self.subject['id'])),
                             {'current_version': 0, 'proposal_count': 1, 'needs_refresh': False})

    def test_clients_cannot_supply_draft_text_and_generic_approval_does_not_adopt(self):
        run = self.finish()
        with self.assertRaises(ValueError):
            self.knowledge.propose({'subject_id': self.subject['id'], 'run_id': run['id'],
                                    'base_version': 0, 'text': 'Client replacement'})
        self.store.decision(run['id'], 'approved', 'Legacy run approval')
        self.assertIsNone(self.knowledge.status({'subject_id': self.subject['id']})['current'])
        self.assertIsNone(self.propose(run)['current'])
        for base in (True, '0', -1, 1):
            with self.assertRaises(ValueError): self.review(self.propose(run)['proposals'][0], base)

    def test_account_local_store_does_not_resolve_foreign_topic_run_or_proposal(self):
        run = self.finish()
        draft = self.propose(run)['proposals'][0]
        other_store = Store(Path(self.temp.name) / 'account-b')
        other = TopicKnowledge(other_store)
        with self.assertRaises(ValueError): other.status({'subject_id': self.subject['id']})
        other_source = other_store.capture({'text': 'Different account'})
        other_topic = Library(other_store).save({'title': 'Other account topic', 'sources': [other_source['id']]})
        with self.assertRaises(ValueError):
            other.propose({'subject_id': other_topic['id'], 'run_id': run['id'], 'base_version': 0})
        with self.assertRaises(ValueError):
            other.review({'subject_id': other_topic['id'], 'proposal_id': draft['id'],
                          'base_version': 0, 'action': 'approve', 'rationale': 'Foreign'})
        self.assertEqual(other.status({'subject_id': other_topic['id']})['history'], [])


if __name__ == '__main__':
    unittest.main()
