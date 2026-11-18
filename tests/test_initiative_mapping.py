import copy
from pathlib import Path
import tempfile
import unittest

from backend.brain import Brain
from backend.initiatives import Initiatives
from backend.initiative_mapping import InitiativeMapping, PROPOSAL
from backend.store import Store


class MappingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name))
        self.brain = Brain(self.store)
        self.initiatives = Initiatives(self.store)
        self.mapping = InitiativeMapping(self.store)
        self.one = self.initiatives.save({'title': 'Local AI', 'why': 'Prove local inference.'})
        self.two = self.initiatives.save({'title': 'Training', 'why': 'Teach local inference.'})
        self.item = self.brain.capture({'items': [{'key': 'artifact:inference', 'kind': 'artifact',
            'title': 'Inference study', 'text': 'Measured private serving.', 'revision': '1',
            'origin': {'artifact_slug': 'inference'}}]})['items'][0]
        self.topic = {'id': 'topic-one', 'title': 'Local inference', 'summary': 'Measured serving.',
                      'status': 'active', 'source': 'topic-pages', 'item_ids': [self.item['id']]}
        with self.store.db() as db:
            self.store._put(db, 'brain-cluster', self.topic)

    async def embed(self, values):
        return [[1., 0.] for _ in values]

    async def suggest(self):
        return await self.mapping.suggest({}, embed=self.embed, model='fixture-model')

    def pending(self, kind):
        return [p for p in self.mapping.view()['proposals'] if p['kind'] == kind]

    def review(self, proposal, **extra):
        return self.mapping.review({'id': proposal['id'], 'revision': proposal['revision'],
                                    'action': 'accept', **extra})

    async def test_suggest_does_not_apply_and_each_topic_and_folder_can_join_two_initiatives(self):
        before = copy.deepcopy(self.brain.state()['items'])
        result = await self.suggest()
        self.assertEqual(result['added'], 4)
        view = self.initiatives.view()
        self.assertEqual(view['folders'], [])
        self.assertTrue(all(not i['topic_ids'] for i in view['initiatives']))
        for proposal in self.pending('topic'):
            self.review(proposal)
        for proposal in self.pending('folder'):
            self.review(proposal)
        view = self.initiatives.view()
        self.assertTrue(all(i['topic_ids'] == ['topic-one'] for i in view['initiatives']))
        self.assertEqual(len(view['folders']), 1)
        self.assertEqual(set(view['folders'][0]['initiative_ids']), {self.one['id'], self.two['id']})
        self.assertEqual(self.brain.state()['items'], before)

    async def test_accepting_folder_never_accepts_its_topic(self):
        await self.suggest()
        self.review(self.pending('folder')[0])
        self.assertTrue(all(not i['topic_ids'] for i in self.initiatives.view()['initiatives']))
        self.assertTrue(all(p['status'] == 'proposed' for p in self.pending('topic')))

    async def test_reject_is_persisted_and_repeat_search_does_not_revive_it(self):
        await self.suggest()
        proposal = self.pending('topic')[0]
        self.review(proposal, action='reject', reason='Not part of this initiative.')
        await self.suggest()
        saved = next(p for p in self.mapping.view()['proposals'] if p['id'] == proposal['id'])
        self.assertEqual(saved['status'], 'rejected')
        self.assertEqual(len(self.mapping.view()['proposals']), 4)
        with self.assertRaisesRegex(ValueError, 'already reviewed'):
            self.review(proposal)

    async def test_changes_to_purpose_topic_or_source_block_acceptance_but_allow_rejection(self):
        for change in ('purpose', 'topic', 'source'):
            await self.suggest()
            proposal = next(p for p in self.pending('topic') if p['initiative_id'] == self.one['id'] and p['status'] == 'proposed')
            with self.store.db() as db:
                if change == 'purpose':
                    row = self.store._get(db, 'initiative', self.one['id'])
                    row['why'] += ' Changed.'
                    self.store._put(db, 'initiative', row)
                elif change == 'topic':
                    row = self.store._get(db, 'brain-cluster', self.topic['id'])
                    row['summary'] += ' Changed.'
                    self.store._put(db, 'brain-cluster', row)
                else:
                    row = self.store._get(db, 'brain-item', self.item['id'])
                    row['fingerprint'] = 'changed'
                    self.store._put(db, 'brain-item', row)
            with self.assertRaisesRegex(ValueError, 'stale'):
                self.review(proposal)
            self.review(proposal, action='reject')

    async def test_review_can_change_initiative_and_reason_without_overwriting_existing_links(self):
        await self.suggest()
        proposal = next(p for p in self.pending('topic') if p['initiative_id'] == self.one['id'])
        self.review(proposal, initiative_id=self.two['id'], reason='I use this for teaching.')
        view = {i['id']: i for i in self.initiatives.view()['initiatives']}
        self.assertEqual(view[self.one['id']]['topic_ids'], [])
        self.assertEqual(view[self.two['id']]['topic_ids'], ['topic-one'])
        self.assertEqual(view[self.two['id']]['status'], 'draft')
        with self.assertRaises(ValueError):
            self.review(self.pending('folder')[0], initiative_id='foreign-account')

    async def test_missing_or_invalid_embeddings_apply_nothing(self):
        for vector in ([], [0, 0], [float('nan'), 1]):
            async def embed(values):
                return [vector for _ in values]
            with self.assertRaises(ValueError):
                await self.mapping.suggest({}, embed=embed, model='fixture')
        with self.store.read() as db:
            self.assertEqual(self.store._list(db, PROPOSAL), [])

    async def test_new_search_keeps_stale_suggestions_as_history_only_for_searched_initiatives(self):
        await self.suggest()
        previous = self.mapping.view()['proposals']
        with self.store.db() as db:
            topic = self.store._get(db, 'brain-cluster', self.topic['id'])
            topic['summary'] += ' Updated measurements.'
            self.store._put(db, 'brain-cluster', topic)
        await self.mapping.suggest({'initiative_ids': [self.one['id']]}, embed=self.embed, model='fixture-model')
        rows = {p['id']: p for p in self.mapping.view()['proposals']}
        for old in previous:
            current = rows[old['id']]
            self.assertEqual(current['status'], 'superseded' if old['initiative_id'] == self.one['id'] else 'proposed')
        self.assertFalse(any(p['status'] == 'proposed' and p['stale'] and p['initiative_id'] == self.one['id'] for p in rows.values()))
        self.assertTrue(all(not i['topic_ids'] for i in self.initiatives.view()['initiatives']))


if __name__ == '__main__':
    unittest.main()
