import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from backend.store import Store
from backend.library import Library
from backend.maintenance import Maintenance
from backend.portable_knowledge import PortableKnowledge, digest, load_bundle
from backend.knowledge_exposure import KnowledgeExposure


class PortableKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.store=Store(self.root/'alice'); self.lib=Library(self.store)
        self.source=self.store.capture({'key':'native:one','kind':'artifact','title':'Selected evidence','text':'Original evidence v1','url':'https://example.invalid/original','native_id':'external-one'})
        self.store.capture({'key':'native:one','kind':'artifact','title':'Selected evidence','text':'Original evidence v2','url':'https://example.invalid/original','native_id':'external-one'})
        self.source=self.store.state()['sources'][0]
        self.a=self.lib.save({'title':'One','sources':[self.source['id']]})
        self.b=self.lib.save({'title':'Two','sources':[self.source['id']]})
        run=self.store.start({'workflow':'consolidate','subject_id':self.a['id'],'sources':[self.source['id']],'principles':'RAW PRIVATE PROMPT MUST NOT TRAVEL'})
        self.ref={'id':self.source['id'],'version':2}
        for i in range(3):
            run=self.store.complete_stage(run['id'],{'index':i,'result':{'text':f"Generated conclusion [S:{self.source['id']}@2]",'citations':[self.ref],
                'proposals':[{'text':'Open issue','category':'question','citations':[self.ref]}]}})
        self.run=self.store.decision(run['id'],'approved','Reviewed conclusion')
        relation=self.lib.relate({'from':self.a['id'],'to':self.b['id'],'reason':'Same evidence','citations':[self.ref]})
        self.lib.review_relation(relation['id'],'accept','Reviewed link')
        self.relation=self.lib.review_relation(relation['id'],'dismiss','Keep dissent')
        maintenance=Maintenance(self.store)
        for _ in range(2):
            maintenance.archive('relation',relation['id'],{'reason':'expired_status','verified_at':'2026-10-29','verification':'Review complete','expired':True})
            maintenance.restore('relation',relation['id'])
        self.portable=PortableKnowledge(self.store)
        self.target=Store(self.root/'bob'); self.destination=PortableKnowledge(self.target)

    def exported(self,bodies=False):
        return self.portable.export({'include_captured_excerpts':bodies,'snapshot_source_ids':[self.source['id']] if bodies else []})['bundle']

    def apply(self,bundle,target=None):
        target=target or self.destination
        preview=target.preview({'bundle':bundle})
        self.assertTrue(preview['can_apply'],preview)
        return target.apply({'bundle':bundle,'bundle_digest':preview['bundle_digest'],'target_fingerprint':preview['target_fingerprint'],'confirm':True})

    def rows(self,store):
        with store.db() as db:return [tuple(r) for r in db.execute('SELECT kind,id,body FROM records ORDER BY kind,id')]

    def resign(self,bundle):
        for entry in bundle['records']+bundle['source_manifest']:entry['checksum']=digest(entry['body'])
        bundle['checksum']=digest({k:v for k,v in bundle.items() if k!='checksum'})
        return bundle

    def test_fresh_physical_database_roundtrip_graph_history_and_all_revision_bodies(self):
        before=self.rows(self.store); bundle=self.exported(True)
        result=self.apply(bundle)
        self.assertNotEqual(self.store.path,self.target.path)
        self.assertEqual(result['collection_id'],bundle['collection_id'])
        again=self.destination.export({'include_captured_excerpts':True,'snapshot_source_ids':[self.source['id']]})['bundle']
        self.assertEqual(again['records'],bundle['records'])
        self.assertEqual(again['source_manifest'],bundle['source_manifest'])
        self.assertEqual(len([r for r in again['records'] if r['kind']=='maintenance-history']),4)
        with self.target.db() as db:
            relation=self.target._get(db,'relation',self.relation['id'])
            self.assertEqual(relation['state'],'dismissed')
            self.assertEqual([e['action'] for e in relation['review_history']],['accept','dismiss'])
            self.assertFalse(self.target._get(db,'maintenance-visibility','relation:'+relation['id'])['archived'])
        self.assertEqual(self.rows(self.store),before)
        self.assertTrue(result['missing_external_originals'])
        self.assertEqual(result['missing_snapshots'],[])

    def test_default_manifest_has_no_bodies_prompts_runtime_and_guards_synthesis(self):
        with self.store.db() as db:self.store._put(db,'maintenance-lease',{'id':'live','state':'active','private':'do-not-export'})
        bundle=self.portable.export({})['bundle']; encoded=json.dumps(bundle)
        self.assertNotIn('RAW PRIVATE PROMPT',encoded); self.assertNotIn('do-not-export',encoded)
        self.assertNotIn('Original evidence',encoded)
        self.assertEqual([v['version'] for v in bundle['source_manifest'][0]['body']['versions']],[1,2])
        result=self.apply(bundle); self.assertEqual(len(result['missing_snapshots']),2)
        with self.target.db() as db:
            source=self.target._get(db,'source',self.source['id'])
            self.assertFalse(self.target.citation_current(db,source,self.ref))
            self.assertEqual(source['versions'][-1]['hash'],self.source['versions'][-1]['hash'])
        with self.assertRaises(ValueError):self.target.start({'workflow':'consolidate','sources':[self.source['id']]})
        with self.assertRaises(ValueError):Library(self.target).review_relation(self.relation['id'],'accept')
        self.assertEqual(self.target.search('Selected'),[])
        with self.assertRaises(ValueError):self.target.export(self.run['id'])
        view=Library(self.target).view(include_archived=True)
        self.assertIsNone(next(s for s in view['subjects'] if s['id']==self.a['id'])['understanding'])

    def test_memory_excluded_even_when_optional_snapshots_requested(self):
        memory=self.store.capture({'key':'private-memory','kind':'memory_excerpt','text':'MEMORY PRIVATE BODY'})
        self.lib.save({'title':'MEMORY PRIVATE TITLE','sources':[memory['id']]})
        bundle=self.exported(True)
        self.assertNotIn('MEMORY PRIVATE',json.dumps(bundle))
        self.assertEqual(bundle['disclosure']['excluded_memory_subjects'],1)
        forged=copy.deepcopy(bundle); forged['source_manifest'][0]['body']['kind']='memory_excerpt'
        with self.assertRaises(ValueError):self.destination.preview({'bundle':self.resign(forged)})

    def test_subset_never_copies_other_subject_or_external_evidence(self):
        other=self.store.capture({'key':'other','text':'UNSELECTED ORIGINAL'})
        self.lib.save({'title':'UNSELECTED SUBJECT','sources':[other['id']]})
        bundle=self.portable.export({'subject_ids':[self.a['id']]})['bundle']
        self.assertNotIn('UNSELECTED',json.dumps(bundle))
        self.assertFalse(any(e['kind']=='relation' for e in bundle['records']))

    def test_stale_destination_fingerprint_refuses_every_insert(self):
        bundle=self.exported(); preview=self.destination.preview({'bundle':bundle})
        self.target.capture({'text':'New local evidence'})
        before=self.rows(self.target)
        with self.assertRaisesRegex(ValueError,'stale'):
            self.destination.apply({'bundle':bundle,'bundle_digest':preview['bundle_digest'],'target_fingerprint':preview['target_fingerprint'],'confirm':True})
        self.assertEqual(self.rows(self.target),before)

    def test_same_bundle_apply_is_idempotent_and_never_replays_jobs_or_settings(self):
        Maintenance(self.target).settings({'dreaming':{'budget_seconds':1700}})
        with self.target.db() as db:
            db.execute("INSERT INTO settings VALUES('capture',?)",(json.dumps({'text':'keep local draft'}),))
        bundle=self.exported(True); self.apply(bundle)
        before=self.rows(self.target); result=self.apply(bundle)
        self.assertEqual(result['applied'],0); self.assertTrue(result['idempotent'])
        self.assertEqual(self.rows(self.target),before)
        self.assertEqual(Maintenance(self.target).settings()['dreaming']['budget_seconds'],1700)
        self.assertEqual(self.target.capture_draft()['text'],'keep local draft')
        with self.target.db() as db:
            self.assertEqual(self.target._list(db,'maintenance-lease'),[])
            self.assertIsNone(db.execute("SELECT body FROM settings WHERE id='knowledge-exposure'").fetchone())
        for operation in (lambda:self.target.prompt(self.run['id']),lambda:self.target.stage_launch(self.run['id'],'auto'),lambda:self.target.complete_stage(self.run['id'],{})):
            with self.assertRaisesRegex(ValueError,'historical'):operation()

    def test_conflicting_identity_and_same_id_body_never_overwrite(self):
        self.target.capture({'text':'Local unrelated knowledge'})
        before=self.rows(self.target); preview=self.destination.preview({'bundle':self.exported()})
        self.assertFalse(preview['can_apply']); self.assertEqual(preview['conflicts'][0]['code'],'collection_identity_conflict')
        bundle=self.exported(); preview=self.destination.preview({'bundle':bundle})
        with self.assertRaises(ValueError):
            self.destination.apply({'bundle':bundle,'bundle_digest':preview['bundle_digest'],'target_fingerprint':preview['target_fingerprint'],'confirm':True})
        self.assertEqual(self.rows(self.target),before)
        self.apply(self.exported(True),self.portable)  # exact duplicates in original account
        changed=self.exported(True)
        next(e for e in changed['records'] if e['kind']=='subject')['body']['title']='Different title'
        result=self.portable.preview({'bundle':self.resign(changed)})
        self.assertTrue(any(e['code']=='record_content_conflict' for e in result['conflicts']))

    def test_manifest_can_be_fulfilled_only_by_matching_historical_bodies(self):
        self.apply(self.exported())
        hydrated=self.apply(self.exported(True))
        self.assertEqual(hydrated['applied'],1)
        with self.target.db() as db:
            source=self.target._get(db,'source',self.source['id'])
            self.assertEqual(source['versions'],self.exported(True)['source_manifest'][0]['body']['versions'])

    def test_invalid_json_checksums_references_and_opaque_payloads_leave_no_domain_writes(self):
        bundle=self.exported(True); before=self.rows(self.target)
        invalid=['{"format":"a","format":"b"}','{"value":NaN}','{"value":Infinity}']
        tampered=copy.deepcopy(bundle); tampered['records'][0]['body']['id']='../escape'; invalid.append(self.resign(tampered))
        tampered=copy.deepcopy(bundle); tampered['checksum']='0'*64; invalid.append(tampered)
        tampered=copy.deepcopy(bundle); tampered['source_manifest'][0]['body']['versions'][0]['text']='tampered'; invalid.append(self.resign(tampered))
        tampered=copy.deepcopy(bundle); tampered['source_manifest']=[]; invalid.append(self.resign(tampered))
        tampered=copy.deepcopy(bundle); next(e for e in tampered['records'] if e['kind']=='run')['body']['principles']='raw prompt'; invalid.append(self.resign(tampered))
        tampered=copy.deepcopy(bundle); next(e for e in tampered['records'] if e['kind']=='run')['body']['outputs'][0]['citations'][0]['version']=999; invalid.append(self.resign(tampered))
        tampered=copy.deepcopy(bundle); tampered['records'].append(copy.deepcopy(tampered['records'][0])); invalid.append(self.resign(tampered))
        tampered=copy.deepcopy(bundle); tampered['records'][0]['checksum']='0'*64
        tampered['checksum']=digest({k:v for k,v in tampered.items() if k!='checksum'}); invalid.append(tampered)
        tampered=copy.deepcopy(bundle); event=next(e for e in tampered['records'] if e['kind']=='maintenance-history' and e['body']['action']=='restore')
        event['body']['undoes']='missing-event'; invalid.append(self.resign(tampered))
        for value in invalid:
            with self.subTest(value=str(value)[:100]),self.assertRaises(ValueError):self.destination.preview({'bundle':value})
            self.assertEqual(self.rows(self.target),before)

    def test_derived_dreaming_proposals_keep_pinned_excerpt_coverage_without_jobs(self):
        text=self.source['versions'][-1]['text']; import hashlib
        coverage={'id':self.source['id'],'version':2,'hash':self.source['versions'][-1]['hash'],
                  'excerpt_start':0,'excerpt_end':len(text),'excerpt_hash':hashlib.sha256(text.encode()).hexdigest(),'total_characters':len(text)}
        with self.store.db() as db:self.store._put(db,'proposal',{'id':'dream-proposal','maintenance_run':'runtime-do-not-export','text':f"Insight [S:{self.source['id']}@2]",'category':'hypothesis','state':'proposed','citations':[self.ref],'evidence_coverage':[coverage],'analysis_scope':'selected_excerpts_only','created':'2026-10-29'})
        bundle=self.exported(); self.apply(bundle)
        with self.target.db() as db:
            proposal=self.target._get(db,'proposal','dream-proposal')
            self.assertEqual(proposal['evidence_coverage'],[coverage]); self.assertNotIn('maintenance_run',proposal)

    def test_exposure_off_selected_readonly_and_no_native_or_original_lookup(self):
        exposure=KnowledgeExposure(self.store)
        self.assertFalse(exposure.status()['enabled'])
        with self.assertRaises(ValueError):exposure.read()
        exposure.configure({'version':1,'enabled':True,'subject_ids':[self.a['id']],'run_ids':[self.run['id']]})
        before=self.rows(self.store)
        with patch('backend.repository_sources.git',side_effect=AssertionError('No original lookup')),patch('subprocess.run',side_effect=AssertionError('No native transport')):
            result=exposure.read()
        self.assertEqual(self.rows(self.store),before)
        self.assertFalse(any(e['kind']=='relation' for e in result['records']))
        self.assertEqual([e['kind'] for e in result['records']],['subject','run'])
        self.assertNotIn('Original evidence',json.dumps(result))
        self.assertNotIn('RAW PRIVATE PROMPT',json.dumps(result))
        self.assertFalse(KnowledgeExposure(self.target).status()['enabled'])

    def test_exposure_missing_archived_memory_and_unselected_records_are_withheld(self):
        self.apply(self.exported())
        exposure=KnowledgeExposure(self.target)
        exposure.configure({'version':1,'enabled':True,'subject_ids':[self.a['id']],'run_ids':[self.run['id']]})
        self.assertEqual(exposure.read()['records'],[])
        with self.assertRaises(ValueError):exposure.configure({'version':1,'enabled':True,'subject_ids':[self.b['id']],'run_ids':[self.run['id']]})
        memory=self.store.capture({'kind':'memory_excerpt','text':'Private Memory'})
        subject=self.lib.save({'title':'Private','sources':[memory['id']]})
        local=KnowledgeExposure(self.store); local.configure({'version':1,'enabled':True,'subject_ids':[subject['id']],'run_ids':[]})
        self.assertEqual(local.read()['records'],[])
        with self.store.db() as db:self.store._put(db,'maintenance-visibility',{'id':'subject:'+self.a['id'],'archived':True})
        local.configure({'version':1,'enabled':True,'subject_ids':[self.a['id']],'run_ids':[self.run['id']]})
        self.assertEqual(local.read()['records'],[])

    def test_native_engine_is_unavailable_not_a_shared_source_filter(self):
        self.assertEqual(KnowledgeExposure(self.store).status()['native_derived_index'],{'available':False,'reason':'no_public_app_owned_knowledge_store_capability'})
        for name in ('portable_knowledge.py','knowledge_exposure.py'):
            source=(Path(__file__).resolve().parents[1]/'backend'/name).read_text()
            self.assertNotIn('kiro_crew.knowledge',source)

    def test_size_record_limits_confirmation_and_preview_digest_are_enforced(self):
        bundle=self.exported(); before=self.rows(self.target)
        with patch('backend.portable_knowledge.MAX_BYTES',100),self.assertRaises(ValueError):self.destination.preview({'bundle':bundle})
        with patch('backend.portable_knowledge.MAX_RECORDS',1),self.assertRaises(ValueError):self.destination.preview({'bundle':bundle})
        preview=self.destination.preview({'bundle':bundle})
        request={'bundle':bundle,'bundle_digest':preview['bundle_digest'],'target_fingerprint':preview['target_fingerprint'],'confirm':True}
        with self.assertRaises(ValueError):self.destination.apply({**request,'confirm':False})
        with self.assertRaises(ValueError):self.destination.apply({**request,'bundle_digest':'0'*64})
        self.assertEqual(self.rows(self.target),before)
        with self.assertRaises(ValueError):self.portable.export({'include_captured_excerpts':True})
        with self.assertRaises(ValueError):self.portable.export({'include_captured_excerpts':True,'snapshot_source_ids':['not-selected']})

    def test_live_runtime_record_and_daily_ledger_cannot_be_moved_or_reset(self):
        maintenance=Maintenance(self.target)
        maintenance.claim('dreaming','native-test','personal-hub-maintenance-test',seconds=60)
        before=self.rows(self.target); state=maintenance.state()
        preview=self.destination.preview({'bundle':self.exported()})
        self.assertFalse(preview['can_apply'])
        self.assertEqual(maintenance.state(),state)
        self.assertEqual(self.rows(self.target),before)

    def test_withdrawal_keeps_history_and_cannot_be_recategorized_as_current(self):
        self.store.withdraw(self.source['id'])
        bundle=self.exported(True); self.apply(bundle)
        with self.target.db() as db:
            self.assertTrue(self.target._get(db,'source',self.source['id'])['withdrawn'])
            self.assertEqual(len(self.target._list(db,'source-withdrawal')),1)
            self.assertTrue(self.target._get(db,'run',self.run['id'])['stale'])
            self.assertEqual(self.target._get(db,'run',self.run['id'])['decision_rationale'],'Reviewed conclusion')
            self.assertFalse(self.target.citation_current(db,self.target._get(db,'source',self.source['id']),self.ref))

    def test_default_export_keeps_legacy_subjectless_generated_outputs(self):
        with self.store.db() as db:
            old=self.store._get(db,'run',self.run['id']); old['id']='legacy-standalone'; old.pop('subject_id')
            self.store._put(db,'run',old)
        bundle=self.exported(True); self.apply(bundle)
        expected=next(e['body']['outputs'] for e in bundle['records'] if e['kind']=='run' and e['body']['id']=='legacy-standalone')
        with self.target.db() as db:
            self.assertEqual(self.target._get(db,'run','legacy-standalone')['outputs'],expected)
        subset=self.portable.export({'subject_ids':[self.a['id']]})['bundle']
        self.assertFalse(any(e['body']['id']=='legacy-standalone' for e in subset['records']))

    def test_manifest_only_dreaming_refuses_before_native_admission(self):
        import asyncio
        from types import SimpleNamespace
        from backend.maintenance_runner import MaintenanceRunner
        self.apply(self.exported())
        class NoNative:
            def __getattr__(self,name):raise AssertionError('No native work may start: '+name)
        runner=MaintenanceRunner(self.target,SimpleNamespace(),transport=NoNative())
        before=Maintenance(self.target).state()
        with self.assertRaisesRegex(ValueError,'snapshot unavailable'):
            asyncio.run(runner.plan('dreaming',[self.a['id']]))
        self.assertEqual(Maintenance(self.target).state(),before)

    def test_exposure_only_accepted_relations_and_withheld_states_are_explicit(self):
        proposed=self.lib.relate({'from':self.a['id'],'to':self.b['id'],'reason':'Unreviewed link','citations':[self.ref]})
        accepted=self.lib.relate({'from':self.a['id'],'to':self.b['id'],'reason':'Reviewed link','citations':[self.ref],'origin_run':'external-exploration-history'})
        self.lib.review_relation(accepted['id'],'accept','Explicitly reviewed')
        exposure=KnowledgeExposure(self.store)
        exposure.configure({'version':1,'enabled':True,'subject_ids':[self.a['id'],self.b['id']],'run_ids':[]})
        result=exposure.read()
        relations=[r['body'] for r in result['records'] if r['kind']=='relation']
        self.assertEqual([r['id'] for r in relations],[accepted['id']])
        self.assertEqual(relations[0]['state'],'accepted')
        withheld={r['id']:r['reason'] for r in result['coverage']['withheld']}
        self.assertEqual(withheld[proposed['id']],'relation_not_accepted')
        self.assertEqual(withheld[self.relation['id']],'relation_not_accepted')
        unresolved=result['coverage']['unresolved_historical_references']
        self.assertEqual(unresolved[0]['reference'],'external-exploration-history')
        self.assertTrue(unresolved[0]['historical_only'])
        bundle=self.exported(True)
        self.assertEqual({r['body']['state'] for r in bundle['records'] if r['kind']=='relation'},{'accepted','proposed','dismissed'})

    def test_relation_provenance_roundtrip_unresolved_origin_is_not_dropped_or_fetched(self):
        relation=self.lib.relate({'from':self.a['id'],'to':self.b['id'],'reason':'Anchored history','citations':[self.ref],'origin_run':'external-exploration-42'})
        exported=self.portable.export({'include_captured_excerpts':True,'snapshot_source_ids':[self.source['id']]})
        report=exported['unresolved_historical_references']
        self.assertEqual(report,[{'kind':'relation','id':relation['id'],'field':'provenance.origin_run','reference':'external-exploration-42','availability':'not_in_bundle','historical_only':True}])
        preview=self.destination.preview({'bundle':exported['bundle']})
        self.assertEqual(preview['unresolved_historical_references'],report)
        with patch('subprocess.run',side_effect=AssertionError('No external origin fetch')):
            result=self.apply(exported['bundle'])
        self.assertEqual(result['unresolved_historical_references'],report)
        with self.target.db() as db:
            self.assertEqual(self.target._get(db,'relation',relation['id'])['provenance'],relation['provenance'])
        self.assertEqual(self.destination.export({'include_captured_excerpts':True,'snapshot_source_ids':[self.source['id']]})['unresolved_historical_references'],report)

    def test_model_assurance_summary_preserved_but_turn_payload_and_unknown_provenance_refused(self):
        summary={'observed_model':'test-observed','identity_label':'observed_host_telemetry','answer_timestamp':'2026-10-29T09:00:00+00:00','assurance':'Historical telemetry, not attestation'}
        with self.store.db() as db:
            run=self.store._get(db,'run',self.run['id'])
            run['outputs'][0]['model_provenance']={**summary,'usage_rows':[{'private':'TURN PAYLOAD EXCLUDED'}],'source':'/api/usage/turns?slot=private-slot'}
            self.store._put(db,'run',run)
        bundle=self.exported(True)
        output=next(r['body']['outputs'][0] for r in bundle['records'] if r['kind']=='run')
        self.assertEqual(output['model_provenance'],summary)
        self.assertNotIn('TURN PAYLOAD EXCLUDED',json.dumps(bundle))
        self.apply(bundle)
        with self.target.db() as db:self.assertEqual(self.target._get(db,'run',self.run['id'])['outputs'][0]['model_provenance'],summary)
        for mutate in ('opaque','bad_anchor'):
            forged=copy.deepcopy(bundle)
            relation=next(r['body'] for r in forged['records'] if r['kind']=='relation')
            if mutate=='opaque':relation['provenance']['runtime']={'prompt':'not allowed'}
            else:relation['provenance']['source_anchors']=[{'id':self.source['id'],'version':999}]
            with self.subTest(mutate=mutate),self.assertRaises(ValueError):self.destination.preview({'bundle':self.resign(forged)})
