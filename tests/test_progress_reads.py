"""Progress polling stays read-only and works while a real writer is active."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backend.brain import Brain
from backend.brain_recovery import BrainRecovery
from backend.brain_runtime import BrainRunner
from backend.discovery import Discovery
from backend.initialization import Initialization
from backend.initialization_runner import knowledge_stats
from backend.maintenance import Maintenance
from backend.problem_analysis import ProblemAnalysis
from backend.store import Store


class ProgressReadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name)
        self.brain = Brain(self.store)
        self.maintenance = Maintenance(self.store)
        self.initialization = Initialization(self.store)
        self.discovery = Discovery(self.store)
        self.analysis = ProblemAnalysis(self.store)
        self.recovery = BrainRecovery(self.store, SimpleNamespace())
        self.runner = BrainRunner(self.store, SimpleNamespace(), transport=SimpleNamespace())

    def snapshot(self):
        with self.store.read() as db:
            return {'records': [tuple(row) for row in db.execute('SELECT kind,id,body FROM records ORDER BY kind,id')],
                    'settings': [tuple(row) for row in db.execute('SELECT id,body FROM settings ORDER BY id')]}

    def with_writer_held(self, operation):
        # This is a separate SQLite connection, not a mocked lock. The read must
        # finish before rollback; BEGIN IMMEDIATE readers would wait and fail.
        writer = sqlite3.connect(self.store.path, timeout=.1, isolation_level=None)
        writer.execute('BEGIN IMMEDIATE')
        writer.execute("INSERT OR REPLACE INTO settings VALUES('uncommitted-read-test',?)", ('{"private":"not committed"}',))
        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(operation)
        try:
            return future.result(timeout=2)
        finally:
            writer.rollback()
            writer.close()
            pool.shutdown(wait=True)

    def seed_progress(self):
        items = self.brain.capture({'items': [{'key': 'note:progress', 'title': 'Inference memory',
            'text': 'Memory pressure affects inference and needs measurement.', 'revision': '1'}]})['items']
        self.brain.apply_analysis({'clusters': [{'key': 'memory', 'title': 'Inference memory', 'summary': 'Serving memory',
            'parent_key': None, 'item_ids': [items[0]['id']]}], 'links': []}, items)
        cluster = self.brain.state()['clusters'][0]
        self.brain.set_runtime({'status': 'running', 'phase': 'Committed progress'})
        initial = self.initialization.start('initial-progress', 14400)
        discovery_plan = self.discovery.plan({'cluster_id': cluster['id'], 'public_topic': 'Inference memory'})
        discovery_run = self.discovery.begin(discovery_plan['id'], 'discovery-progress')['run']
        analysis_plan = self.analysis.prepare({'problem': 'How can we measure inference memory?', 'cluster_id': cluster['id']})
        analysis_run = self.analysis.begin(analysis_plan['id'], 'analysis-progress')['run']
        slot = 'personal-hub-brain-progress'
        self.recovery.prepare(slot, 'Exact app-owned evidence prompt')
        claim = self.maintenance.claim_brain(slot, slot)
        self.recovery.claimed(slot, claim)
        self.recovery.launched(slot)
        return initial, discovery_plan, discovery_run, analysis_plan, analysis_run

    def all_progress_reads(self, seed=None):
        result = {'configuration': self.brain.configuration(), 'brain': self.brain.state(),
                  'model_input': self.brain.model_input(include_current=True), 'initialization': self.initialization.state(),
                  'stats': knowledge_stats(self.store), 'maintenance_settings': self.maintenance.settings(),
                  'maintenance': self.maintenance.state(), 'discovery': self.discovery.status(),
                  'discovery_summary': self.discovery.summary(), 'analysis': self.analysis.status(),
                  'analysis_summary': self.analysis.summary(), 'recovery': self.recovery.metadata(),
                  'recovery_snapshot': self.recovery._snapshot(), 'full_state': asyncio.run(self.runner.state())}
        if seed:
            initial, dp, dr, ap, ar = seed
            result.update(initial_get=self.initialization.get(initial['id']),
                          discovery_plan=self.discovery.get_plan(dp['id']), discovery_run=self.discovery.get_run(dr['id']),
                          discovery_operation=self.discovery.find_operation('discovery-progress', dp['id']),
                          analysis_plan=self.analysis.get_plan(ap['id']), analysis_run=self.analysis.get_run(ar['id']),
                          analysis_operation=self.analysis.find_operation('analysis-progress', ap['id']))
        return result

    def test_full_state_and_progress_readers_finish_while_writer_holds_database(self):
        seed = self.seed_progress()
        before = self.snapshot()
        result = self.with_writer_held(lambda: self.all_progress_reads(seed))
        self.assertEqual(result['brain']['runtime']['phase'], 'Committed progress')
        self.assertEqual(result['full_state']['runtime']['phase'], 'Committed progress')
        self.assertEqual(result['stats'], {'total': 1, 'analyzed': 1, 'pending': 0, 'clusters': 1, 'links': 0})
        self.assertEqual(result['initial_get']['remaining_seconds'], 14400)
        self.assertEqual(result['maintenance']['days']['dreaming']['charged_seconds'], 120)
        self.assertEqual(len(result['maintenance']['active']), 1)
        self.assertEqual(result['recovery']['active_reservations'], 1)
        self.assertEqual(result['discovery_operation']['id'], seed[2]['id'])
        self.assertEqual(result['analysis_operation']['id'], seed[4]['id'])
        self.assertEqual(self.snapshot(), before, 'polling must not alter ledgers, reports, settings or recovery records')

    def test_fresh_account_progress_defaults_are_available_without_inserting_settings_or_ledgers(self):
        before = self.snapshot()
        result = self.with_writer_held(self.all_progress_reads)
        self.assertEqual(result['maintenance_settings']['dreaming']['budget_seconds'], 1800)
        self.assertEqual(result['maintenance']['days']['dreaming']['charged_seconds'], 0)
        self.assertEqual(result['full_state']['budget']['remaining_seconds'], 1800)
        self.assertEqual(result['stats']['total'], 0)
        self.assertIsNone(result['initialization']['active'])
        self.assertEqual(result['discovery']['pending_count'], 0)
        self.assertIsNone(result['analysis']['run'])
        self.assertTrue(result['recovery']['clear_fence'])
        self.assertEqual(self.snapshot(), before)
        with self.store.read() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM settings WHERE id='maintenance-config'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM records WHERE kind IN ('maintenance-day','maintenance-lease')").fetchone()[0], 0)

    def test_configuration_uses_no_knowledge_body_queries_and_returns_independent_defaults(self):
        with patch.object(self.store, '_list', side_effect=AssertionError('Configuration loaded source bodies')):
            config = self.with_writer_held(self.brain.configuration)
            config['native_cursor']['artifacts'] = 999
            self.assertEqual(self.brain.configuration()['native_cursor']['artifacts'], 0)
        self.assertTrue(config['memories'])

    def test_first_actual_maintenance_mutation_persists_defaults_and_budget_normally(self):
        self.maintenance.settings()
        self.maintenance.state()
        with self.store.read() as db:
            self.assertIsNone(db.execute("SELECT body FROM settings WHERE id='maintenance-config'").fetchone())
        configured = self.maintenance.settings({'dreaming': {'budget_seconds': 600}})
        self.assertEqual(configured['dreaming']['budget_seconds'], 600)
        self.assertEqual(self.maintenance.settings()['cleaning']['budget_seconds'], 1800)
        key = 'personal-hub-brain-first-mutation'
        claim = self.maintenance.claim_brain(key, key)
        self.assertTrue(claim['dispatch'])
        self.assertEqual(self.maintenance.state()['days']['dreaming']['charged_seconds'], 120)
        with self.store.read() as db:
            stored = json.loads(db.execute("SELECT body FROM settings WHERE id='maintenance-config'").fetchone()[0])
        self.assertEqual(stored['dreaming']['budget_seconds'], 600)


if __name__ == '__main__':
    unittest.main()
