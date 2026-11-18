import json
import asyncio
import tempfile
import unittest
from types import SimpleNamespace
from datetime import datetime, timezone
from pathlib import Path
from backend.store import Store
from backend.brain import Brain
from backend.brain_runtime import BrainRunner, BrainService, next_due, cluster_overview, parse_brain_result, _setting
from backend.maintenance import Maintenance

class Transport:
    def __init__(self,result=None,settled=True):self.payload=result;self.settled=settled;self.launches=0;self.releases=0
    async def open(self,key):pass
    async def launch(self,key,prompt):self.launches+=1;return {'key':key,'prompt':prompt}
    async def result(self,handle):await asyncio.sleep(.01);return self.payload(handle['prompt']) if callable(self.payload) else self.payload
    async def cancel(self,key):return self.settled
    async def release(self,key):self.releases+=1

class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(Path(self.tmp.name));self.brain=Brain(self.store);self.brain.configure({})
        self.brain.capture({'items':[{'key':'artifact:a','title':'GPU memory','text':'GPU HBM capacity affects inference KV cache.','kind':'artifact','url':'/artifacts/a','revision':'1'}]})
        self.item=self.brain.state()['items'][0]
    def runner(self,payload,settled=True):
        tr=Transport(payload,settled);return BrainRunner(self.store,SimpleNamespace(),tr),tr
    async def test_stop_cancels_document_preparation_without_dispatching_inference(self):
        runner, native = self.runner({})
        entered = asyncio.Event()
        original_io = runner.io
        async def controlled_io(fn, *args, **kwargs):
            if getattr(fn, '__name__', '') == 'refresh_repositories':
                entered.set()
                await asyncio.Event().wait()
            return await original_io(fn, *args, **kwargs)
        runner.io = controlled_io
        await runner.start(refresh_sources=True)
        await asyncio.wait_for(entered.wait(), 2)
        await runner.stop()
        await asyncio.wait_for(runner.task, 2)
        self.assertEqual(native.launches, 0)
        self.assertFalse(runner.preparing)
        self.assertFalse(Maintenance(self.store).state()['active'])
        self.assertEqual(self.brain.state()['runtime']['status'], 'stopped')
    async def test_run_persists_graph_and_shares_daily_accounting(self):
        result={'clusters':[{'key':'inference','title':'Inference','summary':'Inference uses GPU memory.','parent_key':None,'item_ids':[self.item['id']]}],'links':[],'summary':'Organized the GPU source.','gaps':[]}
        r,t=self.runner(result);await r.start();await r.task
        s=self.brain.state();self.assertEqual(s['runtime']['status'],'completed');self.assertEqual(len(s['clusters']),1);self.assertEqual(t.launches,1);self.assertEqual(t.releases,1)
        self.assertFalse(Maintenance(self.store).state()['active'])
    async def test_concurrent_start_does_not_dispatch_twice(self):
        r,t=self.runner({'clusters':[],'links':[],'summary':'No change','gaps':[]})
        await asyncio.gather(r.start(),r.start());await r.task;self.assertEqual(t.launches,1)
    async def test_foreign_answer_citation_is_not_saved_as_answer(self):
        r,t=self.runner({'answer':'A fabricated claim','citations':['not-an-input'],'gaps':[]})
        response=await r.start(question='What do we know about GPU memory?')
        self.assertEqual(response['question']['status'],'pending');self.assertTrue(response['question']['id'])
        await r.task
        q=self.brain.state()['questions'][0];self.assertEqual(q['status'],'failed');self.assertFalse(q['answer']);self.assertEqual(t.launches,1)
    async def test_follow_up_carries_the_earlier_answer_and_its_sources(self):
        self.brain.capture({'items':[{'key':'artifact:b','title':'Unrelated deck','text':'Cooking recipes.','kind':'artifact','url':'/artifacts/b','revision':'1'}]})
        r,t=self.runner({'answer':'HBM limits the KV cache.','citations':[self.item['id']],'gaps':[]})
        first=(await r.start(question='What do we know about GPU memory?'))['question'];await r.task
        prompts=[]
        def answer(prompt):
            prompts.append(prompt);return {'answer':'Start with smaller batches.','citations':[self.item['id']],'gaps':[]}
        t.payload=answer
        second=(await r.start(question='What should I change first?',follows=first['id']))['question'];await r.task
        self.assertIn('This is a follow-up',prompts[0]);self.assertIn('HBM limits the KV cache.',prompts[0])
        evidence=json.loads(prompts[0].split('\nEvidence excerpts: ')[1]);self.assertEqual(evidence[0]['id'],self.item['id'])
        saved={q['id']:q for q in self.brain.state()['questions']}[second['id']]
        self.assertEqual(saved['status'],'completed');self.assertEqual(saved['follows'],first['id'])
        with self.assertRaises(ValueError):await r.start(question='Again?',follows='missing')
    async def test_answer_keeps_only_known_sources_worth_opening(self):
        r,t=self.runner({'answer':'HBM limits the KV cache.','citations':[self.item['id']],'recommended':[{'id':self.item['id'],'why':'Has the numbers.'},{'id':'invented','why':'x'},{'id':self.item['id'],'why':'again'}],'gaps':[]})
        await r.start(question='What do we know about GPU memory?');await r.task
        q=self.brain.state()['questions'][0]
        self.assertEqual(q['status'],'completed')
        self.assertEqual(q['recommended'],[{'id':self.item['id'],'title':'GPU memory','url':'/artifacts/a','kind':'artifact','why':'Has the numbers.'}])
    async def test_unconfirmed_stop_fences_next_run_and_retains_budget(self):
        r,t=self.runner({'answer':'GPU memory is relevant','citations':[self.item['id']],'gaps':[]},False)
        await r.start(question='GPU memory?');await r.task
        self.assertTrue(r.fenced);self.assertTrue(Maintenance(self.store).state()['active']);self.assertEqual(t.releases,0)
        with self.assertRaises(ValueError):await r.start()
    async def test_same_namespace_cannot_read_other_account(self):
        second=Store(Path(self.tmp.name)/'other');self.assertEqual(Brain(second).state()['items'],[])
    async def test_memory_lineage_is_supplied_to_semantic_reasoning_and_questions(self):
        import json
        self.brain.capture({'items':[{'key':'memory:example','kind':'memory','title':'GPU memory fact','text':'KV cache uses GPU memory.','origin':{'source_type':'native_memory','memory_store':'architect','memory_kind':'fact','memory_record_id':'one','source_session':'chat-123','memory_conflicts':1}}]})
        def organize(prompt):
            evidence=json.loads(prompt.split('\nEvidence excerpts: ')[1]);memory=next(i for i in evidence if i['kind']=='memory')
            self.assertEqual(memory['origin']['source_session'],'chat-123');self.assertEqual(memory['origin']['memory_conflicts'],1)
            self.assertIn('independent corroboration',prompt)
            return {'clusters':[{'key':'gpu','title':'GPU memory','summary':'Saved evidence','parent_key':None,'item_ids':[i['id'] for i in evidence]}],'links':[],'summary':'Connected memory with source context.','gaps':[]}
        runner,transport=self.runner(organize);await runner.start();await runner.task
        def answer(prompt):
            evidence=json.loads(prompt.split('\nEvidence excerpts: ')[1]);memory=next(i for i in evidence if i['kind']=='memory')
            self.assertEqual(memory['origin']['memory_store'],'architect');self.assertIn('same',prompt.replace('shared','same'))
            return {'answer':'A retained assertion describes KV cache memory.','citations':[memory['id']],'gaps':[]}
        transport.payload=answer;await runner.start(question='GPU memory?');await runner.task
        self.assertEqual(self.brain.state()['questions'][0]['status'],'completed')
    async def test_small_passes_save_progress_and_leave_remaining_evidence_visible(self):
        import json
        self.brain.capture({'items':[{'key':'note:'+str(i),'text':'Evidence '+str(i),'title':'Topic '+str(i)} for i in range(25)]})
        def payload(prompt):
            evidence=json.loads(prompt.split('\nEvidence excerpts: ')[1])
            self.assertLessEqual(len(evidence),8)
            self.assertLessEqual(sum(len(x['text']) for x in evidence),12000)
            return {'clusters':[{'key':'knowledge','title':'Knowledge','summary':'Collected evidence','parent_key':None,'item_ids':[x['id'] for x in evidence]}],'links':[],'summary':'Organized evidence.','gaps':[]}
        r,t=self.runner(payload);await r.start();await r.task
        state=self.brain.state();self.assertEqual(t.launches,3);self.assertEqual(state['reports'][0]['status'],'partial')
        self.assertEqual(len(state['clusters'][0]['item_ids']),24)
        self.assertTrue(any('2 saved items' in gap for gap in state['reports'][0]['gaps']))
    async def test_interrupted_local_phase_recovers_automatically_without_replaying_ai(self):
        self.brain.set_runtime({'status':'running','phase':'Preparing question'})
        q=self.brain.save_question(question='GPU?',status='pending')
        r,t=self.runner({});await r.initialize();self.assertFalse(r.fenced)
        result=await r.recover();self.assertTrue(result['recovered']);self.assertEqual(t.launches,0)
        self.assertEqual(next(x for x in self.brain.state()['questions'] if x['id']==q['id'])['status'],'stopped')
    async def test_daily_service_continues_confirmed_partial_work_but_not_stopped_work(self):
        from unittest.mock import patch
        root=Path(self.tmp.name)/'service';store=Store(root/'owner');brain=Brain(store)
        brain.configure({'daily_time':'00:00','timezone':'UTC'})
        _setting(store,'brain-daily-service',{'day':datetime.now(timezone.utc).date().isoformat()})
        calls=[]
        async def start(**kwargs):calls.append(kwargs)
        service=BrainService(SimpleNamespace(data_dir=root,logger=SimpleNamespace(warning=lambda *args:None)))
        service.runners[str(store.path)]=SimpleNamespace(fenced=False,task=None,start=start)
        for status,expected in [('partial',1),('stopped',0)]:
            calls.clear();brain.set_runtime({'status':status,'pending_items':3,'continuation_after':'2026-01-01T00:00:00+00:00'})
            with patch('backend.brain_runtime.asyncio.sleep',side_effect=asyncio.CancelledError):
                with self.assertRaises(asyncio.CancelledError):await service.tick()
            self.assertEqual(len(calls),expected)
            if calls:self.assertEqual(calls[0],{'scheduled':True,'refresh_sources':False})
    def test_due_respects_timezone_and_dst(self):
        due=next_due({'daily_time':'02:00','timezone':'Europe/Paris'},datetime(2026,11,6,0,30,tzinfo=timezone.utc))
        self.assertEqual(due,'2026-11-06T01:00:00+00:00')
        tomorrow=next_due({'daily_time':'02:00','timezone':'Europe/Paris'},datetime(2026,11,6,1,30,tzinfo=timezone.utc))
        self.assertEqual(tomorrow,'2026-11-07T01:00:00+00:00')
    def test_existing_hierarchy_is_bounded_and_preserves_semantic_parent(self):
        rows=[{'key':'topic-'+str(i),'title':'Topic','parent_key':'root','summary':'x'*12000,'item_ids':[self.item['id']]} for i in range(200)]
        import json
        overview=cluster_overview(rows,[self.item])
        self.assertLessEqual(len(json.dumps(overview,ensure_ascii=False)),12000)
        self.assertTrue(overview);self.assertEqual(overview[0]['parent_key'],'root')
    def test_native_json_parser_rejects_ambiguous_and_unbounded_output(self):
        for value in ('[]','{"x":1,"x":2}','{"score":NaN}','x'*200001):
            with self.assertRaises(ValueError):parse_brain_result(value)
        self.assertEqual(parse_brain_result('```json\n{"answer":"hello"}\n```'),{'answer':'hello'})


