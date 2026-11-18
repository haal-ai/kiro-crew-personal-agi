import asyncio
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from backend.brain import Brain, CLUSTER, ITEM
from backend.brain_runtime import BrainRunner
from backend.lifecycle_history import LifecycleHistory, HISTORY, PLAN, RUN, REVISION, STAGES
from backend.lifecycle_canvas import publication
from backend.maintenance import Maintenance
from backend.store import Store


def report(plan, title='Original request'):
    citation = plan['packet']['items'][0]['id']
    event = {'date': '2026-01-01', 'title': title, 'text': 'The source records the original request.',
             'status': 'requested', 'citations': [citation]}
    return {'summary': 'Evidence-grounded example lifecycle.', 'original_intent': [event], 'milestones': [],
            'decisions': [], 'issues': [{'title': 'Unresolved issue', 'date': None, 'problem': 'A reported issue remains.',
                                      'attempts': [{**event, 'status': 'attempted'}], 'outcomes': [],
                                      'gaps': ['No verified fix was supplied.'], 'citations': [citation]}],
            'knowledge_changes': [], 'contradictions': [], 'gaps': ['Final acceptance is unknown.'],
            'review_notes': ['Self-reviewed against the same packet.']}


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / 'account-a')
        self.brain = Brain(self.store)
        self.domain = LifecycleHistory(self.store)
        self.item = self.capture()
        with self.store.db() as db:
            self.store._put(db, CLUSTER, {'id': 'root', 'key': 'root', 'title': 'Sample app', 'parent_id': None,
                                        'status': 'active', 'item_ids': [self.item['id']]})
            self.store._put(db, CLUSTER, {'id': 'child', 'key': 'child', 'title': 'Sample part', 'parent_id': 'root',
                                        'status': 'active', 'item_ids': [self.item['id']]})

    def capture(self, text='On 2026-01-01 the user requested the sample app.', revision='1', **patch):
        return self.brain.capture({'items': [{'key': 'session:chat-123', 'title': 'Sample app original',
                                             'kind': 'session', 'text': text, 'revision': revision,
                                             'url': '/sessions/chat-123',
                                             'origin': {'app': 'sample-app', 'source_session': 'dashboard_chat-123'}, **patch}]})['items'][0]

    def prepare(self, kind='application', target='sample-app'):
        return self.domain.prepare({'target_type': kind, 'target_id': target})

    def save(self, plan=None, operation='one', value=None):
        plan = plan or self.prepare()
        run = self.domain.begin(plan['id'], operation)['run']
        value = value or report(plan)
        self.domain.set_draft(run['id'], value)
        return self.domain.save_result(run['id'], value), run, plan

    def test_application_cluster_subcluster_and_unknown_hierarchy(self):
        for kind, target in [('application', 'sample-app'), ('cluster', 'root'), ('subcluster', 'child')]:
            with self.subTest(kind=kind):
                plan = self.prepare(kind, target)
                self.assertTrue(plan['packet']['items'])
                self.assertEqual(plan['target']['type'], kind)
        for kind, target in [('cluster', 'child'), ('subcluster', 'root'), ('cluster', 'missing')]:
            with self.assertRaises(ValueError):
                self.prepare(kind, target)

    def test_no_inference_preparation_and_no_unsupported_empty_history(self):
        plan = self.prepare('application', 'no-such-app')
        self.assertEqual(plan['packet']['items'], [])
        with self.assertRaisesRegex(ValueError, 'Capture readable'):
            self.domain.begin(plan['id'], 'empty')
        self.assertEqual(self.domain.status()['runs'], [])

    def test_source_versions_and_duplicate_conversation_lineage(self):
        self.capture('The sample app implementation was reported on 2026-02-01.', '2')
        self.brain.capture({'items': [{'key': 'copy:original', 'title': 'Sample app copy', 'kind': 'session',
                                      'text': 'Copied excerpt', 'origin': {'source_session': 'dashboard:chat-123'}}]})
        packet = self.prepare()['packet']
        self.assertEqual(packet['coverage']['source_versions'], 3)
        self.assertEqual(len({i['corroboration_group'] for i in packet['items']}), 1)
        self.assertEqual(len({i['id'] for i in packet['items']}), 3)
        self.assertTrue(all(i['captured_at'] for i in packet['items']))
        self.assertTrue(all(i['source_date'] is None for i in packet['items']))

    def test_invalid_citations_dates_and_stages_fail_closed(self):
        plan = self.prepare()
        for patch in ({'citations': ['foreign-account-item@1:fake']}, {'citations': []},
                      {'status': 'done'}, {'date': 'yesterday'}, {'date': '2026-02-30'}):
            value = report(plan)
            value['original_intent'][0].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.domain.validate(value, plan['packet'])
        for stage in STAGES:
            value = report(plan)
            value['original_intent'][0]['status'] = stage
            self.assertEqual(self.domain.validate(value, plan['packet'])['original_intent'][0]['status'], stage)

    def test_earliest_source_version_and_each_versions_origin_are_preserved(self):
        for n in range(2, 6):
            self.capture('Request version ' + str(n), str(n),
                         origin={'app': 'sample-app', 'source_session': 'chat-' + str(n)})
        items = self.prepare()['packet']['items']
        self.assertEqual([i['version'] for i in items], [1, 4, 5])
        self.assertEqual(items[0]['origin']['source_session'], 'dashboard_chat-123')
        self.assertEqual(items[-1]['origin']['source_session'], 'chat-5')

    def test_disabled_conversation_scope_cannot_be_read_through_lifecycle(self):
        self.brain.configure({'sessions': False})
        plan = self.prepare()
        self.assertEqual(plan['packet']['items'], [])

    def test_revision_update_preserves_earlier_bytes_and_records_change(self):
        first, _, _ = self.save()
        saved = json.dumps(first, sort_keys=True)
        self.capture('The user requested another feature on 2026-02-01.', '2')
        stale = self.domain.status({'history_id': first['history_id']})
        self.assertFalse(stale['evidence_current'])
        plan = self.prepare()
        second, _, _ = self.save(plan, 'two', report(plan, 'Updated understanding'))
        self.assertEqual(second['number'], 2)
        self.assertEqual(second['previous_revision_id'], first['id'])
        self.assertIn('original_intent', second['changes']['changed_sections'])
        self.assertTrue(second['changes']['added_citations'])
        earlier = self.domain.status({'history_id': first['history_id'], 'revision_id': first['id']})['revision']
        self.assertEqual(json.dumps(earlier, sort_keys=True), saved)
        reopened = LifecycleHistory(Store(self.store.path.parent))
        self.assertEqual(len(reopened.status({'history_id': first['history_id']})['revisions']), 2)

    def test_idempotent_operations_and_immutable_reports(self):
        revision, run, plan = self.save()
        self.assertFalse(self.domain.begin(plan['id'], 'one')['dispatch'])
        self.assertEqual(self.domain.save_result(run['id'], report(plan)), revision)
        with self.assertRaisesRegex(ValueError, 'immutable'):
            self.domain.save_result(run['id'], report(plan, 'Altered old revision'))
        with self.assertRaises(ValueError):
            self.domain.find_operation('one', 'other-plan')

    def test_account_isolation_and_revision_binding(self):
        revision, _, _ = self.save()
        other = LifecycleHistory(Store(Path(self.tmp.name) / 'account-b'))
        self.assertEqual(other.status()['histories'], [])
        with self.assertRaises(ValueError):
            other.status({'history_id': revision['history_id']})
        with self.assertRaises(ValueError):
            self.domain.status({'history_id': revision['history_id'], 'revision_id': 'other-revision'})

    def test_evidence_change_during_run_never_overwrites_or_saves_stale_result(self):
        first, _, _ = self.save()
        plan = self.prepare()
        run = self.domain.begin(plan['id'], 'two')['run']
        self.domain.set_draft(run['id'], report(plan))
        self.capture('Changed while generating', '2')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.domain.save_result(run['id'], report(plan))
        self.assertEqual(self.domain.status({'history_id': first['history_id']})['history']['revision_ids'], [first['id']])

    def test_frozen_packet_tampering_is_rejected(self):
        plan = self.prepare()
        run = self.domain.begin(plan['id'], 'one')['run']
        with self.store.db() as db:
            plan['packet']['items'][0]['text'] = 'Tampered'
            self.store._put(db, PLAN, plan)
        with self.assertRaisesRegex(ValueError, 'packet'):
            self.domain.set_draft(run['id'], report(plan))

    def test_canvas_is_interactive_source_with_exact_frozen_citations_and_no_aliases(self):
        revision, _, _ = self.save()
        value = publication(self.domain, {'action': 'canvas_source', 'history_id': revision['history_id'], 'revision_id': revision['id']})
        self.assertIn('from "crew/canvas"', value['source'])
        self.assertNotIn(' as ', value['source'].splitlines()[0])
        self.assertIn('HistoryTable', value['source'])
        self.assertIn(revision['packet']['items'][0]['id'], value['source'])
        self.assertIn("['History','Issues','Changes','Evidence']", value['source'])
        self.assertNotIn('<!doctype html>', value['source'].lower())
        self.capture('Later evidence', '2')
        stale = publication(self.domain, {'action': 'canvas_source', 'history_id': revision['history_id'], 'revision_id': revision['id']})
        self.assertFalse(stale['evidence_current'])
        self.assertEqual(stale['source_digest'], value['source_digest'], 'immutable Canvas publication is deterministic after source changes')


