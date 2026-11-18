import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from backend.store import Store
from backend.brain import Brain, readable_html


class BrainTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.store=Store(self.root/'data');self.brain=Brain(self.store)
    def tearDown(self):self.tmp.cleanup()
    def add(self,key='artifact:a',text='Memory bandwidth limits model serving',**extra):
        return self.brain.capture({'items':[{'key':key,'title':key,'kind':'artifact','text':text,'revision':'1','url':'/artifacts/a',**extra}]})['items'][0]
    def analysis(self,batch):
        return {'clusters':[{'key':'models','title':'Models','summary':'Model operations','parent_key':None,'item_ids':[batch[0]['id']]},
                {'key':'serving','title':'Inference serving','summary':'GPU memory and inference','parent_key':'models','item_ids':[batch[-1]['id']]}],
                'links':[{'from_key':'models','to_key':'serving','type':'depends_on','score':.81,'reason':'The supplied source links model serving to memory bandwidth','evidence_ids':[batch[0]['id']]}],
                'summary':'Connected model operations and serving','gaps':[]}
    def test_capture_replay_and_source_revision_keep_original_history(self):
        item=self.add();again=self.add();self.assertEqual(item,again)
        first=self.brain.report('First capture');self.assertEqual(first['counts']['new'],1)
        replay=self.add();self.assertEqual(replay['version_count'],1)
        report=self.brain.report('No change');self.assertEqual(report['counts']['new'],0);self.assertEqual(report['counts']['updated'],0);self.assertEqual(report['counts']['unchanged'],1)
        revised=self.add(text='Updated serving evidence',revision='2')
        self.assertEqual(revised['status'],'stale');self.assertEqual(revised['version_count'],2)
        with self.store.db() as db:stored=self.store._get(db,'brain-item',revised['id'])
        self.assertEqual(stored['versions'][0]['text'],'Memory bandwidth limits model serving')
        self.assertEqual(self.brain.report('Updated')['counts']['updated'],1)
    def test_semantic_analysis_is_two_levels_and_idempotent(self):
        self.add();batch=self.brain.model_input();result=self.analysis(batch)
        first=self.brain.apply_analysis(result,batch);second=self.brain.apply_analysis(result,batch)
        self.assertEqual(first['counts']['clusters'],2);self.assertEqual(first['counts']['links'],1)
        self.assertEqual(second['counts']['clusters'],0);self.assertEqual(second['counts']['links'],0)
        state=self.brain.state();self.assertEqual(len(state['clusters']),2);self.assertTrue(any(c['parent_id'] for c in state['clusters']))
        self.assertEqual(state['links'][0]['score_meaning'],'Semantic relationship relevance, not probability of factual truth')
        self.assertEqual(self.brain.model_input(),[])
        self.assertEqual(len(self.brain.model_input(include_current=True)),1)
    def test_depth_cycle_and_foreign_citations_refused_before_any_write(self):
        self.add();batch=self.brain.model_input()
        variants=[]
        bad=self.analysis(batch);bad['clusters'].append({'key':'deep','title':'Too deep','summary':'','parent_key':'serving','item_ids':[batch[0]['id']]});variants.append(bad)
        bad=self.analysis(batch);bad['clusters'][0]['parent_key']='serving';variants.append(bad)
        bad=self.analysis(batch);bad['clusters'][0]['item_ids']=['not-supplied'];variants.append(bad)
        bad=self.analysis(batch);bad['clusters'][0]['item_ids']=[];variants.append(bad)
        for value in variants:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):self.brain.apply_analysis(value,batch)
                self.assertEqual(self.brain.state()['clusters'],[]);self.assertEqual(self.brain.state()['links'],[])

    def test_unsupported_connections_are_dropped_not_fatal(self):
        # A proposed connection is optional: one that fails its evidence checks is
        # dropped and reported, while the supported subjects are still saved.
        self.add();batch=self.brain.model_input()
        variants=[]
        bad=self.analysis(batch);bad['links'][0]['evidence_ids']=['not-supplied'];variants.append(bad)
        bad=self.analysis(batch);bad['links'][0]['score']=1.01;variants.append(bad)
        bad=self.analysis(batch);bad['links'][0]['score']=True;variants.append(bad)
        bad=self.analysis(batch);bad['links'][0]['score']=float('nan');variants.append(bad)
        bad=self.analysis(batch);bad['links'][0]['to_key']='unknown';variants.append(bad)
        for value in variants:
            with self.subTest(value=value):
                applied=self.brain.apply_analysis(value,batch)
                self.assertTrue(applied['covered_ids'])
                self.assertTrue(any('proposed connection' in g for g in applied['gaps']))
                self.assertEqual(self.brain.state()['links'],[])
                self.assertTrue(self.brain.state()['clusters'])
    def test_incremental_batch_retains_unseen_items_and_graph(self):
        one=self.add();two=self.add('artifact:b','Separate deployment evidence')
        batch=self.brain.model_input();self.brain.apply_analysis({'clusters':[{'key':'models','title':'Models','summary':'Combined','parent_key':None,'item_ids':[x['id'] for x in batch]}],'links':[]},batch)
        self.add(text='Fresh memory evidence',revision='2');current=self.brain.model_input();self.assertEqual(len(current),1)
        self.brain.apply_analysis({'clusters':[{'key':'models','title':'Models','summary':'Revised model evidence','parent_key':None,'item_ids':[one['id']]}],'links':[]},current)
        cluster=self.brain.state()['clusters'][0];self.assertEqual(set(cluster['item_ids']),{one['id'],two['id']})
    def test_revised_or_withdrawn_evidence_invalidates_links_and_stale_answers(self):
        one=self.add();batch=self.brain.model_input();self.brain.apply_analysis(self.analysis(batch),batch)
        question_ref={'id':one['id'],'revision':'1','fingerprint':one['fingerprint']}
        self.add(revision='2')  # same text, new native revision still needs revalidation
        self.assertEqual(self.brain.state()['links'][0]['status'],'needs_refresh')
        with self.assertRaises(ValueError):self.brain.apply_analysis(self.analysis(batch),batch)
        with self.assertRaises(ValueError):self.brain.save_question('What do we know?',answer='A claim',citations=[question_ref])
        self.add(revision='2',status='withdrawn')
        item=self.brain.state()['items'][0];self.assertEqual(item['status'],'archived');self.assertEqual(item['cluster_ids'],[])
        self.assertEqual(self.brain.model_input(),[])
        self.assertEqual(self.brain.clean()['archived'],0)
    def test_distinct_originals_are_not_merged_for_equal_text(self):
        a=self.add();b=self.add('artifact:different');self.assertNotEqual(a['id'],b['id'])
        clean=self.brain.clean();self.assertEqual(clean['archived'],0);self.assertEqual(len(self.brain.state()['items']),2)
    def test_missing_analysis_members_remain_pending(self):
        a=self.add();b=self.add('artifact:b');batch=self.brain.model_input()
        result=self.brain.apply_analysis({'clusters':[{'key':'one','title':'One','summary':'','parent_key':None,'item_ids':[a['id']]}],'links':[]},batch)
        self.assertTrue(result['gaps']);self.assertEqual([x['id'] for x in self.brain.model_input()],[b['id']])
    def test_partial_response_preserves_omitted_items_existing_membership(self):
        a=self.add();b=self.add('artifact:b');batch=self.brain.model_input()
        self.brain.apply_analysis({'clusters':[{'key':'models','title':'Models','summary':'Both','parent_key':None,'item_ids':[a['id'],b['id']]}]},batch)
        self.add(revision='2');self.add('artifact:b',revision='2');batch=self.brain.model_input()
        self.brain.apply_analysis({'clusters':[{'key':'models','title':'Models','summary':'Refreshed only A','parent_key':None,'item_ids':[a['id']]}]},batch)
        state=self.brain.state();cluster=state['clusters'][0]
        self.assertEqual(set(cluster['item_ids']),{a['id'],b['id']});self.assertEqual(cluster['status'],'needs_refresh')
        self.assertEqual(next(i for i in state['items'] if i['id']==b['id'])['cluster_ids'],[cluster['id']])
        self.assertEqual([i['id'] for i in self.brain.model_input()],[b['id']])
    def test_reports_count_only_persisted_changes(self):
        report=self.brain.report('No changes',counts={'new':999,'clusters':999,'links':999})
        self.assertEqual(sum(report['counts'].values()),0)
        self.add();batch=self.brain.model_input();self.brain.apply_analysis(self.analysis(batch),batch)
        report=self.brain.report('Measured changes',counts={'clusters':0,'links':0})
        self.assertEqual(report['counts']['clusters'],2);self.assertEqual(report['counts']['links'],1)
    def test_config_cursor_and_runtime_survive_reopen(self):
        self.brain.configure({'native_cursor':{'artifacts':40},'daily_time':'02:30','timezone':'Europe/Paris'})
        self.brain.set_runtime({'status':'running','phase':'Gathering'})
        reopened=Brain(Store(self.store.path.parent));state=reopened.state()
        self.assertEqual(state['config']['native_cursor'],{'artifacts':40,'sessions':0});self.assertEqual(state['runtime']['phase'],'Gathering')
        with self.assertRaises(ValueError):self.brain.configure({'native_cursor':{'sessions':-1}})
        with self.assertRaises(ValueError):self.brain.configure({'daily_time':'25:10'})
    def test_bounded_folder_scan_resumes_skips_sensitive_and_symlink_files(self):
        folder=self.root/'documents';folder.mkdir()
        for n in range(4):(folder/f'{n}.md').write_text('Document '+str(n))
        (folder/'passwords.txt').write_text('MUST NOT READ');(folder/'.env').write_text('MUST NOT READ')
        (folder/'image.png').write_bytes(b'NOT TEXT');(folder/'linked.md').symlink_to(folder/'0.md')
        nested=folder/'sub';nested.mkdir();(nested/'nested.md').write_text('Nested concept')
        self.brain.configure({'folders':[str(folder)]})
        first=self.brain.scan_folders(max_files=2);self.assertEqual(first['counts']['new'],2);self.assertEqual(first['coverage'][0]['remaining'],3)
        self.brain.scan_folders(max_files=2);self.brain.scan_folders(max_files=2)
        state=self.brain.state();self.assertEqual(len(state['items']),5)
        self.assertFalse(any('MUST NOT READ' in item['text'] for item in state['items']))
        for p in folder.glob('*.md'):self.assertTrue(p.exists())
    def test_folder_scan_cannot_reach_an_unselected_directory(self):
        folder=self.root/'chosen';folder.mkdir();outside=self.root/'outside';outside.mkdir();(outside/'private.md').write_text('Not selected')
        (folder/'jump').symlink_to(outside,target_is_directory=True)
        self.brain.configure({'folders':[str(folder)]});self.brain.scan_folders();self.assertEqual(self.brain.state()['items'],[])
        with self.assertRaises(ValueError):self.brain.configure({'folders':['/']})
    def test_html_ignores_scripts_and_source_registry_is_provenance_only(self):
        source='<h1>Inference</h1><script>secret(); <b>fake</b></script><p>Memory matters</p><style>not knowledge</style>'
        self.assertNotIn('secret',readable_html(source));self.assertNotIn('not knowledge',readable_html(source))
        item=self.add(text=source,format='html',origin={'app':'forge','registry_id':'job-1','generation_url':'/apps/forge','registry':{'app_id':'forge','job_id':'job-1'}})
        self.assertIn('Memory matters',item['text']);self.assertEqual(item['origin']['registry']['job_id'],'job-1')
        self.assertTrue(any('registry' in x for x in self.brain.clean()['warnings']))
    def test_legacy_withdrawal_archives_only_that_adapters_items(self):
        a=self.add('legacy-a',origin={'legacy_source_id':'old-a'});b=self.add('native-b')
        with patch('backend.brain_legacy.existing_snapshots',return_value=[]):self.brain.import_existing()
        items={i['id']:i for i in self.brain.state()['items']}
        self.assertEqual(items[a['id']]['status'],'archived');self.assertEqual(items[b['id']]['status'],'active')
    def test_legacy_import_does_not_roll_a_live_native_capture_back(self):
        current=self.add('artifact:a',text='Current native artifact',revision='5',origin={'native_id':'a','artifact_version':5})
        old={'key':'artifact:a','title':'Old artifact','kind':'artifact','text':'Saved legacy snapshot',
             'revision':'1','url':'/artifacts/a','origin':{'legacy_source_id':'legacy-a'}}
        with patch('backend.brain_legacy.existing_snapshots',return_value=[old]):result=self.brain.import_existing()
        self.assertEqual(result['items'],0);self.assertEqual(self.brain.state()['items'][0],current)
    def test_bounded_folder_runs_eventually_visit_each_selected_root(self):
        roots=[]
        for name in ('first','second','third'):
            folder=self.root/name;folder.mkdir();roots.append(str(folder))
            for n in range(3):(folder/f'{n}.md').write_text(f'{name} document {n}')
        self.brain.configure({'folders':roots})
        for _ in range(9):self.brain.scan_folders(max_files=1)
        state=self.brain.state();self.assertEqual(len(state['items']),9)
        self.assertEqual({i['origin']['folder'] for i in state['items']},set(roots))
    def test_folder_capture_retains_native_coverage_and_observation_time(self):
        self.brain.capture({'items':[],'coverage':[{'kind':'artifacts','status':'partial','remaining':10}]})
        folder=self.root/'chosen';folder.mkdir();(folder/'one.md').write_text('Knowledge')
        self.brain.configure({'folders':[str(folder)]});self.brain.scan_folders()
        coverage=self.brain.state()['coverage']
        self.assertEqual(len(coverage),2)
        self.assertTrue(all(c.get('observed_at') for c in coverage))
        self.assertEqual(next(c for c in coverage if c.get('kind')=='artifacts')['remaining'],10)
    def test_answer_requires_current_known_citations(self):
        a=self.add();saved=self.brain.save_question('What is known?',answer='A sourced answer',citations=[a['id']])
        self.assertEqual(saved['citations'][0]['fingerprint'],a['fingerprint'])
        with self.assertRaises(ValueError):self.brain.save_question('What?',answer='Unknown',citations=['foreign'])
    def test_saved_answer_warns_when_cited_evidence_changes_without_rewriting_history(self):
        a=self.add();saved=self.brain.save_question('What is known?',answer='The original sourced answer',citations=[a['id']],gaps=['Original limitation'])
        self.add('artifact:unrelated',text='A different subject')
        current=self.brain.state()['questions'][0]
        self.assertTrue(current['evidence_current']);self.assertEqual(current['status'],'completed')
        self.add(revision='2',text='Revised source changes the original evidence')
        stale=self.brain.state()['questions'][0]
        self.assertFalse(stale['evidence_current']);self.assertEqual(stale['status'],'needs_refresh')
        self.assertEqual(stale['historical_status'],'completed');self.assertEqual(stale['answer'],saved['answer'])
        self.assertEqual(stale['citations'],saved['citations']);self.assertEqual(stale['outdated_evidence_ids'],[a['id']])
        self.assertIn('Supporting sources changed; ask again to refresh this answer.',stale['gaps'])
        with self.store.db() as db:historical=self.store._get(db,'brain-question',saved['id'])
        self.assertEqual(historical,saved)
        self.add(revision='2',status='withdrawn')
        self.assertFalse(self.brain.state()['questions'][0]['evidence_current'])
    def test_memory_configuration_keeps_distinct_durable_per_store_cursors(self):
        defaults=self.brain.state()['config']
        self.assertTrue(defaults['memories']);self.assertEqual(defaults['memory_cursor']['pages'],{})
        cursor={'store_name':'mate:Research notes','offset':3,'refresh_offset':7,
                'pages':{'default':{'offset':10,'refresh_offset':2},'mate:Research notes':{'offset':4,'refresh_offset':1}}}
        self.brain.configure({'native_cursor':{'sessions':9},'memory_cursor':cursor})
        self.brain.configure({'memory_cursor':{'store_name':'default'}})
        reopened=Brain(Store(self.store.path.parent)).state()['config']
        self.assertEqual(reopened['memory_cursor'],{**cursor,'store_name':'default'})
        self.assertEqual(reopened['native_cursor'],{'artifacts':0,'sessions':9})
        invalid=[{'memories':'false'},{'memory_cursor':{'offset':-1}}, {'memory_cursor':{'refresh_offset':True}},
                 {'memory_cursor':{'store_name':'bad\nname'}},{'memory_cursor':{'unexpected':0}},
                 {'memory_cursor':{'pages':{'default':{'offset':False}}}},
                 {'memory_cursor':{'pages':{'default':{'unknown':1}}}},
                 {'memory_cursor':{'pages':{str(i):{'offset':0} for i in range(201)}}}]
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):self.brain.configure(value)
        self.assertEqual(self.brain.state()['config'],reopened)
    def test_memory_off_archives_only_native_snapshots_and_invalidates_their_evidence(self):
        origin={'source_type':'native_memory','memory_store':'mate:research','memory_record_id':'record-1',
                'memory_kind':'fact','memory_revision':'r1','owner_member':'mate-1','source_session':'conversation-1',
                'source_key':'source-1','memory_derived':True,'source_ref':'artifact:original',
                'derived_from':'reviewed original','lineage':[{'source':'artifact:original','revision':2}]}
        memory=self.add('memory:opaque-key',text='Remembered memory evidence',kind='note',origin=origin)
        self.assertEqual(memory['kind'],'memory');self.assertEqual(json.loads(memory['origin']['lineage']),origin['lineage'])
        for key in origin:
            if key!='lineage':self.assertEqual(memory['origin'][key],origin[key])
        legacy=self.add('legacy:user-memory',text='User deliberately saved excerpt',kind='memory_excerpt',origin={'source_type':'user_memory_excerpt'})
        batch=[i for i in self.brain.model_input() if i['id']==memory['id']]
        self.brain.apply_analysis(self.analysis(batch),batch)
        answer=self.brain.save_question('What did we remember?',answer='The remembered answer',citations=[memory['id']])
        self.brain.configure({'memories':False})
        state=self.brain.state();items={i['id']:i for i in state['items']}
        self.assertEqual(items[memory['id']]['status'],'archived');self.assertEqual(items[memory['id']]['version_count'],2)
        self.assertEqual(items[legacy['id']]['status'],'active');self.assertEqual(state['links'][0]['status'],'needs_refresh')
        self.assertEqual(state['questions'][0]['status'],'needs_refresh');self.assertEqual(state['questions'][0]['answer'],answer['answer'])
        self.assertNotIn(memory['id'],[i['id'] for i in self.brain.model_input(include_current=True)])
        with self.assertRaises(ValueError):self.brain.apply_analysis(self.analysis(batch),batch)
        with self.assertRaises(ValueError):self.brain.save_question('Use it again?',answer='Old memory',citations=[memory['id']])
        with self.store.db() as db:history=self.store._get(db,'brain-item',memory['id'])
        self.assertEqual([v['text'] for v in history['versions']],['Remembered memory evidence']*2)
        self.assertEqual(self.brain.reconcile_memory_scope()['counts']['archived'],0)
        self.brain.configure({'memories':True})
        self.assertEqual(next(i for i in self.brain.state()['items'] if i['id']==memory['id'])['status'],'archived')
        refreshed=self.add('memory:opaque-key',text='Remembered memory evidence',kind='note',origin=origin)
        self.assertEqual(refreshed['status'],'stale');self.assertEqual(refreshed['version_count'],3)
    def test_late_memory_capture_cannot_reactivate_an_off_source(self):
        origin={'source_type':'native_memory','memory_store':'default','memory_record_id':'old'}
        memory=self.add('memory:old',text='Original remembered text',kind='memory',origin=origin)
        self.brain.configure({'memories':False})
        late=self.brain.capture({'items':[{'key':'memory:old','kind':'memory','title':'Late capture','text':'Late changed body','origin':origin},
             {'key':'memory:new','kind':'memory','title':'Late new memory','text':'Must not enter knowledge','origin':{**origin,'memory_record_id':'new'}}]})
        self.assertEqual(late['ignored'],2);self.assertEqual(sum(late['counts'].values()),0)
        self.assertEqual(len(self.brain.state()['items']),1)
        self.assertEqual(self.brain.state()['items'][0]['version_count'],2)
        spoofed=self.brain.capture({'items':[{'key':'memory:old','text':'Late body with missing memory marker'}]})
        self.assertEqual(spoofed['ignored'],1);self.assertEqual(self.brain.state()['items'][0]['version_count'],2)
    def test_memory_scope_guards_apply_even_before_a_stale_scope_is_reconciled(self):
        memory=self.add('memory:race',text='Scoped remembered evidence',kind='memory',origin={'source_type':'native_memory','memory_store':'default','memory_record_id':'race'})
        batch=self.brain.model_input();self.brain.save_question('Remember?',answer='Saved answer',citations=[memory['id']])
        with self.store.db() as db:
            config=self.brain._config(db);config['memories']=False;self.brain._save(db,'config',config)
        self.assertEqual(self.brain.state()['items'][0]['status'],'archived')
        self.assertFalse(self.brain.state()['questions'][0]['evidence_current']);self.assertEqual(self.brain.model_input(),[])
        with self.assertRaises(ValueError):self.brain.apply_analysis(self.analysis(batch),batch)
        with self.assertRaises(ValueError):self.brain.save_question('Remember?',answer='New answer',citations=[memory['id']])
        self.assertEqual(self.brain.reconcile_memory_scope()['counts']['archived'],1)
    def test_generated_session_cleanup_has_exact_scope_and_preserves_history(self):
        keys=['session:personal-hub-brain-abc','session:dashboard:personal-hub-maint-abc-1',
              'session:dashboard_personal-hub-brain-def','session:dashboard:personal-hub-maintenance-user',
              'session:dashboard:other-app-brain-abc','artifact:personal-hub-brain-abc']
        rows=[self.add('seed:'+str(n),text='Retained original '+str(n),kind='session' if n<5 else 'artifact') for n in range(len(keys))]
        batch=[i for i in self.brain.model_input() if i['id']==rows[0]['id']]
        self.brain.apply_analysis(self.analysis(batch),batch)
        self.brain.save_question('What was said?',answer='Historical processing answer',citations=[rows[0]['id']])
        # Model a pre-filter capture made by the previous application version.
        with self.store.db() as db:
            for item,key in zip(rows,keys):
                old=self.store._get(db,'brain-item',item['id']);old['key']=key;self.store._put(db,'brain-item',old)
        result=self.brain.reconcile_generated_sources();self.assertEqual(result['counts']['archived'],3)
        state=self.brain.state();items={i['id']:i for i in state['items']}
        for n,item in enumerate(rows):
            self.assertEqual(items[item['id']]['status'],'archived' if n<3 else 'active')
            self.assertEqual(items[item['id']]['version_count'],2 if n<3 else 1)
            self.assertEqual(items[item['id']]['text'],'Retained original '+str(n))
        self.assertEqual(state['links'][0]['status'],'needs_refresh');self.assertFalse(state['questions'][0]['evidence_current'])
        self.assertEqual(self.brain.reconcile_generated_sources()['counts']['archived'],0)
        blocked=self.brain.capture({'items':[{'key':keys[0],'kind':'session','text':'Self-generated output'}]})
        self.assertEqual(blocked['ignored'],1);self.assertEqual(self.brain.clean()['archived'],0)


if __name__=='__main__':unittest.main()