class MalformedJsonRetryTests(unittest.IsolatedAsyncioTestCase):
    """A malformed AI reply gets one well-formed-JSON retry, never a text repair."""
    setUp = RuntimeTests.setUp
    runner = RuntimeTests.runner

    def evidence(self, prompt):
        return json.loads(prompt.split('\nEvidence excerpts: ')[1])

    async def test_one_malformed_reply_is_retried_and_saved(self):
        self.brain.capture({'items': [{'key': 'note:a', 'text': 'Evidence a', 'title': 'Topic a'}]})
        prompts = []
        def payload(prompt):
            prompts.append(prompt)
            if len(prompts) == 1: return json.loads('{"clusters": [ {"key" "broken"} ]}')
            rows = self.evidence(prompt.split('\nFORMAT CORRECTION')[0])
            return {'clusters': [{'key': 'k', 'title': 'Knowledge', 'summary': 'Saved', 'parent_key': None,
                                  'item_ids': [r['id'] for r in rows]}], 'links': [], 'summary': 'Organized.', 'gaps': []}
        r, t = self.runner(payload); await r.start(); await r.task
        self.assertEqual(t.launches, 2)
        self.assertIn('FORMAT CORRECTION', prompts[1])
        self.assertEqual(len(self.brain.state()['clusters']), 1)

    async def test_two_malformed_replies_stop_without_saving(self):
        self.brain.capture({'items': [{'key': 'note:b', 'text': 'Evidence b', 'title': 'Topic b'}]})
        def payload(prompt): return json.loads('{"clusters": [ {"key" "broken"} ]}')
        r, t = self.runner(payload); await r.start(); await r.task
        self.assertEqual(t.launches, 2, 'exactly one retry')
        self.assertEqual(self.brain.state()['clusters'], [])
        self.assertEqual(self.brain.state()['reports'][0]['status'], 'failed')


