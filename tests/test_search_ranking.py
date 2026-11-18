import tempfile
import unittest
from backend.store import Store


class SearchRankingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name)

    def add(self, key, title, text, subject='General'):
        return self.store.capture({'key': key, 'title': title, 'text': text, 'subject': subject})

    def test_question_instructions_do_not_outrank_named_topic(self):
        self.add('other', 'Agent Commander', 'Using saved sources, explain facts. Include two source citations. '
                 'Separate reported claims from verified facts. Do not browse, run tools, modify data, or approve knowledge.')
        topic = self.add('topic', 'HBM and Scality', 'Scality storage holds reusable KV cache. GPU HBM holds active inference memory.')
        hits = self.store.search('Using only saved HBM and Scality sources, explain how Scality storage relates to GPU HBM '
                                 'in at most 150 words. Include two source citations and separate reported claims from '
                                 'verified facts. Do not browse, run tools, modify data, or approve knowledge.')
        self.assertEqual(hits[0]['id'], topic['id'])

    def test_body_only_match_and_exact_identifiers_remain_searchable(self):
        item = self.add('body', 'Technical notes', 'Tracking ABC_123 and the Zephyr subsystem.')
        self.assertEqual(self.store.search('ABC_123')[0]['id'], item['id'])
        self.assertEqual(self.store.search('Zephyr')[0]['id'], item['id'])

    def test_empty_browse_stopwords_and_scope(self):
        first = self.add('first', 'Scality', 'HBM caching', 'A')
        second = self.add('second', 'Scality', 'HBM caching', 'B')
        self.assertEqual(len(self.store.search('')), 2)
        self.assertEqual(self.store.search('the and of'), [])
        self.assertEqual([x['id'] for x in self.store.search('Scality', subject='A')], [first['id']])
        self.store.withdraw(second['id'])
        self.assertEqual([x['id'] for x in self.store.search('Scality')], [first['id']])
