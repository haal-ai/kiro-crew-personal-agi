import asyncio
import json
import tempfile
import unittest
from types import SimpleNamespace
from backend.store import Store
from backend.brain import Brain
from backend.knowledge_quality import assess, KnowledgePreparation, relevant_clusters
from backend.initialization_runner import knowledge_stats
from backend.brain_runtime import BrainRunner
from backend.initialization import Initialization
from backend.maintenance import Maintenance
from tests.test_brain_runtime import Transport


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(self.temp.name);self.brain=Brain(self.store)

    def capture(self,key,text,kind='memory',**extra):
        self.brain.capture({'items':[dict(key=key,title=key,text=text,kind=kind,**extra)]})
        return next(i for i in self.brain.state()['items'] if i['key']==key)

    def test_memory_findings_and_failed_experiments_remain_knowledge(self):
        item=self.capture('memory:experiment','The experiment failed because concurrent GPU jobs contaminated timings.')
        self.assertTrue(assess(item)['organize'])
        self.assertEqual(assess(item)['role'],'knowledge_and_history')

    def test_preference_is_retained_without_becoming_a_topic(self):
        item=self.capture('memory:preference',json.dumps({'category':'preference','rule':'Preserve approved wording.'}))
        self.brain.configure({'economical':True})
        self.assertEqual(self.brain.model_input(),[])
        self.assertEqual(knowledge_stats(self.store)['pending'],0)
        self.assertEqual(self.brain.state()['items'][0]['status'],'active')
        self.assertTrue(assess(item)['lifecycle_available'])

    def test_recoverable_archive_preserves_versions_and_other_account(self):
        item=self.capture('session:greeting','[user]\nhello\n\n[assistant]\nHello!',kind='session')
        result=KnowledgePreparation(self.store).prepare(archive=True)
        archived=self.brain.state()['items'][0]
        self.assertEqual(archived['status'],'archived');self.assertEqual(archived['version_count'],2)
        self.assertEqual(archived['text'],item['text'])
        with tempfile.TemporaryDirectory() as other:
            self.assertEqual(Brain(Store(other)).state()['items'],[])
        self.assertFalse(result['semantically_complete']);self.assertEqual(result['ai_calls'],0)

    def test_player_controls_are_an_extraction_gap_not_knowledge(self):
        item=self.capture('artifact:deck','A real deck\n1 / 12\nPrev Next Narrate Auto Voice',kind='artifact')
        self.assertEqual(assess(item)['role'],'repair')
        self.brain.configure({'economical':True})
        self.assertEqual(self.brain.model_input(),[])
        self.assertEqual(self.brain.state()['items'][0]['status'],'active')

    def test_relevant_existing_cluster_beyond_first_hundred_is_retrieved(self):
        clusters=[{'key':'other-'+str(i),'title':'Unrelated area '+str(i),'summary':'Other','item_ids':[]} for i in range(140)]
        clusters.append({'key':'cache','title':'GPU KV cache','summary':'Inference memory','item_ids':[]})
        result=relevant_clusters(clusters,[{'id':'one','title':'KV cache GPU','text':'GPU inference memory'}],1000)
        self.assertEqual(result[0]['key'],'cache')

    def test_semantic_history_preserves_original_and_counts_as_processed(self):
        item=self.capture('memory:event','The deployment was postponed awaiting a design review.')
        batch=self.brain.model_input()
        self.brain.apply_analysis({'clusters':[],'dispositions':[{'id':item['id'],'role':'history','quote':'deployment was postponed','reason':'Application chronology; no new topic needed.'}]},batch)
        self.brain.configure({'economical':True})
        self.assertEqual(knowledge_stats(self.store)['pending'],0)
        self.assertEqual(self.brain.state()['items'][0]['status'],'active')
        self.assertEqual(self.brain.state()['items'][0]['semantic_disposition']['role'],'history')

    def test_foreign_stale_or_invented_disposition_is_rejected(self):
        item=self.capture('memory:one','A design decision with meaningful consequences.')
        batch=self.brain.model_input()
        for ident,quote in [('foreign','design'),(item['id'],'fabricated quote')]:
            applied=self.brain.apply_analysis({'dispositions':[{'id':ident,'role':'incidental','quote':quote,'reason':'Not useful'}]},batch)
            self.assertEqual(applied['covered_ids'],[],'an unmatched tag is dropped, never guessed')
            self.assertTrue(any('content tag' in g for g in applied['gaps']))
            current=next(i for i in self.brain.state()['items'] if i['id']==item['id'])
            self.assertNotEqual(current.get('status'),'archived');self.assertNotEqual(current.get('analyzed_fingerprint'),current.get('fingerprint'),'the item stays pending')
        self.brain.capture({'items':[{'key':'memory:one','text':'Changed content','kind':'memory'}]})
        with self.assertRaises(ValueError):self.brain.apply_analysis({'dispositions':[{'id':item['id'],'role':'history','quote':'design','reason':'Historical'}]},batch)

    def test_partial_record_cannot_be_archived_as_useless(self):
        self.capture('session:long','[user]\nhello\n'+('Useful scientific explanation. '*1000),kind='session')
        batch=self.brain.model_input(max_characters=500)
        applied=self.brain.apply_analysis({'dispositions':[{'id':batch[0]['id'],'role':'incidental','quote':'hello','reason':'Greeting'}]},batch)
        self.assertEqual(applied['covered_ids'],[])
        current=next(i for i in self.brain.state()['items'] if i['id']==batch[0]['id'])
        self.assertNotEqual(current.get('status'),'archived','a partly read record is never archived as useless')

    def test_completion_mode_preserves_accumulated_charge_and_exact_stop_requirement(self):
        bank=Initialization(self.store);run=bank.start('bounded',120)
        bank.update(run['id'],completion_driven=True,status='running')
        with self.store.db() as db:
            ledger=self.store._get(db,'maintenance-day',run['ledger_id']);ledger['charged_seconds']=300
            self.store._put(db,'maintenance-day',ledger)
        bank.resume(run['id'])
        claim=Maintenance(self.store).claim_initialization('personal-hub-brain-exact','personal-hub-brain-exact',run['id'])
        self.assertTrue(claim['dispatch']);self.assertEqual(bank.get(run['id'])['charged_seconds'],420)
        with self.assertRaises(ValueError):bank.resume(run['id'])


class SemanticPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_invalid_citation_is_corrected_without_relaxing_validation(self):
        with tempfile.TemporaryDirectory() as path:
            store=Store(path);brain=Brain(store);brain.configure({'economical':True})
            item=brain.capture({'items':[{'key':'note:source','title':'GPU memory','text':'KV cache stores attention keys and values.'}]})['items'][0]
            calls=[]
            def payload(prompt):
                calls.append(prompt)
                ident=item['id']+'x' if len(calls)==1 else item['id']
                return {'clusters':[{'key':'gpu','title':'GPU memory','item_ids':[ident]}],'summary':'Source organized'}
            native=Transport(payload);runner=BrainRunner(store,SimpleNamespace(),native)
            await runner.start(refresh_sources=False);await asyncio.wait_for(runner.task,10)
            self.assertEqual(native.launches,2)
            self.assertIn('exhaustive allowlist',calls[1])
            self.assertEqual(brain.state()['clusters'][0]['item_ids'],[item['id']])

    async def test_second_invalid_citation_still_fails_without_saving_a_graph(self):
        with tempfile.TemporaryDirectory() as path:
            store=Store(path);brain=Brain(store);brain.configure({'economical':True})
            item=brain.capture({'items':[{'key':'note:source','text':'A substantive knowledge source.'}]})['items'][0]
            native=Transport({'clusters':[{'key':'invented','title':'Invented','item_ids':[item['id']+'x']}]})
            runner=BrainRunner(store,SimpleNamespace(),native)
            await runner.start(refresh_sources=False);await asyncio.wait_for(runner.task,10)
            self.assertEqual(native.launches,2)
            self.assertEqual(brain.state()['runtime']['status'],'failed')
            self.assertEqual(brain.state()['clusters'],[])
            self.assertEqual(brain.state()['items'][0]['status'],'active')

    async def test_domains_precede_per_cluster_ai_review_and_completion(self):
        with tempfile.TemporaryDirectory() as path:
            store=Store(path);brain=Brain(store)
            brain.capture({'items':[{'key':'note:'+str(i),'text':'GPU inference explanation '+str(i),'title':'GPU '+str(i)} for i in range(12)]})
            batch=brain.model_input()
            brain.apply_analysis({'clusters':[{'key':'topic-'+str(n),'title':'GPU subject '+str(n),'item_ids':[i['id']]} for n,i in enumerate(batch)]},batch)
            brain.configure({'economical':True})
            order=[]
            def payload(prompt):
                if 'Cluster descriptions: ' in prompt:
                    order.append('domains');rows=json.loads(prompt.split('Cluster descriptions: ')[1])
                    return {'domains':[{'key':'inference','title':'Inference','summary':'AI memory subjects','cluster_ids':[r['id'] for r in rows]}]}
                order.append('cluster');rows=json.loads(prompt.split('Evidence excerpts: ')[1].split('\nSEMANTIC CONTENT REVIEW:')[0])
                return {'clusters':[{'key':'topic-0','title':'GPU subject','item_ids':[r['id'] for r in rows]}],'summary':'Semantic review completed'}
            transport=Transport(payload);runner=BrainRunner(store,SimpleNamespace(),transport)
            run=runner.initialization.bank.start('semantic-order',14400)
            runner.initialization.bank.update(run['id'],capture_complete=True,capture_scope={'artifacts':True,'sessions':True,'memories':True,'folders':[]},local_sources={'done':True})
            await runner.initialization.action({'action':'resume','id':run['id'],'until_complete':True})
            await asyncio.wait_for(runner.task,15)
            saved=runner.initialization.bank.get(run['id'])
            self.assertEqual(saved['status'],'completed',saved.get('error'))
            self.assertEqual(order[0],'domains');self.assertIn('cluster',order)
            self.assertEqual(saved['progress']['clusters_reviewed'],12)
            self.assertEqual(knowledge_stats(store)['pending'],0)


class ConflictingTagTests(QualityTests):
    def test_item_grouped_and_tagged_is_kept_as_knowledge(self):
        item = self.capture('memory:both', 'A design decision with meaningful consequences.')
        batch = self.brain.model_input()
        applied = self.brain.apply_analysis({'clusters': [{'key': 'design', 'title': 'Design', 'summary': 'Decisions matter.',
            'parent_key': None, 'item_ids': [item['id']]}], 'links': [],
            'dispositions': [{'id': item['id'], 'role': 'history', 'quote': 'design', 'reason': 'Log'}],
            'summary': 'ok', 'gaps': []}, batch)
        self.assertEqual(applied['covered_ids'], [item['id']])
        self.assertTrue(any('kept as knowledge' in g for g in applied['gaps']))
        self.assertEqual([c['title'] for c in self.brain.state()['clusters']], ['Design'])