class KnowledgeRuleTests(unittest.IsolatedAsyncioTestCase):
    """Clusters must state reusable knowledge; action logs become history."""
    setUp = RuntimeTests.setUp
    runner = RuntimeTests.runner

    async def test_organize_instruction_requires_knowledge_statements(self):
        self.brain.configure({'economical': True})
        self.brain.capture({'items': [{'key': 'note:k', 'text': 'Evidence k', 'title': 'Topic k'}]})
        seen = []
        def payload(prompt):
            seen.append(prompt)
            rows = json.loads(prompt.split('\nEvidence excerpts: ')[1].split('\nSEMANTIC CONTENT REVIEW')[0])
            return {'clusters': [{'key': 'k', 'title': 'Knowledge', 'summary': 'K is reusable.', 'parent_key': None,
                                  'item_ids': [r['id'] for r in rows]}], 'links': [], 'summary': 'Organized.', 'gaps': []}
        r, t = self.runner(payload); await r.start(); await r.task
        self.assertTrue(seen)
        rule = seen[0]
        self.assertIn('KNOWLEDGE RULE', rule)
        self.assertIn('never as a story', rule)
        self.assertIn('disposition role history', rule)
        self.assertNotIn('preserving requested/attempted', rule)


class ProseAroundJsonTests(unittest.TestCase):
    def test_one_object_with_a_sentence_around_it_is_read_unchanged(self):
        text = 'I verified each quote.\n\n{"clusters": [], "summary": "a {b} c"}\nDone.'
        self.assertEqual(parse_brain_result(text), {'clusters': [], 'summary': 'a {b} c'})

    def test_broken_or_multiple_objects_still_fail(self):
        for text in ('Here: {"a": 1,, }', 'one {"a": 1} two {"b": 2}', 'no json at all', ''):
            with self.assertRaises(ValueError): parse_brain_result(text)


