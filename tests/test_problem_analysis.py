import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from backend.brain import Brain, CLUSTER, ITEM, LINK
from backend.problem_analysis import (ProblemAnalysis, StaleProblemAnalysis, PLAN, RUN,
                                      HYPOTHESIS_GAP, REVIEW_LABEL)
from backend.store import Store


class ProblemAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name))
        self.brain = Brain(self.store)
        self.clock = lambda: datetime(2026, 11, 6, 12, tzinfo=timezone.utc)
        self.domain = ProblemAnalysis(self.store, clock=self.clock)
        self.items = [self.capture('source-' + str(n), 'Saved evidence about inference memory ' + str(n)) for n in range(4)]
        batch = self.brain.model_input()
        self.brain.apply_analysis({'clusters': [
            {'key': 'root', 'title': 'Inference operations', 'summary': 'Memory and inference operations', 'parent_key': None, 'item_ids': [self.items[0]['id']]},
            {'key': 'child', 'title': 'GPU serving', 'summary': 'Serving', 'parent_key': 'root', 'item_ids': [self.items[1]['id']]},
            {'key': 'neighbor', 'title': 'Model memory', 'summary': 'Memory', 'parent_key': None, 'item_ids': [self.items[2]['id']]},
            {'key': 'far', 'title': 'Garden design', 'summary': 'Separate topic', 'parent_key': None, 'item_ids': [self.items[3]['id']]},
        ], 'links': [
            {'from_key': 'root', 'to_key': 'neighbor', 'type': 'depends_on', 'score': .8, 'reason': 'Memory affects serving', 'evidence_ids': [self.items[0]['id']]},
            {'from_key': 'root', 'to_key': 'far', 'type': 'related', 'score': .4, 'reason': 'Weak connection', 'evidence_ids': [self.items[0]['id']]},
        ]}, batch)
        self.clusters = {cluster['key']: cluster for cluster in self.brain.state()['clusters']}
        self.root = self.clusters['root']['id']

    def tearDown(self):
        self.tmp.cleanup()

    def capture(self, key, text, **kwargs):
        return self.brain.capture({'items': [{'key': key, 'title': key, 'text': text, 'revision': '1',
                                             'url': '/artifacts/' + key, **kwargs}]})['items'][0]

    def prepare(self, **kwargs):
        return self.domain.prepare({'problem': 'How can we reduce inference memory pressure?', 'cluster_id': self.root, **kwargs})

    def begin(self, plan=None, operation='analysis-1'):
        return self.domain.begin((plan or self.prepare())['id'], operation)['run']

    def freeze(self, run=None, ids=None):
        run = run or self.begin()
        return self.domain.freeze_scope(run['id'], {'cluster_ids': [self.root] if ids is None else ids,
                                                    'rationale': 'The selected knowledge concerns the supplied problem.'})

    def report(self, run, **patches):
        ids = [run['packet']['items'][0]['id']] if run['packet']['items'] else []
        return {'problem_summary': 'Reduce inference memory pressure with measurable acceptance criteria.',
                'assessment': [{'text': 'Existing evidence concerns inference memory.', 'citations': ids}],
                'assumptions': ['The selected deployment can support a controlled benchmark.'],
                'options': [{'title': 'Measure first', 'approach': 'Benchmark the workload before changing deployment.',
                             'advantages': ['Keeps decisions measurable.'], 'tradeoffs': ['Requires measurement time.'], 'citations': ids}],
                'recommendation': {'approach': 'Start with a measured baseline.', 'rationale': 'Compare options using the same workload.', 'citations': ids},
                'plan': [{'step': 'Capture a benchmark', 'deliverable': 'Repeatable measurement', 'validation': 'Repeat and compare the same workload.', 'citations': ids}],
                'risks': [{'risk': 'Benchmark differs from real workloads.', 'mitigation': 'Validate against representative requests.', 'citations': ids}],
                'gaps': ['Current production measurements are not supplied.'], 'questions': ['Which workloads matter most?'],
                'review_notes': ['AI self-review checked citations against the same frozen packet.'], **patches}

    def rows(self, kind):
        with self.store.db() as db:
            return self.store._list(db, kind)

    def mutate(self, kind, ident, **values):
        with self.store.db() as db:
            row = self.store._get(db, kind, ident)
            row.update(values)
            self.store._put(db, kind, row)

    def test_prepare_validates_problem_and_focus_without_running_or_changing_knowledge(self):
        before = self.brain.state()
        for data in ({}, {'problem': ''}, {'problem': 'x' * 8001}, {'problem': 'Question', 'cluster_id': 'unknown'},
                     {'problem': 'Question', 'extra': True}, {'action': 'start', 'problem': 'Question'}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.domain.prepare(data)
        plan = self.prepare(action='prepare')
        self.assertEqual(plan['problem'], 'How can we reduce inference memory pressure?')
        self.assertEqual(plan['catalog'][0]['id'], self.root)
        self.assertEqual(self.rows(RUN), [])
        self.assertEqual(self.brain.state(), before)

    def test_catalog_is_relevance_sorted_bounded_and_keeps_explicit_focus(self):
        with self.store.db() as db:
            for n in range(125):
                self.store._put(db, CLUSTER, {'id': 'catalog-' + str(n), 'key': 'catalog-' + str(n), 'title': 'Memory inference ' + str(n),
                    'summary': 'x' * 12000, 'status': 'active', 'parent_id': None, 'item_ids': []})
        plan = self.prepare(cluster_id=self.clusters['far']['id'])
        self.assertEqual(plan['catalog'][0]['id'], self.clusters['far']['id'])
        self.assertLessEqual(len(plan['catalog']), 100)
        self.assertLessEqual(len(json.dumps(plan['catalog'], ensure_ascii=False)), 40000)
        self.assertGreater(plan['coverage']['omitted_catalog_clusters'], 0)
        self.assertTrue(plan['coverage']['gaps'])

    def test_catalog_omissions_remain_visible_in_frozen_scope_and_final_report_coverage(self):
        self.capture('source-0', 'Long inference evidence ' * 3000, revision='2')
        with self.store.db() as db:
            for n in range(105):
                self.store._put(db, CLUSTER, {'id': 'other-' + str(n), 'key': 'other-' + str(n),
                    'title': 'Other subject ' + str(n), 'summary': '', 'status': 'active', 'parent_id': None, 'item_ids': []})
        plan = self.prepare()
        self.assertEqual(len(plan['catalog']), 100)
        self.assertGreater(plan['coverage']['omitted_catalog_clusters'], 0)
        run = self.freeze(self.begin(plan))
        for field in ('catalog_clusters', 'omitted_catalog_clusters', 'catalog_characters'):
            self.assertEqual(run['scope_coverage'][field], plan['coverage'][field])
        self.assertTrue(set(plan['coverage']['gaps']).issubset(run['scope_coverage']['gaps']))
        self.assertTrue(any('frozen excerpts' in gap for gap in run['scope_coverage']['gaps']))
        report = self.report(run)
        self.domain.set_draft(run['id'], report)
        final = self.domain.save_result(run['id'], report)
        self.assertEqual(final['coverage'], run['scope_coverage'])
        self.assertEqual(final['scope_coverage'], run['scope_coverage'])
        self.assertTrue(any('omitted clusters' in gap for gap in final['scope_coverage']['gaps']))
        self.assertTrue(any('frozen excerpts' in gap for gap in final['scope_coverage']['gaps']))

    def test_operation_replay_survives_reopen_and_cannot_bind_another_problem(self):
        plan = self.prepare()
        self.assertIsNone(self.domain.find_operation('op', plan['id']))
        first = self.domain.begin(plan['id'], 'op')
        self.assertTrue(first['dispatch'])
        self.domain.update(first['run']['id'], status='selecting', native_slot='native-1')
        reopened = ProblemAnalysis(Store(self.store.path.parent), clock=self.clock)
        again = reopened.begin(plan['id'], 'op')
        self.assertFalse(again['dispatch'])
        self.assertEqual(again['run']['native_slot'], 'native-1')
        self.assertEqual(reopened.find_operation('op', plan['id'])['id'], first['run']['id'])
        with self.assertRaises(ValueError):
            reopened.find_operation('op', self.prepare(problem='A different problem')['id'])
        with self.assertRaises(ValueError):
            reopened.begin(plan['id'], 'new-op')

    def test_scope_validates_exact_catalog_selection_and_respects_user_focus(self):
        run = self.begin()
        variants = [{'cluster_ids': ['invented'], 'rationale': 'Choose'}, {'cluster_ids': [], 'rationale': 'No focus'},
                    {'cluster_ids': [self.root, self.root], 'rationale': 'Repeat'}, {'cluster_ids': [self.root], 'rationale': ''},
                    {'cluster_ids': [self.root], 'rationale': 'Okay', 'url': 'invented'},
                    {'cluster_ids': [str(n) for n in range(7)], 'rationale': 'Too many'}]
        for selection in variants:
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                self.domain.freeze_scope(run['id'], selection)
        self.assertIsNone(self.domain.get_run(run['id'])['packet'])

    def test_scope_expands_children_and_strong_active_neighbors_with_provenance(self):
        run = self.freeze()
        self.assertEqual(set(run['scope_cluster_ids']), {self.root, self.clusters['child']['id'], self.clusters['neighbor']['id']})
        self.assertEqual(len(run['packet']['items']), 3)
        self.assertEqual(run['basis'], 'saved_knowledge')
        self.assertNotIn(self.clusters['far']['id'], run['scope_cluster_ids'])
        for item in run['packet']['items']:
            self.assertEqual(item['excerpt_hash'], hashlib.sha256(item['text'].encode()).hexdigest())
            self.assertEqual(item['citation'], item['id'])
            original = next(i for i in self.items if i['id'] == item['id'])
            self.assertEqual(item['fingerprint'], original['fingerprint'])
        self.assertEqual({c['id'] for c in run['citations']}, {i['id'] for i in run['packet']['items']})
        self.assertEqual(run['review_label'], REVIEW_LABEL)
        self.assertFalse(run['truth_verified'])

    def test_scope_does_not_treat_stale_or_low_score_edges_as_current_neighbors(self):
        neighbor = self.clusters['neighbor']['id']
        with self.store.db() as db:
            link = next(x for x in self.store._list(db, LINK) if x['to_id'] == neighbor)
            link['status'] = 'needs_refresh'
            self.store._put(db, LINK, link)
        run = self.freeze()
        self.assertEqual(set(run['scope_cluster_ids']), {self.root, self.clusters['child']['id']})

    def test_packet_caps_and_balances_evidence_across_large_selected_clusters(self):
        root_items = [self.capture('long-' + str(n), 'x' * 6000) for n in range(45)]
        with self.store.db() as db:
            cluster = self.store._get(db, CLUSTER, self.root)
            cluster['item_ids'].extend(item['id'] for item in root_items)
            self.store._put(db, CLUSTER, cluster)
            for n in range(14):
                self.store._put(db, CLUSTER, {'id': 'sub-' + str(n), 'key': 'sub-' + str(n), 'title': 'Subbrain ' + str(n),
                    'summary': 'x' * 12000, 'parent_id': self.root, 'status': 'active', 'item_ids': []})
        run = self.freeze()
        self.assertLessEqual(len(run['packet']['clusters']), 12)
        self.assertLessEqual(len(run['packet']['items']), 36)
        self.assertLessEqual(run['coverage']['text_characters'], 32000)
        self.assertLessEqual(len(json.dumps(run['packet'], ensure_ascii=False)), 200000)
        self.assertIn(self.items[1]['id'], {item['id'] for item in run['packet']['items']}, 'the child must receive an evidence slot despite the large root')
        self.assertGreater(run['coverage']['omitted_items'], 0)
        self.assertGreater(run['coverage']['omitted_clusters'], 0)
        self.assertGreater(run['coverage']['truncated_items'], 0)

    def test_unreadable_archived_generated_and_disabled_memory_snapshots_are_excluded(self):
        blank = self.capture('blank', '')
        generated = self.capture('retained-generated', 'Generated processing text', kind='session')
        archived = self.capture('archived', 'Withdrawn snapshot', status='archived')
        memory = self.capture('memory:one', 'Saved memory', origin={'source_type': 'native_memory', 'memory_store': 'default'})
        self.brain.configure({'memories': False})
        self.mutate(ITEM, generated['id'], key='session:personal-hub-brain-worker')
        with self.store.db() as db:
            cluster = self.store._get(db, CLUSTER, self.root)
            cluster['item_ids'].extend(i['id'] for i in [blank, generated, archived, memory])
            self.store._put(db, CLUSTER, cluster)
        run = self.freeze()
        selected = {item['id'] for item in run['packet']['items']}
        self.assertFalse(selected.intersection({i['id'] for i in [blank, generated, archived, memory]}))
        self.assertEqual(run['coverage']['readable_items'], 3)

    def test_origin_metadata_is_bounded_preserves_identity_and_reports_omissions(self):
        origin = {'source_type': 'native_memory', 'memory_store': 'mate:research', 'memory_kind': 'fact',
                  'source_ref': 'original-source', 'memory_derived': True, 'lineage': 'x' * 3900}
        memory = self.capture('memory:provenance', 'Remembered assertion', origin=origin)
        self.mutate(CLUSTER, self.root, item_ids=[memory['id']])
        run = self.freeze()
        snapshot = next(item for item in run['packet']['items'] if item['id'] == memory['id'])
        self.assertEqual(snapshot['origin']['source_ref'], 'original-source')
        self.assertTrue(snapshot['origin']['memory_derived'])
        self.assertLessEqual(len(json.dumps(snapshot['origin'], ensure_ascii=False)), 2000)
        self.assertTrue(snapshot['origin_metadata_omitted'])
        self.assertTrue(run['coverage']['origin_metadata_omitted'])
        self.assertEqual(snapshot['origin_fingerprint'], hashlib.sha256(json.dumps(memory['origin'], sort_keys=True, ensure_ascii=False).encode()).hexdigest())

    def test_frozen_packet_is_immutable_and_stage_retries_do_not_refreeze_current_data(self):
        run = self.freeze()
        again = self.domain.freeze_scope(run['id'], run['selection'])
        self.assertEqual(run['packet_fingerprint'], again['packet_fingerprint'])
        with self.assertRaisesRegex(ValueError, 'immutable'):
            self.domain.freeze_scope(run['id'], {'cluster_ids': [self.clusters['neighbor']['id']], 'rationale': 'Changed'})
        damaged = copy.deepcopy(run['packet'])
        damaged['items'][0]['text'] = 'Changed after selection'
        self.mutate(RUN, run['id'], packet=damaged)
        with self.assertRaisesRegex(ValueError, 'packet changed'):
            self.domain.set_draft(run['id'], self.report(run))

    def test_all_three_stages_retain_exact_packet_and_do_not_mutate_knowledge(self):
        before = self.brain.state()
        run = self.freeze()
        report = self.report(run)
        drafted = self.domain.set_draft(run['id'], report)
        self.assertEqual(drafted['draft'], report)
        self.assertEqual(drafted['status'], 'reviewing')
        final = self.domain.save_result(run['id'], {**report, 'review_notes': ['AI self-review retained these proposed recommendations.']})
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['packet'], run['packet'])
        self.assertEqual(final['draft'], report)
        self.assertTrue(final['report_current'])
        self.assertEqual(self.brain.state(), before)
        self.assertEqual(self.rows('brain-question'), [])
        self.assertEqual(self.rows('source'), [])

    def test_final_result_requires_validated_draft_from_the_same_packet(self):
        run = self.freeze()
        report = self.report(run)
        with self.assertRaisesRegex(ValueError, 'validated draft'):
            self.domain.save_result(run['id'], report)
        drafted = self.domain.set_draft(run['id'], report)
        self.mutate(RUN, run['id'], draft_packet_fingerprint='another-packet')
        with self.assertRaisesRegex(ValueError, 'exact packet'):
            self.domain.save_result(run['id'], report)
        self.assertIsNone(self.domain.get_run(run['id'])['report'])
        self.assertEqual(self.domain.get_run(run['id'])['draft'], drafted['draft'])

    def test_every_citation_array_rejects_unknown_ids_or_guessed_revision_objects(self):
        run = self.freeze()
        for path in ('assessment', 'options', 'recommendation', 'plan', 'risks'):
            for citations in (['invented'], [{'id': run['packet']['items'][0]['id'], 'revision': 'guessed'}], [True]):
                bad = self.report(run)
                target = bad[path] if path == 'recommendation' else bad[path][0]
                target['citations'] = citations
                with self.subTest(path=path, citations=citations), self.assertRaisesRegex(ValueError, 'exact frozen evidence'):
                    self.domain.set_draft(run['id'], bad)
                self.assertIsNone(self.domain.get_run(run['id'])['draft'])

    def test_strict_schema_bounds_and_types_are_validated_before_saving_draft(self):
        run = self.freeze()
        variants = []
        bad = self.report(run); bad['invented_fact'] = 'Extra'; variants.append(bad)
        bad = self.report(run); bad.pop('risks'); variants.append(bad)
        bad = self.report(run); bad['options'] *= 5; variants.append(bad)
        bad = self.report(run); bad['assessment'] *= 9; variants.append(bad)
        bad = self.report(run); bad['plan'] *= 9; variants.append(bad)
        bad = self.report(run); bad['risks'] *= 9; variants.append(bad)
        bad = self.report(run); bad['recommendation']['rationale'] = float('nan'); variants.append(bad)
        bad = self.report(run); bad['plan'][0]['step'] = 1; variants.append(bad)
        bad = self.report(run); bad['recommendation']['url'] = 'invented'; variants.append(bad)
        bad = self.report(run); bad['gaps'] = ['x' * 2001]; variants.append(bad)
        for bad in variants:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.domain.set_draft(run['id'], bad)
            self.assertIsNone(self.domain.get_run(run['id'])['draft'])

    def test_uncited_proposals_require_explicit_assumptions(self):
        run = self.freeze()
        report = self.report(run, assumptions=[])
        report['assessment'][0]['citations'] = []
        with self.assertRaisesRegex(ValueError, 'explicit assumptions'):
            self.domain.set_draft(run['id'], report)
        report['assumptions'] = ['The uncited statement is a hypothesis to validate.']
        drafted = self.domain.set_draft(run['id'], report)
        self.assertIn('Assessment:0', drafted['uncited_sections'])

    def test_no_selected_evidence_is_explicitly_hypothesis_only_not_knowledge_absence(self):
        plan = self.prepare(cluster_id=None)
        run = self.freeze(self.begin(plan), [])
        self.assertEqual(run['basis'], 'hypothesis_only')
        self.assertEqual(run['packet']['items'], [])
        self.assertIn(HYPOTHESIS_GAP, run['scope_coverage']['gaps'])
        with self.assertRaisesRegex(ValueError, 'evidence gaps'):
            self.domain.set_draft(run['id'], self.report(run, gaps=[]))
        drafted = self.domain.set_draft(run['id'], self.report(run))
        final = self.domain.save_result(run['id'], drafted['draft'])
        self.assertEqual(final['status'], 'completed')
        self.assertFalse(final['truth_verified'])
        self.assertEqual(final['citations'], [])
        self.assertTrue(final['report']['assumptions'])

    def test_empty_knowledge_base_can_prepare_a_hypothesis_without_inventing_sources(self):
        with tempfile.TemporaryDirectory() as empty:
            domain = ProblemAnalysis(Store(empty), clock=self.clock)
            plan = domain.prepare({'problem': 'How might we evaluate a new deployment?'})
            self.assertEqual(plan['catalog'], [])
            run = domain.begin(plan['id'], 'empty-base')['run']
            run = domain.freeze_scope(run['id'], {'cluster_ids': [], 'rationale': 'No saved cluster was selected.'})
            self.assertEqual(run['basis'], 'hypothesis_only')
            self.assertEqual(run['coverage']['selected_items'], 0)

    def test_catalog_changes_block_begin_or_selection_with_clear_refresh_error(self):
        plan = self.prepare()
        run = self.begin(plan)
        self.capture('source-0', 'Changed after the plan was prepared', revision='2')
        with self.assertRaises(StaleProblemAnalysis):
            self.domain.freeze_scope(run['id'], {'cluster_ids': [self.root], 'rationale': 'Use the original catalog'})
        self.domain.update(run['id'], status='needs_refresh')
        with self.assertRaises(StaleProblemAnalysis):
            self.domain.begin(plan['id'], 'different-operation')
        self.assertIsNone(self.domain.get_run(run['id'])['packet'])

    def test_scoped_change_blocks_draft_and_unrelated_change_does_not(self):
        run = self.freeze()
        self.capture('source-3', 'An unrelated topic changed', revision='2')
        self.assertTrue(self.domain.status({'run_id': run['id']})['baseline_current'])
        self.capture('source-0', 'The selected evidence changed', revision='2')
        with self.assertRaises(StaleProblemAnalysis):
            self.domain.set_draft(run['id'], self.report(run))
        self.assertIsNone(self.domain.get_run(run['id'])['draft'])

    def test_changes_during_self_review_retain_report_and_draft_as_needs_refresh(self):
        run = self.freeze()
        drafted = self.domain.set_draft(run['id'], self.report(run))
        self.capture('source-1', 'Updated child evidence during review', revision='2')
        final = self.domain.save_result(run['id'], drafted['draft'])
        self.assertEqual(final['status'], 'needs_refresh')
        self.assertFalse(final['report_current'])
        self.assertEqual(final['draft'], drafted['draft'])
        self.assertEqual(final['report'], drafted['draft'])
        self.assertEqual(final['packet'], run['packet'])
        self.assertIn('prepare a fresh', final['error'])

    def test_completed_report_becomes_stale_without_rewriting_its_historical_content(self):
        run = self.freeze()
        report = self.report(run)
        self.domain.set_draft(run['id'], report)
        saved = self.domain.save_result(run['id'], report)
        self.capture('source-0', 'New source revision after completion', revision='2')
        status = self.domain.status({'action': 'status', 'run_id': run['id']})
        self.assertEqual(status['run']['status'], 'needs_refresh')
        self.assertFalse(status['run']['report_current'])
        self.assertEqual(status['run']['report'], report)
        self.assertEqual(self.domain.get_run(run['id']), saved, 'read-only freshness checks must not rewrite the stored report')

    def test_draft_and_final_replays_are_idempotent_and_immutable(self):
        run = self.freeze()
        report = self.report(run)
        drafted = self.domain.set_draft(run['id'], report)
        self.assertEqual(self.domain.set_draft(run['id'], report), drafted)
        with self.assertRaisesRegex(ValueError, 'immutable'):
            self.domain.set_draft(run['id'], {**report, 'problem_summary': 'Changed draft'})
        final = self.domain.save_result(run['id'], report)
        replay = self.domain.save_result(run['id'], report)
        self.assertEqual(replay['report'], final['report'])
        with self.assertRaisesRegex(ValueError, 'immutable'):
            self.domain.save_result(run['id'], {**report, 'problem_summary': 'Changed final'})
        with self.assertRaises(ValueError):
            self.domain.update(run['id'], status='drafting')

    def test_source_retirement_or_new_membership_invalidates_saved_analysis(self):
        run = self.freeze()
        report = self.report(run)
        self.domain.set_draft(run['id'], report)
        self.domain.save_result(run['id'], report)
        new = self.capture('new-member', 'New relevant saved evidence')
        self.mutate(CLUSTER, self.root, item_ids=[self.items[0]['id'], new['id']])
        self.assertFalse(self.domain.status({'run_id': run['id']})['baseline_current'])
        self.mutate(CLUSTER, self.root, status='archived')
        self.assertEqual(self.domain.status({'run_id': run['id']})['run']['status'], 'needs_refresh')

    def test_status_history_is_compact_and_latest_prepared_problem_survives_reopening(self):
        run = self.freeze()
        report = self.report(run)
        self.domain.set_draft(run['id'], report)
        self.domain.save_result(run['id'], report)
        new_plan = self.prepare(problem='A new problem to consider')
        status = self.domain.status()
        self.assertEqual(status['plan']['id'], new_plan['id'])
        self.assertEqual(status['run']['id'], run['id'])
        self.assertTrue(status['reports'][0]['has_report'])
        self.assertNotIn('packet', status['reports'][0])
        self.assertNotIn('report', status['reports'][0])
        self.assertEqual(status['citations'], run['citations'])
        self.assertEqual(self.domain.summary()['report_count'], 1)
        self.assertNotIn('Saved evidence', json.dumps(self.domain.summary()))

    def test_restart_interrupts_active_analysis_preserving_draft_and_operation_identity(self):
        run = self.freeze()
        drafted = self.domain.set_draft(run['id'], self.report(run))
        self.assertEqual(self.domain.summary()['active_run_id'], run['id'])
        self.assertEqual(self.domain.interrupt_runs()['run_ids'], [run['id']])
        reopened = self.domain.get_run(run['id'])
        self.assertEqual(reopened['status'], 'interrupted')
        self.assertEqual(reopened['draft'], drafted['draft'])
        self.assertIsNone(self.domain.summary()['active_run_id'])
        replay = self.domain.begin(run['plan_id'], run['operation_id'])
        self.assertFalse(replay['dispatch'])
        self.assertEqual(replay['run']['status'], 'interrupted')
        self.assertEqual(self.domain.interrupt_runs()['interrupted'], 0)


if __name__ == '__main__':
    unittest.main()
