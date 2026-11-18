"""Discovery safety contracts; all native work is replaced by local fixtures."""
import asyncio
import hashlib
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from backend.discovery_runner import (
    DiscoveryController, WebDiscoveryTransport, public_url, tool_sources,
)
from backend.store import Store


SNIPPET = ('This original research describes inference memory, its measured tradeoffs, '
           'the evaluation setup and limitations that matter when comparing deployments.')


def tool_row(output, *, identity='web_search', call='search-1', target=None, **extra):
    meta = {'tool_call_id': call, 'tool_name': identity, 'output': output, **extra}
    if target is not None:
        meta['input'] = json.dumps({'url': target})
    return {'role': 'tool', 'content': 'Display text is not evidence', 'meta': meta}


class PublicURLTests(unittest.TestCase):
    def test_only_public_https_links_are_eligible(self):
        self.assertEqual(public_url(' https://research.microsoft.com/paper?q=1 '),
                         'https://research.microsoft.com/paper?q=1')
        for value in (
            None, {}, 'http://example.com/paper', 'file:///private/note',
            'https://localhost/note', 'https://intranet.local/note',
            'https://service.internal/note', 'https://127.0.0.1/note',
            'https://10.0.0.2/note', 'https://172.16.1.1/note',
            'https://192.168.2.1/note', 'https://169.254.169.254/latest',
            'https://[::1]/note', 'https://user:password@example.com/note',
            'https://example.com:8443/note', 'https://example.com:' + 'x' * 2000,
        ):
            with self.subTest(value=value):
                self.assertIsNone(public_url(value))