class AnyMalformedReplyRetryTests(unittest.IsolatedAsyncioTestCase):
    setUp = RuntimeTests.setUp
    runner = RuntimeTests.runner

    def test_duplicate_keys_and_non_objects_are_format_errors(self):
        from backend.brain_runtime import AIFormatError
        for text in ('{"a": 1, "a": 2}', '[1, 2]', '{"a": NaN}', 'x' * 200001):
            with self.assertRaises(AIFormatError): parse_brain_result(text)

    async def test_duplicate_key_reply_is_retried_once(self):
        from backend.brain_runtime import AIFormatError
        self.brain.capture({'items': [{'key': 'note:d', 'text': 'Evidence d', 'title': 'Topic d'}]})
        prompts = []
        def payload(prompt):
            prompts.append(prompt)
            if len(prompts) == 1: parse_brain_result('{"clusters": [], "clusters": []}')
            rows = json.loads(prompt.split('\nFORMAT CORRECTION')[0].split('\nEvidence excerpts: ')[1])
            return {'clusters': [{'key': 'k', 'title': 'Knowledge', 'summary': 'Saved', 'parent_key': None,
                                  'item_ids': [r['id'] for r in rows]}], 'links': [], 'summary': 'Organized.', 'gaps': []}
        r, t = self.runner(payload); await r.start(); await r.task
        self.assertEqual(t.launches, 2); self.assertIn('FORMAT CORRECTION', prompts[1])
        self.assertEqual(len(self.brain.state()['clusters']), 1)


class TopicModeGateTests(unittest.IsolatedAsyncioTestCase):
    setUp = RuntimeTests.setUp
    runner = RuntimeTests.runner

    async def test_published_topic_pages_stop_old_ai_organizing(self):
        self.brain.capture({'items': [{'key': 'note:z', 'text': 'Evidence z', 'title': 'Topic z'}]})
        with self.store.db() as db:
            self.store._put(db, 'brain-cluster', {'id': 'wt_x', 'key': 'wt_x', 'title': 'T', 'status': 'active',
                                                  'source': 'topic-pages', 'item_ids': []})
        r, t = self.runner({'clusters': [], 'links': [], 'summary': 'x', 'gaps': []}); reply = await r.start()
        self.assertEqual(reply.get('skipped'), 'topic-pages'); self.assertIsNone(r.task, 'no old cycle starts')
        self.assertEqual(self.brain.state()['reports'], [], 'no old report is written')
        self.assertEqual(t.launches, 0, 'no AI organizing pass once topic pages exist')
        self.assertEqual([c['id'] for c in self.brain.state()['clusters']], ['wt_x'])
