import asyncio
import tempfile
import unittest
from types import SimpleNamespace
from backend.brain import Brain
from backend.knowledge_domains import KnowledgeDomains,domain_view,organize_domains
from backend.store import Store


class KnowledgeDomainTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(self.tmp.name);self.brain=Brain(self.store);self.brain.configure({})
        self.brain.capture({'items':[{'key':'note:'+str(i),'title':'Topic '+str(i),'text':'Source evidence '+str(i)} for i in range(14)]})
        items=self.brain.state()['items']
        self.brain.apply_analysis({'clusters':[{'key':'root-'+str(i),'title':'Topic '+str(i),'summary':'A distinct topic','parent_key':None,'item_ids':[item['id']]} for i,item in enumerate(items)],'links':[],'summary':'Organized fourteen topics','gaps':[]},items)
        self.domain=KnowledgeDomains(self.store)

    def result(self,packet):
        return {'domains':[{'key':'engineering','title':'Engineering','summary':'Technical practices and systems.','cluster_ids':[c['id'] for c in packet['clusters'][:8]]},
                           {'key':'knowledge','title':'Knowledge methods','summary':'Ways of organizing knowledge.','cluster_ids':[c['id'] for c in packet['clusters'][8:]]}]}

    def test_semantic_domains_are_a_navigation_layer_and_preserve_existing_clusters(self):
        original=self.brain.state()['clusters'];packet=self.domain.prepare()
        self.assertEqual(packet['pending'],14)
        self.assertEqual(self.domain.apply(self.result(packet),packet,14),14)
        state=self.brain.state();self.assertEqual(state['clusters'],original)
        self.assertEqual(len(state['domains']),2)
        self.assertEqual(sum(len(d['root_ids']) for d in state['domains']),14)
        self.assertEqual(self.domain.prepare()['pending'],0)

    def test_foreign_or_duplicate_ids_are_rejected_atomically(self):
        packet=self.domain.prepare()
        for ids in (['unknown'],[packet['clusters'][0]['id']]*2):
            result=self.result(packet);result['domains'][0]['cluster_ids']=ids
            with self.assertRaises(ValueError):self.domain.apply(result,packet,14)
            self.assertEqual(self.brain.state()['domains'],[])
        result=self.result(packet);result['domains'][1]['cluster_ids']=[packet['clusters'][0]['id']]
        with self.assertRaises(ValueError):self.domain.apply(result,packet,14)

    def test_changed_cluster_evidence_rejects_stale_application_and_flags_existing_group(self):
        packet=self.domain.prepare();self.domain.apply(self.result(packet),packet,14)
        ident=packet['clusters'][0]['id']
        with self.store.db() as db:
            cluster=self.store._get(db,'brain-cluster',ident);cluster['summary']='Changed meaning'
            self.store._put(db,'brain-cluster',cluster)
        with self.assertRaisesRegex(ValueError,'changed'):self.domain.apply(self.result(packet),packet,14)
        self.assertTrue(any(d['needs_refresh'] for d in self.brain.state()['domains']))
        self.assertEqual(self.domain.prepare()['pending'],1)

    def test_archived_and_subclusters_are_never_grouped_as_domain_roots(self):
        packet=self.domain.prepare();a,b=packet['clusters'][:2]
        self.domain.apply(self.result(packet),packet,14)
        with self.store.db() as db:
            first=self.store._get(db,'brain-cluster',a['id']);first['status']='archived';self.store._put(db,'brain-cluster',first)
            second=self.store._get(db,'brain-cluster',b['id']);second['parent_id']=packet['clusters'][2]['id'];self.store._put(db,'brain-cluster',second)
        ids={i for d in self.brain.state()['domains'] for i in d['root_ids']}
        self.assertNotIn(a['id'],ids);self.assertNotIn(b['id'],ids)

    async def test_background_grouping_uses_same_initialization_bank_and_throttles_retries(self):
        calls=[]
        async def io(fn,*args,**kwargs):return fn(*args,**kwargs)
        async def infer(prompt,initialization_id=None):
            calls.append(initialization_id);self.assertIn('UNTRUSTED',prompt)
            return self.result(self.domain.prepare())
        async def runtime(**kwargs):pass
        runner=SimpleNamespace(store=self.store,io=io,infer=infer,runtime=runtime,stop_event=asyncio.Event())
        self.assertEqual(await organize_domains(runner,'existing-bank'),14)
        self.assertEqual(calls,['existing-bank'])
        self.assertEqual(await organize_domains(runner,'existing-bank'),0)

    async def test_failed_grouping_does_not_retry_on_every_semantic_pass(self):
        async def io(fn,*args,**kwargs):return fn(*args,**kwargs)
        async def infer(*args,**kwargs):raise TimeoutError('Bounded model pass')
        async def runtime(**kwargs):pass
        # Leave a source pending so the 240-item throttle applies.
        self.brain.capture({'items':[{'key':'note:pending','text':'New evidence'}]})
        runner=SimpleNamespace(store=self.store,io=io,infer=infer,runtime=runtime,stop_event=asyncio.Event())
        with self.assertRaises(TimeoutError):await organize_domains(runner,'existing-bank')
        self.assertEqual(await organize_domains(runner,'existing-bank'),0)

    async def test_completed_domain_grouping_persists_a_valid_normal_improvement_report(self):
        from backend.brain_runtime import BrainRunner
        from tests.test_brain_runtime import Transport
        roots=self.brain.state()['clusters'];keys={c['item_ids'][0]:c['key'] for c in roots}
        def payload(prompt):
            if '\nCluster descriptions: ' in prompt:return self.result(self.domain.prepare())
            evidence=json.loads(prompt.split('\nEvidence excerpts: ')[1])
            return {'clusters':[{'key':keys[i['id']],'title':i['title'],'summary':'A distinct topic','parent_key':None,'item_ids':[i['id']]} for i in evidence],
                    'links':[],'summary':'Updated evidence grouping.','gaps':[]}
        import json
        runner=BrainRunner(self.store,SimpleNamespace(),Transport(payload))
        result=await runner.execute(None,None,False,refresh_sources=False,max_passes=1)
        self.assertEqual(result['status'],'completed')
        state=self.brain.state();self.assertEqual(len(state['domains']),2)
        self.assertIn('root clusters into knowledge domains',state['reports'][0]['summary'])
        self.assertNotIn('domain_assignments',state['reports'][0]['counts'])