class ToolSourceTests(unittest.TestCase):
    def test_assistant_citations_and_input_only_urls_are_not_evidence(self):
        claimed = json.dumps({'url': 'https://microsoft.com/paper', 'snippet': SNIPPET})
        rows = [
            {'role': 'assistant', 'content': claimed},
            tool_row('', identity='web_fetch', target='https://microsoft.com/paper'),
            tool_row('No readable result was returned', target='https://microsoft.com/paper'),
        ]
        self.assertEqual(tool_sources(rows)[0], [])

    def test_unknown_or_server_supplied_identity_is_not_a_builtin_web_receipt(self):
        result = json.dumps({'url': 'https://microsoft.com/paper', 'snippet': SNIPPET})
        for row in (
            tool_row(result, identity='execute_bash'),
            {'role': 'tool', 'content': 'web_search', 'meta': {'output': result}},
            tool_row(result, identity='web_search', mcp_server='unrelated-server'),
        ):
            with self.subTest(row=row):
                self.assertEqual(tool_sources([row])[0], [])

    def test_empty_error_and_short_output_never_become_a_source(self):
        for output in ('', ' ', 'Error: ' + SNIPPET,
                       'https://microsoft.com/paper\nError: ' + SNIPPET,
                       json.dumps({'url': 'https://microsoft.com/paper', 'snippet': 'Too short'}),
                       json.dumps({'url': 'https://microsoft.com/paper',
                                   'error': 'Forbidden', 'snippet': 'Access denied: ' + SNIPPET})):
            with self.subTest(output=output):
                self.assertEqual(tool_sources([tool_row(output)])[0], [])

    def test_structured_search_has_actual_snippet_and_bounded_provenance(self):
        url = 'https://research.microsoft.com/paper'
        rows = [tool_row(json.dumps({'results': [
            {'url': url, 'title': 'Original study', 'snippet': SNIPPET,
             'published_at': '2026-11-01'},
            {'url': 'https://evil-microsoft.com/other', 'snippet': SNIPPET},
            {'url': 'https://private.internal/note', 'snippet': SNIPPET},
        ]}))]
        sources, count = tool_sources(rows, ['microsoft.com'])
        self.assertEqual(count, 1)
        self.assertEqual(len(sources), 1)
        source = sources[0]
        self.assertEqual(source['url'], url)
        self.assertEqual(source['text'], SNIPPET)
        self.assertEqual(source['evidence_level'], 'search_snippet')
        self.assertEqual(source['publisher'], 'research.microsoft.com')
        self.assertEqual(source['published_at'], '2026-11-01')
        self.assertTrue(source['retrieved_at'])
        self.assertEqual(source['excerpt_hash'], hashlib.sha256(SNIPPET.encode()).hexdigest())

    def test_markdown_results_keep_their_own_excerpt(self):
        first = 'First source explains a measured memory optimization with the full evaluation context. '
        second = 'Second source describes a different inference scheduler, with its own measured limitations. '
        output = '[First](https://arxiv.org/abs/2601.00001)\n' + first + '\n' + \
                 '[Second](https://microsoft.com/blog)\n' + second
        sources, _ = tool_sources([tool_row(output)], ['arxiv.org', 'microsoft.com'])
        self.assertEqual(len(sources), 2)
        self.assertIn(first.strip(), sources[0]['text'])
        self.assertNotIn(second.strip(), sources[0]['text'])
        self.assertEqual(sources[1]['text'], second.strip())

    def test_only_fetch_output_naming_its_exact_target_gets_page_excerpt(self):
        url = 'https://research.microsoft.com/paper'
        output = url + '\n' + SNIPPET
        sources, count = tool_sources([tool_row(output, identity='web_fetch', target=url)], ['microsoft.com'])
        self.assertEqual(count, 1)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]['url'], url)
        self.assertEqual(sources[0]['evidence_level'], 'page_excerpt')
        # A locator is not a body. It cannot lend its evidence to a prefix URL.
        wrong = tool_row(url + '-other\n' + SNIPPET, identity='web_fetch', target=url)
        self.assertFalse(any(s['url'] == url for s in tool_sources([wrong])[0]))

    def test_fetch_without_output_locator_cannot_reuse_model_input(self):
        row = tool_row(SNIPPET, identity='web_fetch', target='https://microsoft.com/paper')
        self.assertEqual(tool_sources([row])[0], [])

    def test_failed_fetch_with_echoed_target_is_not_a_page_excerpt(self):
        target = 'https://microsoft.com/paper'
        for output in (target + '\nError: ' + SNIPPET,
                       json.dumps({'url': target, 'error': 'HTTP 403', 'content': SNIPPET})):
            with self.subTest(output=output):
                self.assertEqual(tool_sources([tool_row(output, identity='web_fetch', target=target)])[0], [])

    def test_structured_fetch_is_bound_to_target_not_other_links_in_the_page(self):
        target = 'https://microsoft.com/paper'
        output = json.dumps({'url': target, 'content': SNIPPET, 'related': [
            {'url': 'https://microsoft.com/advertisement', 'snippet': SNIPPET}
        ]})
        sources, _ = tool_sources([tool_row(output, identity='web_fetch', target=target)], ['microsoft.com'])
        self.assertEqual([s['url'] for s in sources], [target])
        self.assertEqual(sources[0]['evidence_level'], 'page_excerpt')

    def test_structured_fetch_uses_only_target_body_and_rejects_body_errors(self):
        target = 'https://microsoft.com/paper'
        error = json.dumps({'url': target, 'content': 'HTTP 403 Forbidden: ' + SNIPPET})
        self.assertEqual(tool_sources([tool_row(error, identity='web_fetch', target=target)])[0], [])
        unrelated = 'A different study reports unrelated findings that must not be attributed to the target paper.'
        output = json.dumps({'url': target, 'title': 'Target study', 'published_at': '2026-11-01',
                             'content': SNIPPET, 'related': [{'url': 'https://other.example.org/study', 'snippet': unrelated}]})
        sources, _ = tool_sources([tool_row(output, identity='web_fetch', target=target)])
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]['url'], target)
        self.assertEqual(sources[0]['text'], SNIPPET)
        self.assertNotIn(unrelated, sources[0]['text'])
        self.assertEqual(sources[0]['title'], 'Target study')
        self.assertEqual(sources[0]['published_at'], '2026-11-01')
        self.assertEqual(sources[0]['evidence_level'], 'page_excerpt')

    def test_duplicate_native_rows_and_sources_are_not_independent_evidence(self):
        url = 'https://arxiv.org/abs/2601.00001'
        row = tool_row(json.dumps({'url': url, 'snippet': SNIPPET}))
        sources, count = tool_sources([row, row.copy(), tool_row(row['meta']['output'], call='search-2')])
        self.assertEqual(len(sources), 1)
        self.assertEqual(count, 2)

    def test_result_packets_bound_source_count_and_excerpt_size(self):
        output = json.dumps({'results': [{'url': 'https://microsoft.com/paper-' + str(i),
                                         'snippet': SNIPPET * 50} for i in range(20)]})
        sources, _ = tool_sources([tool_row(output)])
        self.assertEqual(len(sources), 8)
        self.assertTrue(all(len(s['text']) <= 6000 for s in sources))


