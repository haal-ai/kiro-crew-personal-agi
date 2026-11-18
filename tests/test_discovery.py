import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.brain import Brain, CLUSTER, ITEM, LINK
from backend.discovery import Discovery, PLAN, RUN, CANDIDATE, canonical_url, source_identity
from backend.store import Store


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name))
        self.brain = Brain(self.store)
        self.clock = lambda: datetime(2026, 11, 6, 12, tzinfo=timezone.utc)
        self.discovery = Discovery(self.store, clock=self.clock)
        self.items = [self.capture('source-' + str(n), 'PRIVATE EVIDENCE ' + str(n)) for n in range(4)]
        batch = self.brain.model_input()
        self.brain.apply_analysis({'clusters': [
            {'key': 'root', 'title': 'PRIVATE root', 'summary': 'PRIVATE SUMMARY', 'parent_key': None, 'item_ids': [self.items[0]['id']]},
            {'key': 'child', 'title': 'PRIVATE child', 'summary': 'Serving', 'parent_key': 'root', 'item_ids': [self.items[1]['id']]},
            {'key': 'neighbor', 'title': 'PRIVATE neighbor', 'summary': 'Memory', 'parent_key': None, 'item_ids': [self.items[2]['id']]},
            {'key': 'far', 'title': 'PRIVATE far', 'summary': 'Separate topic', 'parent_key': None, 'item_ids': [self.items[3]['id']]},
        ], 'links': [
            {'from_key': 'root', 'to_key': 'neighbor', 'type': 'depends_on', 'score': .8, 'reason': 'Shared inference concerns', 'evidence_ids': [self.items[0]['id']]},
            {'from_key': 'root', 'to_key': 'far', 'type': 'related', 'score': .4, 'reason': 'Weak connection', 'evidence_ids': [self.items[0]['id']]},
        ]}, batch)
        self.clusters = {cluster['key']: cluster for cluster in self.brain.state()['clusters']}
        self.root = self.clusters['root']['id']

    def tearDown(self):
        self.tmp.cleanup()

    def capture(self, key, text, **kwargs):
        return self.brain.capture({'items': [{'key': key, 'title': key, 'text': text,
            'revision': '1', 'url': '/artifacts/' + key, **kwargs}]})['items'][0]

    def plan(self, **kwargs):
        return self.discovery.plan({'cluster_id': self.root, 'public_topic': 'LLM inference memory', **kwargs})

    def begin(self, plan=None, operation='research-1'):
        return self.discovery.begin((plan or self.plan())['id'], operation)['run']

    def source(self, id='web-1', **kwargs):
        return {'id': id, 'url': 'https://research.example.org/papers/memory?utm_source=search#abstract',
                'title': 'Memory-aware inference', 'text': 'The experiment measures inference memory pressure with a controlled workload.',
                'evidence_level': 'search_snippet', 'retrieved_at': '2026-11-06T12:00:00+00:00',
                'published_at': '2026-11-01', 'publisher': 'Example Research', **kwargs}

    def match(self, source=None, **kwargs):
        source = source or self.source()
        return {'source_id': source['id'], 'cluster_ids': [self.root], 'score': .8,
                'why': 'Relates to the existing inference baseline.',
                'what_adds': 'Offers an additional measurement to compare.', 'source_kind': 'paper',
                'excerpt': source['text'], **kwargs}

    def apply(self, run=None, sources=None, matches=None):
        run = run or self.begin()
        sources = sources or [self.source()]
        if matches is None:
            matches = [self.match(sources[0])]
        return self.discovery.apply_results(run['id'], sources, {'candidates': matches, 'summary': 'Potential additions for review.'})

    def rows(self, kind):
        with self.store.db() as db:
            return self.store._list(db, kind)

    def mutate(self, kind, ident, **patches):
        with self.store.db() as db:
            row = self.store._get(db, kind, ident)
            row.update(patches)
            self.store._put(db, kind, row)

    def test_explicit_public_topic_and_valid_filters_are_required(self):
        for data in ({'cluster_id': self.root}, {'cluster_id': self.root, 'public_topic': ''},
                     {'cluster_id': self.root, 'public_topic': '  '}, {'public_topic': 'Memory'},
                     {'cluster_id': 'missing', 'public_topic': 'Memory'},
                     {'cluster_id': self.root, 'public_topic': 'x\nprivate'},
                     {'cluster_id': self.root, 'public_topic': 'Memory', 'lookback_days': 45},
                     {'cluster_id': self.root, 'public_topic': 'Memory', 'lookback_days': True},
                     {'cluster_id': self.root, 'public_topic': 'Memory', 'domains': ['localhost']},
                     {'cluster_id': self.root, 'public_topic': 'Memory', 'domains': ['https://example.org/path']}):
            with self.subTest(data=data):
                with self.assertRaises(ValueError):
                    self.discovery.plan(data)
        self.assertEqual(self.rows(PLAN), [])
        plan = self.plan(domains=['Research.Example.org', 'research.example.org'], lookback_days=30)
        self.assertEqual(plan['domains'], ['research.example.org'])
        self.assertEqual(plan['published_since'], '2026-10-07')

    def test_public_search_prompt_never_inherits_private_titles_or_evidence(self):
        plan = self.plan(domains=['research.example.org'])
        public = plan['public_search_prompt']
        self.assertIn('LLM inference memory', public)
        self.assertIn('2026-08-08', public)
        self.assertIn('site:research.example.org', public)
        self.assertNotIn('PRIVATE', public)
        self.assertNotIn(self.root, public)
        self.assertNotIn('/artifacts/', public)
        self.assertEqual(len(plan['queries']), 3)
        self.assertIn('PRIVATE EVIDENCE', json.dumps(plan['private_baseline']))
        self.assertEqual(set(plan['scope_cluster_ids']), {self.root, self.clusters['child']['id'], self.clusters['neighbor']['id']})

    def test_scope_excludes_weak_stale_links_and_limits_descendants(self):
        neighbor = self.clusters['neighbor']['id']
        with self.store.db() as db:
            link = next(link for link in self.store._list(db, LINK) if link['to_id'] == neighbor)
            link['status'] = 'needs_refresh'
            self.store._put(db, LINK, link)
            for depth, parent in ((1, self.clusters['child']['id']), (2, 'deep-1')):
                self.store._put(db, CLUSTER, {'id': 'deep-' + str(depth), 'key': 'deep-' + str(depth),
                    'parent_id': parent, 'status': 'active', 'item_ids': [], 'title': 'Level ' + str(depth), 'summary': ''})
        plan = self.plan()
        self.assertIn('deep-1', plan['scope_cluster_ids'])
        self.assertNotIn('deep-2', plan['scope_cluster_ids'])
        self.assertNotIn(neighbor, plan['scope_cluster_ids'])
        self.assertNotIn(self.clusters['far']['id'], plan['scope_cluster_ids'])

    def test_baseline_caps_clusters_items_and_total_private_text(self):
        more = [self.capture('long-' + str(n), str(n) + 'x' * 2000) for n in range(35)]
        with self.store.db() as db:
            root = self.store._get(db, CLUSTER, self.root)
            root['item_ids'].extend(item['id'] for item in more)
            self.store._put(db, CLUSTER, root)
            for n in range(12):
                self.store._put(db, CLUSTER, {'id': 'extra-' + str(n), 'key': 'extra-' + str(n), 'title': 'Extra ' + str(n),
                    'summary': 'Description' * 100, 'parent_id': self.root, 'status': 'active', 'item_ids': []})
        plan = self.plan()
        self.assertEqual(len(plan['scope_cluster_ids']), 8)
        self.assertEqual(len(plan['private_baseline']['items']), 24)
        total = sum(len(c['title']) + len(c['summary']) for c in plan['private_baseline']['clusters'])
        total += sum(len(item['title']) + len(item['text']) for item in plan['private_baseline']['items'])
        self.assertLessEqual(total, 12000)
        self.assertEqual(total, plan['coverage']['baseline_text_characters'])
        self.assertGreater(plan['coverage']['omitted_clusters'], 0)
        self.assertGreater(plan['coverage']['omitted_items'], 0)

    def test_begin_retry_is_durable_and_never_dispatches_twice(self):
        plan = self.plan()
        self.assertIsNone(self.discovery.find_operation('op', plan['id']))
        first = self.discovery.begin(plan['id'], 'op')
        self.assertTrue(first['dispatch'])
        self.discovery.update(first['run']['id'], status='searching', native_slot='native-test')
        again = Discovery(self.store, clock=self.clock).begin(plan['id'], 'op')
        self.assertFalse(again['dispatch'])
        self.assertEqual(again['run']['status'], 'searching')
        self.assertEqual(self.discovery.find_operation('op', plan['id'])['id'], first['run']['id'])
        with self.assertRaises(ValueError):
            self.discovery.find_operation('op', self.plan()['id'])
        with self.assertRaises(ValueError):
            self.discovery.begin(plan['id'], 'another-op')
        self.assertEqual(self.discovery.get_plan(plan['id']), plan)
        self.assertEqual(self.discovery.read(first['run']['id'])['native_slot'], 'native-test')

    def test_results_are_separate_until_review_and_add_only_exact_evidence(self):
        before = self.brain.state()
        run = self.begin()
        result = self.apply(run)
        candidate = result['candidates'][0]
        self.assertEqual(candidate['status'], 'pending')
        self.assertTrue(candidate['can_add'])
        self.assertEqual(candidate['excerpt_hash'], hashlib.sha256(self.source()['text'].encode()).hexdigest())
        self.assertEqual(self.brain.state()['items'], before['items'])
        self.assertEqual(self.brain.state()['clusters'], before['clusters'])
        added = self.discovery.review({'candidate_id': candidate['id'], 'decision': 'add'})
        item = added['item']
        self.assertEqual(item['text'], candidate['excerpt'])
        self.assertEqual(item['kind'], 'external_source')
        self.assertEqual(item['cluster_ids'], [])
        self.assertNotIn('analyzed_fingerprint', item)
        self.assertEqual(item['origin']['evidence_level'], 'search_snippet')
        proposed = json.loads(item['origin']['lineage'])[0]
        self.assertEqual(proposed['cluster_ids'], candidate['cluster_ids'])
        self.assertFalse(proposed['truth_verified'])
        self.assertEqual(self.brain.state()['links'], before['links'])
        self.assertEqual(self.brain.state()['clusters'], before['clusters'])
        self.assertIn(item['id'], [i['id'] for i in self.brain.model_input()])

    def test_review_is_idempotent_and_does_not_accept_altered_preview(self):
        candidate = self.apply()['candidates'][0]
        review = {'candidate_id': candidate['id'], 'decision': 'add'}
        first = self.discovery.review(review)
        second = self.discovery.review(review)
        self.assertTrue(second['idempotent'])
        self.assertEqual(first['item'], second['item'])
        self.assertEqual(second['item']['version_count'], 1)
        with self.assertRaises(ValueError):
            self.discovery.review({**review, 'excerpt': 'Changed after review'})
        with self.assertRaises(ValueError):
            self.discovery.review({**review, 'decision': 'dismiss'})
        self.assertEqual(len(self.rows(ITEM)), 5)

    def test_dismiss_is_allowed_on_stale_evidence_and_final(self):
        candidate = self.apply()['candidates'][0]
        self.capture('source-0', 'Changed private baseline', revision='2')
        dismissed = self.discovery.review({'candidate_id': candidate['id'], 'decision': 'dismiss'})
        self.assertEqual(dismissed['candidate']['status'], 'dismissed')
        self.assertTrue(self.discovery.review({'candidate_id': candidate['id'], 'decision': 'dismiss'})['idempotent'])
        with self.assertRaises(ValueError):
            self.discovery.review({'candidate_id': candidate['id'], 'decision': 'add'})
        self.assertEqual(len(self.rows(ITEM)), 4)

    def test_untrusted_model_cannot_invent_citations_clusters_urls_or_excerpt(self):
        run = self.begin()
        valid = self.match()
        invalid = [dict(valid, source_id='invented'), dict(valid, cluster_ids=['outside']),
                   dict(valid, cluster_ids=[]), dict(valid, score=True), dict(valid, score=float('nan')),
                   dict(valid, score=float('inf')), dict(valid, score=1.1), dict(valid, score=-.1),
                   dict(valid, excerpt='The full paper proves it.'), dict(valid, why=''),
                   dict(valid, source_kind='verified_fact'), dict(valid, source_kind=[]), dict(valid, url='https://invented.example.org'),
                   dict(valid, published_at='2026-11-05')]
        for bad in invalid:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    self.discovery.apply_results(run['id'], [self.source()], {'candidates': [bad]})
                self.assertEqual(self.rows(CANDIDATE), [])
                self.assertEqual(self.discovery.get_run(run['id'])['status'], 'ready')

    def test_valid_candidate_cannot_partially_commit_before_a_later_invalid_match(self):
        run = self.begin()
        one, two = self.source(), self.source('web-2', url='https://research.example.org/second')
        with self.assertRaisesRegex(ValueError, 'finite number'):
            self.discovery.apply_results(run['id'], [one, two], {'candidates': [self.match(one), self.match(two, score=True)]})
        self.assertEqual(self.rows(CANDIDATE), [])
        self.assertEqual(self.discovery.get_run(run['id'])['status'], 'ready')

    def test_source_packets_require_accurate_evidence_level_hash_and_scope(self):
        plan = self.plan(domains=['research.example.org'])
        run = self.begin(plan)
        invalid = [self.source(evidence_level='full_paper'), self.source(evidence_level=[]), self.source(url='https://other.example.org/paper'),
                   self.source(url='http://localhost/private'), self.source(url='file:///private'),
                   self.source(url='https://user:pass@research.example.org/paper'),
                   self.source(excerpt_hash='wrong'), self.source(retrieved_at='2026-11-06'),
                   self.source(published_at='last week')]
        for bad in invalid:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    self.apply(run, [bad], [self.match(bad)])
                self.assertEqual(self.rows(CANDIDATE), [])
        source = self.source(excerpt_hash=hashlib.sha256(self.source()['text'].encode()).hexdigest())
        updated = self.discovery.update(run['id'], websources=[source], tool_count=2, status='matching')
        self.assertEqual(updated['websources'][0]['evidence_level'], 'search_snippet')
        self.assertEqual(self.apply(run, [source])['pending_count'], 1)

    def test_persisted_native_packets_can_be_reused_without_losing_retrieval_identity(self):
        run = self.begin()
        source = self.source()
        self.discovery.update(run['id'], websources=[source], status='matching')
        saved = self.discovery.get_run(run['id'])['websources']
        self.assertEqual(saved[0]['url'], source['url'])
        first = self.apply(run, saved)
        second = self.apply(run, self.discovery.get_run(run['id'])['websources'])
        self.assertEqual(first['candidates'], second['candidates'])

    def test_old_sources_are_excluded_and_unknown_dates_are_explicit(self):
        old = self.source('old', published_at='2019-01-01')
        unknown = self.source('undated', url='https://research.example.org/unknown', published_at=None)
        result = self.apply(sources=[old, unknown], matches=[self.match(old), self.match(unknown)])
        self.assertEqual(len(result['candidates']), 1)
        self.assertEqual(result['candidates'][0]['date_status'], 'unknown')
        self.assertIsNone(result['candidates'][0]['published_at'])
        self.assertEqual(result['run']['coverage']['outside_window'], 1)
        self.assertEqual(result['run']['coverage']['undated_sources'], 1)

    def test_canonical_urls_keep_semantic_queries_and_deduplicate_paper_versions(self):
        self.assertEqual(canonical_url('HTTPS://Research.Example.org:443/paper?z=2&utm_source=x&a=1#result'),
                         'https://research.example.org/paper?a=1&z=2')
        self.assertEqual(canonical_url('http://dx.doi.org/10.1234/ABC?utm_source=x#top'), 'https://doi.org/10.1234/abc')
        self.assertEqual(source_identity('https://doi.org/10.1234/ABC'), source_identity('http://dx.doi.org/10.1234/abc'))
        self.assertEqual(canonical_url('https://arxiv.org/pdf/2410.12345v3.pdf?download=1'), 'https://arxiv.org/abs/2410.12345v3')
        self.assertEqual(source_identity('https://arxiv.org/abs/2410.12345v1'), source_identity('https://arxiv.org/html/2410.12345v3'))
        self.assertEqual(source_identity('https://export.arxiv.org/pdf/hep-th/9901001v2.pdf'), 'arxiv:hep-th/9901001')
        for url in ('https://127.0.0.1/a', 'https://private.local/a', 'https://example.org\\@private/a',
                    'https://example.org/a\nnext', 'javascript:alert(1)', '//example.org/a'):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    canonical_url(url)

    def test_deduplication_and_ranking_are_deterministic_and_relevance_is_not_truth(self):
        one = self.source('arxiv-v1', url='https://arxiv.org/pdf/2410.12345v1.pdf')
        two = self.source('arxiv-v2', url='https://arxiv.org/abs/2410.12345v2', evidence_level='page_excerpt')
        three = self.source('blog', url='https://research.example.org/blog', evidence_level='page_excerpt')
        four = self.source('snippet', url='https://research.example.org/snippet')
        result = self.apply(sources=[one, two, three, four], matches=[self.match(one, score=.7), self.match(two, score=.9),
                            self.match(three, score=.9, source_kind='company_blog'), self.match(four, score=.9)])
        self.assertEqual(len(result['candidates']), 3)
        self.assertEqual(result['candidates'][0]['source_id'], 'arxiv-v2')
        self.assertEqual(result['candidates'][1]['source_id'], 'blog')
        self.assertEqual(result['candidates'][2]['source_id'], 'snippet')
        self.assertEqual(result['run']['coverage']['deduplicated_sources'], 1)
        self.assertTrue(all(not c['truth_verified'] for c in result['candidates']))
        self.assertTrue(all('not probability of truth' in c['score_meaning'] for c in result['candidates']))

    def test_known_urls_flag_updates_or_related_sources_instead_of_new_ideas(self):
        source = self.source()
        existing = self.capture('saved-paper', source['text'], url='https://research.example.org/papers/memory#old')
        related = self.apply()['candidates'][0]
        self.assertEqual(related['novelty'], 'related_known_source')
        self.assertEqual(related['known_item_ids'], [existing['id']])
        second_run = self.begin(operation='updated-paper')
        changed = self.source(text='A later tool excerpt reports a new measurement, which still needs review.')
        updated = self.apply(second_run, [changed], [self.match(changed)])['candidates'][0]
        self.assertEqual(updated['novelty'], 'known_source_update')
        self.assertIn('does not establish a new idea', updated['novelty_note'])

    def test_stale_baseline_blocks_begin_apply_and_add_without_partial_writes(self):
        plan = self.plan()
        run = self.begin(plan)
        candidate = self.apply(run)['candidates'][0]
        self.capture('source-0', 'The selected baseline was revised.', revision='2')
        with self.assertRaisesRegex(ValueError, 'refresh the discovery plan'):
            self.discovery.begin(plan['id'], 'fresh-op-on-stale-plan')
        state = self.discovery.status({'run_id': run['id']})
        self.assertFalse(state['candidates'][0]['baseline_current'])
        self.assertFalse(state['candidates'][0]['can_add'])
        with self.assertRaisesRegex(ValueError, 'refresh the discovery plan'):
            self.discovery.review({'candidate_id': candidate['id'], 'decision': 'add'})
        self.assertEqual(len(self.rows(ITEM)), 4)
        new = self.begin(self.plan(), 'new-plan')
        self.capture('source-1', 'The child baseline changed during matching.', revision='2')
        with self.assertRaisesRegex(ValueError, 'refresh the discovery plan'):
            self.apply(new)
        self.assertEqual(len(self.rows(CANDIDATE)), 1)

    def test_unrelated_source_changes_do_not_invalidate_a_scoped_plan(self):
        run = self.begin()
        self.capture('source-3', 'Unrelated topic changed.', revision='2')
        result = self.apply(run)
        self.assertTrue(result['candidates'][0]['baseline_current'])
        self.discovery.review({'candidate_id': result['candidates'][0]['id'], 'decision': 'add'})

    def test_archived_cluster_or_new_scoped_membership_invalidates_add(self):
        run = self.begin()
        candidate = self.apply(run)['candidates'][0]
        self.mutate(CLUSTER, self.root, status='archived')
        with self.assertRaisesRegex(ValueError, 'refresh the discovery plan'):
            self.discovery.review({'candidate_id': candidate['id'], 'decision': 'add'})
        self.mutate(CLUSTER, self.root, status='active')
        item = self.capture('new-member', 'New related evidence')
        self.mutate(CLUSTER, self.root, item_ids=[self.items[0]['id'], item['id']])
        self.assertFalse(self.discovery.status({'run_id': run['id']})['candidates'][0]['baseline_current'])

    def test_add_is_atomic_with_baseline_check_and_rolls_back_capture_failure(self):
        candidate = self.apply()['candidates'][0]
        original = Brain.capture
        def capture_then_fail(brain, data):
            original(brain, data)
            raise RuntimeError('simulated persistence failure')
        with patch('backend.discovery.Brain.capture', capture_then_fail):
            with self.assertRaises(RuntimeError):
                self.discovery.review({'candidate_id': candidate['id'], 'decision': 'add'})
        self.assertEqual(len(self.rows(ITEM)), 4)
        self.assertEqual(self.rows(CANDIDATE)[0]['status'], 'pending')
        self.assertIsNone(self.rows(CANDIDATE)[0]['decision'])
        self.assertEqual(self.discovery.review({'candidate_id': candidate['id'], 'decision': 'add'})['item']['version_count'], 1)

    def test_review_hash_rejects_changed_preview_and_keeps_native_retrieval_url(self):
        result = self.apply()
        candidate = result['candidates'][0]
        self.assertEqual(candidate['retrieved_url'], self.source()['url'])
        self.assertNotIn('utm_', candidate['canonical_url'])
        self.mutate(CANDIDATE, candidate['id'], excerpt='A changed stored excerpt')
        with self.assertRaisesRegex(ValueError, 'preview changed'):
            self.discovery.review({'candidate_id': candidate['id'], 'decision': 'add'})
        self.assertEqual(len(self.rows(ITEM)), 4)

    def test_prepared_fresh_plan_survives_reopening_after_an_old_search(self):
        self.apply()
        prepared = self.plan(public_topic='Another public concept')
        state = self.discovery.status({'cluster_id': self.root})
        self.assertEqual(state['plan']['id'], prepared['id'])
        self.assertEqual(state['plan']['public_topic'], 'Another public concept')

    def test_completed_results_are_immutable_and_replay_does_not_reset_review(self):
        run = self.begin()
        result = self.apply(run)
        candidate = result['candidates'][0]
        self.discovery.review({'candidate_id': candidate['id'], 'decision': 'dismiss'})
        replay = self.apply(run)
        self.assertEqual(replay['candidates'][0]['status'], 'dismissed')
        with self.assertRaisesRegex(ValueError, 'immutable'):
            self.apply(run, matches=[self.match(score=.2)])
        with self.assertRaises(ValueError):
            self.discovery.update(run['id'], status='searching')

    def test_status_summary_filters_global_pending_and_restart_recovery(self):
        first = self.apply()
        other_plan = self.discovery.plan({'cluster_id': self.clusters['far']['id'], 'public_topic': 'Other public topic'})
        second = self.begin(other_plan, 'other-research')
        s = self.source('other', url='https://research.example.org/other')
        self.apply(second, [s], [self.match(s, cluster_ids=[self.clusters['far']['id']])])
        filtered = self.discovery.status({'action': 'status', 'run_id': first['run']['id']})
        self.assertEqual(len(filtered['candidates']), 1)
        self.assertEqual(filtered['pending_count'], 2)
        active = self.begin(operation='unfinished-research')
        self.discovery.update(active['id'], status='searching')
        summary = self.discovery.summary()
        self.assertEqual(summary['pending_count'], 2)
        self.assertEqual(summary['active_run_id'], active['id'])
        self.assertNotIn('PRIVATE', json.dumps(summary))
        self.assertNotIn('excerpt', json.dumps(summary))
        interrupted = self.discovery.interrupt_runs()
        self.assertEqual(interrupted['run_ids'], [active['id']])
        self.assertEqual(self.discovery.get_run(active['id'])['status'], 'interrupted')
        self.assertEqual(self.discovery.get_run(first['run']['id'])['status'], 'review_pending')
        self.assertIsNone(self.discovery.summary()['active_run_id'])
        self.assertEqual(self.discovery.interrupt_runs()['interrupted'], 0)


if __name__ == '__main__':
    unittest.main()
