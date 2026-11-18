"""Problem-analysis orchestration with local fixtures; no live inference or tools."""
import asyncio
import copy
import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from backend.brain_runtime import AllowancePaused
from backend.problem_analysis_runner import ProblemAnalysisController, bounded_json
from backend.store import Store


def report(source='item-1', *, reviewed=False):
    return {
        'problem_summary': 'Reduce inference memory pressure without losing required capacity.',
        'assessment': [{'text': 'A saved source describes memory pressure.', 'citations': [source]}],
        'assumptions': ['The deployment constraints must be measured before adopting a change.'],
        'options': [{'title': 'Measure and tune', 'approach': 'Measure the workload before tuning.',
                     'advantages': ['Ground decisions in the actual workload.'],
                     'tradeoffs': ['Measurement takes time.'], 'citations': [source]}],
        'recommendation': {'approach': 'Start with a bounded measurement.',
                           'rationale': 'Validate the relevant constraints before choosing a change.',
                           'citations': [source]},
        'plan': [{'step': 'Measure a representative workload.', 'deliverable': 'A measurement record.',
                  'validation': 'Confirm the observed memory limit.', 'citations': [source]}],
        'risks': [{'risk': 'The saved source may not describe the current deployment.',
                   'mitigation': 'Validate against the actual workload.', 'citations': [source]}],
        'gaps': ['No measurement of the current deployment is available.'],
        'questions': ['What workload and capacity must the deployment support?'],
        'review_notes': ['Same-model review retained the measurement limitation.'] if reviewed else [],
    }


class FakeProblemAnalysis:
    """A controlled domain boundary, so orchestration failures are observable."""
    def __init__(self):
        self.plans = {}; self.runs = {}; self.operations = {}; self.calls = []
        self.freeze_error = None; self.draft_error = None; self.final_stale = False
        self.packet = {'clusters': [{'id': 'cluster-1', 'title': 'Inference'}],
                       'items': [{'id': 'item-1', 'text': 'Retained memory is a source assertion.',
                                  'origin': {'source_type': 'native_memory', 'source_session': 'session-1'}}],
                       'scope_cluster_ids': ['cluster-1'], 'coverage': {'truncated': True}}

    def prepare(self, data):
        self.calls.append('prepare')
        plan = {'id': 'plan-1', 'problem': data['problem'], 'cluster_id': data.get('cluster_id'),
                'catalog': [{'id': 'cluster-1', 'title': 'Inference', 'summary': 'Memory tradeoffs'}],
                'coverage': {'catalog_clusters': 1}}
        self.plans[plan['id']] = plan
        return copy.deepcopy(plan)

    def find_operation(self, operation_id, plan_id):
        ident = self.operations.get(operation_id)
        if ident:
            if self.runs[ident]['plan_id'] != plan_id: raise ValueError('Operation belongs to another plan')
            return self.get_run(ident)
        return None

    def begin(self, plan_id, operation_id):
        self.calls.append('begin')
        existing = self.find_operation(operation_id, plan_id)
        if existing: return {'run': existing, 'dispatch': False}
        run = {'id': 'analysis-' + str(len(self.runs) + 1), 'plan_id': plan_id,
               'status': 'ready', 'coverage': None, 'report': None}
        self.operations[operation_id] = run['id']; self.runs[run['id']] = run
        return {'run': copy.deepcopy(run), 'dispatch': True}

    def get_plan(self, ident): return copy.deepcopy(self.plans[ident])
    def get_run(self, ident): return copy.deepcopy(self.runs[ident])
    def update(self, ident, **changes):
        self.calls.append(('update', changes.get('status')))
        self.runs[ident].update(copy.deepcopy(changes)); return self.get_run(ident)

    def freeze_scope(self, ident, selection):
        self.calls.append('freeze_scope')
        if self.freeze_error: raise self.freeze_error
        if (not isinstance(selection, dict) or set(selection) != {'cluster_ids', 'rationale'} or
                set(selection['cluster_ids']) - {'cluster-1'}):
            raise ValueError('Unknown selected knowledge cluster')
        return self.update(ident, packet=self.packet)

    def validate(self, value):
        if not isinstance(value, dict) or set(value) != set(report()):
            raise ValueError('Invalid report schema')
        def visit(child):
            if isinstance(child, dict):
                if set(child.get('citations', [])) - {'item-1'}: raise ValueError('Unknown citation')
                for value in child.values(): visit(value)
            elif isinstance(child, list):
                for value in child: visit(value)
        visit(value)

    def set_draft(self, ident, value):
        self.calls.append('set_draft')
        if self.draft_error: raise self.draft_error
        self.validate(value)
        validated = copy.deepcopy(value)
        validated['review_notes'].append('Validated domain draft.')
        return self.update(ident, draft=validated)

    def save_result(self, ident, value):
        self.calls.append('save_result'); self.validate(value)
        return self.update(ident, report=value,
                           status='needs_refresh' if self.final_stale else 'completed')

    def status(self, data):
        ident = data.get('run_id') or next(reversed(self.runs), None)
        return {'run': self.get_run(ident) if ident in self.runs else None}


class ControllerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.domain = FakeProblemAnalysis(); self.prompts = []; self.infer_options = []
        self.results = [{'cluster_ids': ['cluster-1'], 'rationale': 'Relevant saved memory context'},
                        report(), report(reviewed=True)]
        self.runtime_updates = []
        self.runner = SimpleNamespace(store=Store(self.tmp.name), start_lock=asyncio.Lock(), task=None,
            stop_event=asyncio.Event(), fenced=False, problem_analysis_id=None,
            initialization=SimpleNamespace(current=AsyncMock(return_value=None)),
            daily_budget=AsyncMock(return_value={'remaining_seconds': 1800, 'paused': False}),
            brain=SimpleNamespace(state=lambda: {'config': {'enabled': False}}))
        async def io(fn, *args, **kwargs): return fn(*args, **kwargs)
        async def runtime(**changes): self.runtime_updates.append(changes)
        async def infer(prompt, **kwargs):
            self.prompts.append(prompt); self.infer_options.append(kwargs)
            if kwargs.get('on_prepared'):
                await kwargs['on_prepared']('personal-hub-brain-test-' + str(len(self.prompts)))
            result = self.results.pop(0)
            if isinstance(result, BaseException): raise result
            return copy.deepcopy(result)
        self.runner.io = io; self.runner.runtime = runtime; self.runner.infer = infer
        self.controller = object.__new__(ProblemAnalysisController)
        self.controller.runner = self.runner; self.controller.domain = self.domain
        self.plan = self.domain.prepare({'problem': 'How can we reduce inference memory pressure?'})

    async def asyncTearDown(self):
        if self.runner.task and not self.runner.task.done():
            self.runner.stop_event.set()
            try: await asyncio.wait_for(self.runner.task, 2)
            except asyncio.CancelledError: pass

    async def start(self, **changes):
        return await self.controller.action({'action': 'start', 'plan_id': self.plan['id'],
                                             'operation_id': 'click-1', **changes})

    async def settled(self):
        await asyncio.wait_for(self.runner.task, 2)
        return next(iter(self.domain.runs.values()))

    async def test_prepare_saves_problem_during_initialization_without_inference(self):
        self.runner.initialization.current.return_value = {'status': 'running'}
        self.runner.daily_budget.return_value = {'remaining_seconds': 0, 'paused': True}
        reply = await self.controller.action({'action': 'prepare', 'problem': 'A new saved problem'})
        self.assertEqual(reply['plan']['problem'], 'A new saved problem')
        self.assertEqual(self.prompts, [])
        self.assertIsNone(self.runner.task)

    async def test_initialization_active_task_and_fence_block_before_run_creation(self):
        for status in ('collecting', 'running'):
            self.runner.initialization.current.return_value = {'status': status}
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, 'Initialization'):
                await self.start()
        self.runner.initialization.current.return_value = None; self.runner.fenced = True
        with self.assertRaisesRegex(ValueError, 'interrupted'): await self.start()
        self.runner.fenced = False
        waiter = asyncio.Event(); self.runner.task = asyncio.create_task(waiter.wait())
        try:
            with self.assertRaisesRegex(ValueError, 'current knowledge task'): await self.start()
        finally:
            waiter.set(); await self.runner.task
        self.assertEqual(self.domain.runs, {}); self.assertEqual(self.prompts, [])

    async def test_six_minute_start_reservation_requirement_and_disabled_daily_mode(self):
        for remaining, paused in ((0, False), (359, False), (1800, True)):
            self.runner.daily_budget.return_value = {'remaining_seconds': remaining, 'paused': paused}
            with self.subTest(remaining=remaining, paused=paused), self.assertRaisesRegex(ValueError, 'allowance'):
                await self.start()
        self.assertEqual(self.domain.runs, {}); self.assertEqual(self.prompts, [])
        self.runner.daily_budget.return_value = {'remaining_seconds': 360, 'paused': False}
        await self.start(); saved = await self.settled()
        self.assertEqual(saved['status'], 'completed')

    async def test_three_native_passes_share_exact_frozen_packet_and_validated_draft(self):
        await self.start(); saved = await self.settled()
        self.assertEqual(saved['status'], 'completed')
        self.assertEqual(saved['report'], report(reviewed=True))
        self.assertEqual(len(self.prompts), 3)
        draft_packet = json.loads(self.prompts[1].split('\n', 1)[1])
        review_packet = json.loads(self.prompts[2].split('\n', 1)[1].split('\nDRAFT_REPORT: ', 1)[0])
        self.assertEqual(draft_packet, review_packet)
        self.assertEqual(draft_packet['FROZEN_PACKET'], self.domain.packet)
        reviewed_draft = json.loads(self.prompts[2].split('\nDRAFT_REPORT: ', 1)[1])
        self.assertIn('Validated domain draft.', reviewed_draft['review_notes'])
        self.assertIn('same configured model, not an independent reviewer', self.prompts[2])
        self.assertIn('not independent corroboration', self.prompts[1])
        self.assertNotIn('Retained memory is a source assertion.', self.prompts[0])
        self.assertTrue(all(set(options) == {'on_prepared'} for options in self.infer_options))
        self.assertEqual(saved['native_slot'], 'personal-hub-brain-test-3')
        self.assertEqual(self.domain.calls.count('set_draft'), 1)
        self.assertEqual(self.domain.calls.count('save_result'), 1)
        self.assertIsNone(self.runner.problem_analysis_id)
        self.assertIsNone(self.runtime_updates[-1]['problem_analysis_id'])

    async def test_duplicate_operation_never_replays_after_budget_or_task_changes(self):
        first = await self.start()
        task = self.runner.task
        again = await self.start()
        self.assertEqual(first['run']['id'], again['run']['id']); self.assertIs(self.runner.task, task)
        await self.settled()
        self.runner.daily_budget.return_value = {'remaining_seconds': 0, 'paused': True}
        self.runner.fenced = True
        self.assertEqual((await self.start())['run']['id'], first['run']['id'])
        self.assertEqual(len(self.prompts), 3); self.assertEqual(len(self.domain.runs), 1)

    async def test_selector_cannot_supply_foreign_cluster_or_skip_domain_scope_validation(self):
        self.results[0] = {'cluster_ids': ['foreign-cluster'], 'rationale': 'Untrusted selection'}
        await self.start(); saved = await self.settled()
        self.assertEqual(saved['status'], 'failed'); self.assertIsNone(saved['report'])
        self.assertEqual(len(self.prompts), 1)

    async def test_invalid_draft_stops_before_review_and_foreign_final_citation_is_not_saved(self):
        self.results[1]['assessment'][0]['citations'] = ['foreign-source']
        await self.start(); saved = await self.settled()
        self.assertEqual(saved['status'], 'failed'); self.assertIsNone(saved['report'])
        self.assertEqual(len(self.prompts), 2)

    async def test_invalid_final_report_retains_draft_but_is_not_published(self):
        self.results[2]['recommendation']['citations'] = ['foreign-source']
        await self.start(); saved = await self.settled()
        self.assertEqual(saved['status'], 'failed'); self.assertIsNone(saved['report'])
        self.assertTrue(saved.get('draft')); self.assertEqual(len(self.prompts), 3)

    async def test_stale_freeze_or_draft_requires_refresh_without_more_inference(self):
        from backend.problem_analysis import StaleProblemAnalysis
        self.domain.freeze_error = StaleProblemAnalysis('Knowledge changed; prepare a fresh problem analysis.')
        await self.start(); saved = await self.settled()
        self.assertEqual(saved['status'], 'needs_refresh'); self.assertEqual(len(self.prompts), 1)

    async def test_valid_final_report_marked_stale_by_domain_is_retained_as_historical(self):
        self.domain.final_stale = True
        await self.start(); saved = await self.settled()
        self.assertEqual(saved['status'], 'needs_refresh'); self.assertEqual(saved['report'], report(reviewed=True))

    async def test_allowance_pause_and_long_error_are_saved_without_fake_completion(self):
        self.results[0] = AllowancePaused('Daily allowance is paused')
        await self.start(); saved = await self.settled()
        self.assertEqual(saved['status'], 'paused_budget'); self.assertIsNone(saved['report'])
        self.results = [ValueError('x' * 4000)]
        await self.start(operation_id='new-click'); saved = list(self.domain.runs.values())[-1]
        await self.settled()
        self.assertEqual(saved['status'], 'failed'); self.assertEqual(len(saved['error']), 2000)

    async def test_confirmed_user_stop_is_stopped_and_unknown_native_stop_is_interrupted(self):
        started = asyncio.Event()
        async def infer(prompt, **kwargs):
            started.set(); await self.runner.stop_event.wait()
            raise TimeoutError('Stopped by user')
        self.runner.infer = infer
        first = await self.start(); await asyncio.wait_for(started.wait(), 2)
        await self.controller.action({'action': 'stop', 'run_id': first['run']['id']})
        saved = await self.settled()
        self.assertEqual(saved['status'], 'stopped'); self.assertIsNone(saved['error'])
        started.clear()
        second = await self.start(operation_id='another-click'); await asyncio.wait_for(started.wait(), 2)
        self.runner.fenced = True
        await self.controller.action({'action': 'stop', 'run_id': second['run']['id']})
        await self.settled(); saved = self.domain.get_run(second['run']['id'])
        self.assertEqual(saved['status'], 'interrupted'); self.assertTrue(self.runner.fenced)
        self.assertEqual(self.runtime_updates[-1]['status'], 'interrupted')

    async def test_empty_stop_target_does_not_stop_another_shared_task(self):
        self.domain.runs.clear()
        reply = await self.controller.action({'action': 'stop'})
        self.assertIsNone(reply['run']); self.assertFalse(self.runner.stop_event.is_set())

    def test_prompt_payload_is_bounded_without_truncating_citation_identities(self):
        with self.assertRaises(ValueError): bounded_json({'source': 'x' * 100}, 20, 'Evidence')
        self.assertEqual(json.loads(bounded_json({'id': 'source-1'}, 100, 'Evidence')), {'id': 'source-1'})


class PersistedControllerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from backend.brain import Brain
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name); self.brain = Brain(self.store); self.brain.configure({})
        self.brain.capture({'items': [{'key': 'memory:inference', 'title': 'Inference memory note',
            'text': 'A retained assertion describes inference memory pressure; it needs workload validation.',
            'kind': 'memory', 'origin': {'source_type': 'native_memory', 'source_session': 'session-1',
                                        'memory_record_id': 'memory-1', 'memory_store': 'architect'}}]})
        self.items = self.brain.state()['items']; self.item = self.items[0]
        self.brain.apply_analysis({'clusters': [{'key': 'inference', 'title': 'Inference memory',
            'summary': 'Saved assertions about inference memory.', 'parent_key': None,
            'item_ids': [self.item['id']]}], 'links': [], 'summary': 'Organized saved evidence.', 'gaps': []}, self.items)
        self.cluster = self.brain.state()['clusters'][0]

    async def test_real_three_pass_domain_flow_keeps_evidence_unchanged_and_is_durable(self):
        from backend.brain_runtime import BrainRunner
        from backend.problem_analysis import ProblemAnalysis
        from tests.test_brain_runtime import Transport
        results = [{'cluster_ids': [self.cluster['id']], 'rationale': 'Memory constraints inform this problem.'},
                   report(self.item['id']), report(self.item['id'], reviewed=True)]
        native = Transport(lambda prompt: copy.deepcopy(results.pop(0)))
        runner = BrainRunner(self.store, SimpleNamespace(), native)
        controller = ProblemAnalysisController(runner)
        prepared = await controller.action({'action': 'prepare',
            'problem': 'How can we reduce inference memory pressure?', 'cluster_id': self.cluster['id']})
        plan = prepared['plan']
        before = self.brain.state()
        reply = await controller.action({'action': 'start', 'plan_id': plan['id'], 'operation_id': 'real-click'})
        await asyncio.wait_for(runner.task, 5)
        saved = controller.domain.get_run(reply['run']['id'])
        self.assertEqual(saved['status'], 'completed')
        self.assertEqual(saved['report'], report(self.item['id'], reviewed=True))
        self.assertTrue(saved['report_current'])
        self.assertEqual(native.launches, 3); self.assertEqual(native.releases, 3)
        after = self.brain.state()
        self.assertEqual(after['items'], before['items'])
        self.assertEqual(after['clusters'], before['clusters'])
        self.assertEqual(after['links'], before['links'])
        with self.store.db() as db:
            leases = self.store._list(db, 'maintenance-lease')
        self.assertEqual(len(leases), 3)
        self.assertTrue(all(lease['mode'] == 'dreaming' and lease['charged_seconds'] > 0 for lease in leases))
        self.assertFalse(runner.maintenance.state()['active'])
        self.assertIsNone(await runner.initialization.current())
        runner.maintenance.settings({'dreaming': {'budget_seconds': 0}})
        restarted = ProblemAnalysisController(runner)
        restarted.domain = ProblemAnalysis(Store(self.tmp.name))
        task = runner.task
        again = await restarted.action({'action': 'start', 'plan_id': plan['id'], 'operation_id': 'real-click'})
        self.assertEqual(again['run']['id'], saved['id'])
        self.assertEqual(again['run']['report'], saved['report'])
        self.assertIs(runner.task, task); self.assertEqual(native.launches, 3)

    async def test_real_inference_user_stop_preserves_unknown_stop_reservation(self):
        from backend.brain_runtime import BrainRunner
        class PendingNative:
            def __init__(self):
                self.launched = asyncio.Event(); self.wait = asyncio.Event(); self.released = 0
            async def open(self, key): pass
            async def launch(self, key, prompt): self.launched.set(); return key
            async def result(self, handle): await self.wait.wait()
            async def cancel(self, key): return False
            async def release(self, key): self.released += 1
        native = PendingNative(); runner = BrainRunner(self.store, SimpleNamespace(), native)
        controller = ProblemAnalysisController(runner)
        plan = (await controller.action({'action': 'prepare', 'problem': 'How can memory pressure be evaluated?'}))['plan']
        reply = await controller.action({'action': 'start', 'plan_id': plan['id'], 'operation_id': 'stop-click'})
        await asyncio.wait_for(native.launched.wait(), 3)
        await controller.action({'action': 'stop', 'run_id': reply['run']['id']})
        await asyncio.wait_for(runner.task, 3)
        saved = controller.domain.get_run(reply['run']['id'])
        self.assertEqual(saved['status'], 'interrupted')
        self.assertIsNone(saved.get('report')); self.assertTrue(runner.fenced)
        self.assertTrue(runner.maintenance.state()['active']); self.assertEqual(native.released, 0)
        with self.assertRaisesRegex(ValueError, 'interrupted'):
            await controller.action({'action': 'start', 'plan_id': plan['id'], 'operation_id': 'different-click'})