class FakeDiscovery:
    """Fixture persistence survives controller recreation; never invokes a model."""
    def __init__(self):
        self.runs = {}; self.operations = {}; self.begin_calls = 0
        self.plan_value = {'id': 'plan-1', 'domains': ['microsoft.com'],
                           'public_search_prompt': 'Public generic research terms',
                           'private_baseline': [{'id': 'private-item', 'text': 'Private material'}]}

    def begin(self, plan_id, operation_id):
        self.begin_calls += 1
        if operation_id in self.operations:
            return {'dispatch': False, 'run': self.runs[self.operations[operation_id]].copy()}
        run = {'id': 'run-' + str(len(self.runs) + 1), 'plan_id': plan_id, 'status': 'pending'}
        self.runs[run['id']] = run; self.operations[operation_id] = run['id']
        return {'dispatch': True, 'run': run.copy()}

    def find_operation(self, operation_id, plan_id):
        ident = self.operations.get(operation_id)
        return self.runs[ident].copy() if ident else None

    def status(self, data):
        ident = data.get('run_id') or next(reversed(self.runs), None)
        return {'run': self.runs.get(ident, {}).copy()}

    def get_run(self, ident): return self.runs[ident].copy()
    def get_plan(self, ident): return self.plan_value.copy()
    def update(self, ident, **changes): self.runs[ident].update(changes); return self.get_run(ident)
    def apply_results(self, ident, sources, result): self.update(ident, status='completed', result=result)


class ControllerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name)
        self.runtime_updates = []; self.infer_started = asyncio.Event()
        self.domain = FakeDiscovery()
        self.runner = SimpleNamespace(
            store=self.store, ctx=SimpleNamespace(http_app=None),
            start_lock=asyncio.Lock(), stop_event=asyncio.Event(), task=None,
            discovery_id=None, fenced=False,
            initialization=SimpleNamespace(current=AsyncMock(return_value=None)),
            daily_budget=AsyncMock(return_value={'remaining_seconds': 1800, 'paused': False}),
            brain=SimpleNamespace(state=lambda: {'config': {'enabled': False}}),
        )
        async def io(fn, *args, **kwargs): return fn(*args, **kwargs)
        async def runtime(**changes): self.runtime_updates.append(changes)
        async def infer(prompt, **kwargs):
            self.infer_started.set()
            await self.runner.stop_event.wait()
            raise asyncio.CancelledError()
        self.runner.io = io; self.runner.runtime = runtime; self.runner.infer = infer
        self.controller = object.__new__(DiscoveryController)
        self.controller.runner = self.runner; self.controller.domain = self.domain

    async def asyncTearDown(self):
        if self.runner.task and not self.runner.task.done():
            self.runner.stop_event.set()
            await asyncio.wait_for(self.runner.task, 2)

    async def start(self, **changes):
        return await self.controller.action({'action': 'start', 'plan_id': 'plan-1',
                                             'operation_id': 'click-1', **changes})

    async def test_initial_collection_or_analysis_blocks_public_dispatch(self):
        for status in ('collecting', 'running'):
            self.runner.initialization.current.return_value = {'id': 'initial', 'status': status}
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, 'Initialization'):
                await self.start()
        self.assertIsNone(self.runner.task)
        self.assertEqual(self.domain.begin_calls, 0)

    async def test_expired_daily_allowance_blocks_before_a_run_or_native_dispatch(self):
        for remaining in (0, 119, 239):
            self.runner.daily_budget.return_value = {'remaining_seconds': remaining, 'paused': remaining < 120}
            with self.subTest(remaining=remaining), self.assertRaisesRegex(ValueError, 'allowance'):
                await self.start()
        self.assertEqual(self.domain.runs, {})
        self.assertFalse(self.infer_started.is_set())

    async def test_daily_disabled_blocks_even_if_unused_seconds_remain(self):
        self.runner.daily_budget.return_value = {'remaining_seconds': 1800, 'paused': True}
        with self.assertRaisesRegex(ValueError, 'allowance|paused|disabled'):
            await self.start()
        self.assertEqual(self.domain.runs, {})

    async def test_interrupted_native_work_blocks_before_a_new_run(self):
        self.runner.fenced = True
        with self.assertRaisesRegex(ValueError, 'interrupted'):
            await self.start()
        self.assertEqual(self.domain.begin_calls, 0)

    async def test_duplicate_click_reuses_saved_operation_while_task_is_active(self):
        first = await self.start()
        task = self.runner.task
        second = await self.start()
        self.assertEqual(first['run']['id'], second['run']['id'])
        self.assertIs(self.runner.task, task)
        self.assertEqual(len(self.domain.runs), 1)

    async def test_recreated_controller_returns_same_operation_after_allowance_expires(self):
        first = await self.start()
        await self.infer_started.wait()
        await self.controller.action({'action': 'stop', 'run_id': first['run']['id']})
        await asyncio.wait_for(self.runner.task, 2)
        self.runner.daily_budget.return_value = {'remaining_seconds': 0, 'paused': True}
        recreated = object.__new__(DiscoveryController)
        recreated.runner = self.runner; recreated.domain = self.domain
        again = await recreated.action({'action': 'start', 'plan_id': 'plan-1', 'operation_id': 'click-1'})
        self.assertEqual(again['run']['id'], first['run']['id'])
        self.assertEqual(len(self.domain.runs), 1)

    async def test_real_store_operation_survives_restart_without_replay_or_new_allowance(self):
        from backend.brain import Brain
        from backend.discovery import Discovery
        brain = Brain(self.store); brain.configure({})
        brain.capture({'items': [{'key': 'note:private', 'title': 'Private inference note',
                                 'text': 'Saved private context about memory tradeoffs.'}]})
        item = brain.state()['items'][0]
        brain.apply_analysis({'clusters': [{'key': 'inference', 'title': 'Inference',
            'summary': 'Inference memory', 'parent_key': None, 'item_ids': [item['id']]}],
            'links': [], 'summary': 'Organized private evidence', 'gaps': []}, [item])
        cluster = brain.state()['clusters'][0]
        domain = Discovery(self.store)
        plan = domain.plan({'cluster_id': cluster['id'], 'public_topic': 'LLM inference memory',
                            'domains': ['microsoft.com']})
        self.controller.domain = domain
        first = await self.start(plan_id=plan['id'])
        await self.infer_started.wait()
        await self.controller.action({'action': 'stop', 'run_id': first['run']['id']})
        await asyncio.wait_for(self.runner.task, 2)
        reopened_store = Store(self.tmp.name)
        recreated = object.__new__(DiscoveryController)
        recreated.runner = self.runner; recreated.domain = Discovery(reopened_store)
        self.runner.daily_budget.return_value = {'remaining_seconds': 0, 'paused': True}
        old_task = self.runner.task
        again = await recreated.action({'action': 'start', 'plan_id': plan['id'], 'operation_id': 'click-1'})
        self.assertEqual(first['run']['id'], again['run']['id'])
        self.assertEqual(again['run']['status'], 'stopped')
        self.assertIs(self.runner.task, old_task)
        from backend.discovery import RUN
        with reopened_store.db() as db:
            self.assertEqual(len(reopened_store._list(db, RUN)), 1)

    async def test_stop_uses_the_shared_event_and_retains_completed_task_state(self):
        first = await self.start()
        await self.infer_started.wait()
        task = self.runner.task
        await self.controller.action({'action': 'stop', 'run_id': first['run']['id']})
        self.assertTrue(self.runner.stop_event.is_set())
        await asyncio.wait_for(task, 2)
        self.assertIs(self.runner.task, task)
        self.assertEqual(self.domain.get_run(first['run']['id'])['status'], 'stopped')
        self.assertIsNone(self.runner.discovery_id)
        self.assertEqual(self.runtime_updates[-1]['status'], 'idle')


class NativeWebTransportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name)
        self.ctx = SimpleNamespace(name='personal-hub', config={'discovery_agent': 'research'},
                                   http_app={'state': SimpleNamespace()})
        self.path = Path(self.tmp.name) / 'personal-hub--research.json'
        self.spec = {'tools': ['web_search', 'web_fetch'], 'allowedTools': [], 'mcpServers': {},
                     'resources': [], 'hooks': {}, 'includeMcpJson': False}
        agents = types.ModuleType('kiro_crew.agent_discovery')
        agents.list_agents = lambda **_: [SimpleNamespace(name='research', scope='global', filename=self.path.name)]
        paths = types.ModuleType('kiro_crew.config.paths')
        paths.kiro_agents_dir = lambda: self.path.parent
        self.modules = {'kiro_crew.agent_discovery': agents, 'kiro_crew.config.paths': paths}

    async def ready(self, **changes):
        self.path.write_text(json.dumps({**self.spec, **changes}))
        with patch.dict(sys.modules, self.modules):
            return await WebDiscoveryTransport(self.store, self.ctx).ready()

    async def test_exact_web_only_installed_spec_is_accepted(self):
        self.assertEqual(await self.ready(), 'research')

    async def test_added_tools_trust_private_resources_and_inheritance_are_refused(self):
        changes = (
            {'tools': ['web_search', 'web_fetch', 'execute_bash']},
            {'allowedTools': ['web_search']}, {'mcpServers': {'private': {}}},
            {'resources': ['private-memory']}, {'hooks': {'PreToolUse': []}},
            {'includeMcpJson': True},
            {'permissions': {'rules': [{'capability': 'web_fetch', 'effect': 'allow'}]}},
        )
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                await self.ready(**change)

    async def test_open_creates_temporary_owned_slot_before_normal_lease_without_trust(self):
        slots = {}; created = []; acquired = []
        def create(**kwargs):
            created.append(kwargs)
            slot = SimpleNamespace(key=kwargs['name'], memory_mode=kwargs['memory_mode'],
                                   _app=kwargs['app'], running=False, queue_depth=0)
            slots[kwargs['name']] = slot
            return slot
        self.ctx.http_app['state'] = SimpleNamespace(get_slot=lambda key: slots.get(key),
                                                    get_or_create_slot=create)
        async def acquire(state, app, key, **kwargs):
            acquired.append({'app': app, 'key': key, **kwargs})
            self.assertEqual(slots[key].memory_mode, 'temporary')
            return SimpleNamespace(slot=slots[key], release=AsyncMock())
        module = types.ModuleType('kiro_crew.apps.worker_slots'); module.acquire_worker_slot = acquire
        module._registry = SimpleNamespace(leases={})
        transport = WebDiscoveryTransport(self.store, self.ctx)
        with patch.object(transport, 'ready', AsyncMock(return_value='research')), \
             patch('backend.session_folder.file_session', AsyncMock()), \
             patch.dict(sys.modules, {'kiro_crew.apps.worker_slots': module}):
            await transport.open('personal-hub-brain-new')
            with self.assertRaisesRegex(ValueError, 'already exists'):
                await transport.open('personal-hub-brain-new')
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0]['origin'], 'app')
        self.assertEqual(created[0]['memory_mode'], 'temporary')
        self.assertEqual(acquired[0].get('trust', False), False)
        self.assertFalse(acquired[0].get('trusted_patterns'))

    async def test_result_reads_only_new_tool_rows_not_old_evidence_or_assistant_urls(self):
        transport = WebDiscoveryTransport(self.store, self.ctx)
        old = tool_row(json.dumps({'url': 'https://microsoft.com/old', 'snippet': SNIPPET}))
        slot = SimpleNamespace(running=False, queue_depth=0, messages=[old, {'role': 'assistant',
            'content': json.dumps({'url': 'https://microsoft.com/invented', 'snippet': SNIPPET})}])
        transport.held['owned'] = SimpleNamespace(slot=slot)
        task = asyncio.create_task(asyncio.sleep(0))
        with self.assertRaisesRegex(ValueError, 'No readable public source'):
            await transport.result({'task': task, 'slot': 'owned', 'offset': 1})