class Transport:
    def __init__(self, payload, settled=True):
        self.payload, self.settled, self.launches, self.releases = payload, settled, 0, 0
    async def open(self, key): pass
    async def launch(self, key, prompt): self.launches += 1; return {'key': key, 'prompt': prompt}
    async def result(self, handle): await asyncio.sleep(.01); return copy.deepcopy(self.payload)
    async def cancel(self, key): return self.settled
    async def release(self, key): self.releases += 1


class LifecycleRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name))
        Brain(self.store).capture({'items': [{'key': 'artifact:example', 'title': 'Sample app', 'text': 'Original request.',
                                              'origin': {'app': 'sample-app'}}]})
        self.domain = LifecycleHistory(self.store)
        self.plan = self.domain.prepare({'target_type': 'application', 'target_id': 'sample-app'})

    async def test_shared_native_lane_completes_two_calls_without_initialization_bank(self):
        transport = Transport(report(self.plan))
        runner = BrainRunner(self.store, SimpleNamespace(), transport)
        data = {'action': 'start', 'plan_id': self.plan['id'], 'operation_id': 'run-one'}
        result = await runner.lifecycle_history.action(data)
        await runner.task
        self.assertEqual(self.domain.get_run(result['run']['id'])['status'], 'completed')
        self.assertEqual(transport.launches, 2)
        state = Maintenance(self.store).state()
        self.assertEqual(state['active'], [])
        self.assertEqual(state['days']['dreaming']['steps'], 2)
        await runner.lifecycle_history.action(data)
        self.assertEqual(transport.launches, 2)

    async def test_unconfirmed_native_termination_fences_next_lifecycle(self):
        transport = Transport(report(self.plan), settled=False)
        runner = BrainRunner(self.store, SimpleNamespace(), transport)
        result = await runner.lifecycle_history.action({'action': 'start', 'plan_id': self.plan['id'], 'operation_id': 'run-one'})
        await runner.task
        self.assertTrue(runner.fenced)
        self.assertEqual(self.domain.get_run(result['run']['id'])['status'], 'interrupted')
        self.assertTrue(Maintenance(self.store).state()['active'])
        self.assertEqual(transport.releases, 0)

    async def test_allowance_refusal_does_not_dispatch(self):
        transport = Transport(report(self.plan))
        runner = BrainRunner(self.store, SimpleNamespace(), transport)
        async def low(): return {'remaining_seconds': 200, 'paused': False}
        runner.daily_budget = low
        with self.assertRaisesRegex(ValueError, 'four minutes'):
            await runner.lifecycle_history.action({'action': 'start', 'plan_id': self.plan['id'], 'operation_id': 'one'})
        self.assertEqual(transport.launches, 0)

    async def test_stop_settles_native_work_and_never_saves_a_revision(self):
        entered = asyncio.Event()
        class SlowTransport(Transport):
            async def result(self, handle):
                entered.set()
                await asyncio.sleep(30)
                return self.payload
        transport = SlowTransport(report(self.plan))
        runner = BrainRunner(self.store, SimpleNamespace(), transport)
        result = await runner.lifecycle_history.action({'action': 'start', 'plan_id': self.plan['id'], 'operation_id': 'stop-me'})
        await asyncio.wait_for(entered.wait(), 3)
        await runner.lifecycle_history.action({'action': 'stop', 'run_id': result['run']['id']})
        await asyncio.wait_for(runner.task, 3)
        self.assertEqual(self.domain.get_run(result['run']['id'])['status'], 'stopped')
        self.assertEqual(self.domain.status({'history_id': self.plan['history_id']})['revisions'], [])
        self.assertEqual(Maintenance(self.store).state()['active'], [])
        self.assertGreater(transport.releases, 0)

    async def test_initialization_retains_priority_without_dispatching_lifecycle(self):
        transport = Transport(report(self.plan))
        runner = BrainRunner(self.store, SimpleNamespace(), transport)
        async def collecting(): return {'status': 'collecting'}
        runner.initialization.current = collecting
        with self.assertRaisesRegex(ValueError, 'Initialization is running'):
            await runner.lifecycle_history.action({'action': 'start', 'plan_id': self.plan['id'], 'operation_id': 'later'})
        self.assertEqual(transport.launches, 0)
        self.assertEqual(self.domain.status()['runs'], [])