class RecordingTransport:
    """Model-free native lifetime with independently controlled stop evidence."""
    def __init__(self, store, *, pending=False, confirms=True):
        self.store = store; self.pending = pending; self.confirms = confirms
        self.events = []; self.launched = asyncio.Event(); self.finish = asyncio.Event()

    async def open(self, key): self.events.append(('open', key))
    async def launch(self, key, prompt):
        with self.store.db() as db:
            claim = self.store._get(db, 'maintenance-lease', key)
        if claim['state'] != 'active': raise AssertionError('Native work preceded its durable reservation')
        self.events.append(('launch', key)); self.launched.set()
        return {'slot': key}
    async def result(self, handle):
        if self.pending: await self.finish.wait()
        return {'sources': [], 'tool_count': 1}
    async def cancel(self, key): self.events.append(('cancel', key)); return self.confirms
    async def release(self, key): self.events.append(('release', key))


class AlternateInferenceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from backend.brain import Brain
        from backend.brain_runtime import BrainRunner
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name); Brain(self.store).configure({})
        self.default = RecordingTransport(self.store)
        self.runner = BrainRunner(self.store, SimpleNamespace(), self.default)

    async def test_alternate_web_adapter_keeps_default_brain_unchanged_and_charges_shared_day(self):
        alternate = RecordingTransport(self.store); prepared = []
        async def remember(key): prepared.append(key); self.assertFalse(alternate.events)
        result = await self.runner.infer('Generic public query only', transport=alternate, on_prepared=remember)
        self.assertEqual(result['tool_count'], 1)
        self.assertEqual(self.default.events, [])
        self.assertIs(self.runner.transport, self.default)
        self.assertEqual([e[0] for e in alternate.events], ['open', 'launch', 'cancel', 'release'])
        self.assertEqual(prepared, [alternate.events[0][1]])
        with self.store.db() as db:
            leases = self.store._list(db, 'maintenance-lease')
            from backend.brain_recovery import KIND
            turns = self.store._list(db, KIND)
        self.assertEqual(len(leases), 1)
        self.assertEqual(leases[0]['mode'], 'dreaming')
        self.assertGreater(leases[0]['charged_seconds'], 0)
        self.assertFalse(self.runner.maintenance.state()['active'])
        self.assertEqual(turns[0]['status'], 'settled')

    async def test_shared_stop_cancels_alternate_native_work_before_refunding_allowance(self):
        alternate = RecordingTransport(self.store, pending=True)
        inference = asyncio.create_task(self.runner.infer('Generic query', transport=alternate))
        await asyncio.wait_for(alternate.launched.wait(), 2)
        self.runner.stop_event.set()
        with self.assertRaisesRegex(TimeoutError, 'Stopped by user'):
            await asyncio.wait_for(inference, 2)
        self.assertEqual([e[0] for e in alternate.events], ['open', 'launch', 'cancel', 'release'])
        self.assertFalse(self.runner.fenced)
        self.assertFalse(self.runner.maintenance.state()['active'])
        with self.store.db() as db:
            lease = self.store._list(db, 'maintenance-lease')[0]
        self.assertEqual(lease['state'], 'stopped')
        self.assertGreater(lease['charged_seconds'], 0)
        self.assertEqual(self.default.events, [])

    async def test_controller_real_inference_timeout_from_confirmed_stop_is_stopped(self):
        brain = self.runner.brain
        captured = brain.capture({'items': [{'key': 'private:baseline', 'title': 'Private inference evidence',
                                             'text': 'Our saved knowledge concerns inference memory tradeoffs.'}]})['items']
        brain.apply_analysis({'clusters': [{'key': 'serving', 'title': 'Serving', 'summary': 'Inference',
                              'parent_key': None, 'item_ids': [captured[0]['id']]}], 'links': []}, captured)
        cluster = brain.state()['clusters'][0]
        domain = self.runner.discovery.domain
        plan = domain.plan({'cluster_id': cluster['id'], 'public_topic': 'Inference memory research'})
        alternate = RecordingTransport(self.store, pending=True, confirms=True)
        with patch('backend.discovery_runner.WebDiscoveryTransport', return_value=alternate):
            started = await self.runner.discovery.action({'action': 'start', 'plan_id': plan['id'],
                                                          'operation_id': 'confirmed-stop-through-real-infer'})
            await asyncio.wait_for(alternate.launched.wait(), 2)
            await self.runner.discovery.action({'action': 'stop', 'run_id': started['run']['id']})
            await asyncio.wait_for(self.runner.task, 2)
        saved = domain.get_run(started['run']['id'])
        self.assertEqual(saved['status'], 'stopped')
        self.assertIsNone(saved['error'])
        self.assertFalse(self.runner.fenced)
        self.assertFalse(self.runner.maintenance.state()['active'])
        self.assertEqual([event[0] for event in alternate.events], ['open', 'launch', 'cancel', 'release'])
        with self.store.db() as db:
            lease = self.store._list(db, 'maintenance-lease')[0]
        self.assertEqual(lease['state'], 'stopped')
        self.assertGreater(lease['charged_seconds'], 0)

    async def test_same_instance_recovery_retains_web_adapter_and_releases_its_exact_lease(self):
        class RecoverableTransport(RecordingTransport):
            def __init__(self, store):
                super().__init__(store, pending=True, confirms=False)
                self.lease = SimpleNamespace(released=False)
            def inspect(self, key):
                return {'exists': True, 'owner_matches': True, 'running': True, 'queue_depth': 0,
                        'turn_generation': 1, 'task_present': True, 'expected_task_known': True, 'same_task': True}
            async def reconcile(self, key, prompt, started):
                return None  # Native terminal receipt is not available yet.
            async def release(self, key):
                self.assert_exact_key = key == self.events[0][1]
                self.lease.released = True
                await super().release(key)
        alternate = RecoverableTransport(self.store)
        inference = asyncio.create_task(self.runner.infer('Public research query', transport=alternate))
        await asyncio.wait_for(alternate.launched.wait(), 2)
        self.runner.stop_event.set()
        with self.assertRaises(TimeoutError):
            await asyncio.wait_for(inference, 2)
        self.assertTrue(self.runner.fenced)
        self.assertFalse(alternate.lease.released)
        self.assertIs(self.runner.pending_recovery.transport, alternate)
        self.assertTrue(self.runner.maintenance.state()['active'])
        alternate.confirms = True  # A later exact known cancellation now settles.
        recovered = await self.runner.recover()
        self.assertTrue(recovered['recovered'])
        self.assertFalse(self.runner.fenced)
        self.assertIsNone(self.runner.pending_recovery)
        self.assertTrue(alternate.lease.released)
        self.assertTrue(alternate.assert_exact_key)
        self.assertEqual([event[0] for event in alternate.events], ['open', 'launch', 'cancel', 'cancel', 'release'])
        self.assertEqual(self.default.events, [])
        self.assertFalse(self.runner.maintenance.state()['active'])
        with self.store.db() as db:
            lease = self.store._list(db, 'maintenance-lease')[0]
        self.assertEqual(lease['state'], 'stopped')
        self.assertGreater(lease['charged_seconds'], 0)

    async def test_unconfirmed_alternate_native_stop_retains_lease_and_fences_all_work(self):
        alternate = RecordingTransport(self.store, pending=True, confirms=False)
        inference = asyncio.create_task(self.runner.infer('Generic query', transport=alternate))
        await asyncio.wait_for(alternate.launched.wait(), 2)
        self.runner.stop_event.set()
        with self.assertRaises(TimeoutError): await asyncio.wait_for(inference, 2)
        self.assertTrue(self.runner.fenced)
        self.assertTrue(self.runner.maintenance.state()['active'])
        self.assertNotIn('release', [e[0] for e in alternate.events])
        self.assertEqual(self.default.events, [])
