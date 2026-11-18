import tempfile
import unittest
from backend.store import Store
from backend.library import Library

class LibraryTests(unittest.TestCase):
    def test_repository_scope_unset_empty_and_omission_survive_reopen(self):
        self.assertNotIn('repository_scope',self.lib.input())
        first=self.lib.input({'query':'Keep query','job':'Brief','note':'Private note',
                              'repository_scope':{'version':1,'selected_ids':['repo-a'],'excluded_ids':['repo-b']}})
        self.assertEqual(Library(Store(self.temp.name)).input(),first)
        omitted=self.lib.input({'job':'Updated brief'})
        self.assertEqual(omitted['repository_scope'],first['repository_scope'])
        self.assertEqual(omitted['query'],'Keep query')
        empty={'version':1,'selected_ids':[],'excluded_ids':[]}
        self.assertEqual(self.lib.input({'repository_scope':empty})['repository_scope'],empty)
        self.assertEqual(Library(Store(self.temp.name)).input()['repository_scope'],empty)

    def test_repository_scope_invalid_write_is_atomic(self):
        before=self.lib.input({'query':'Do not lose this'})
        bad=[None,{}, {'version':True,'selected_ids':[],'excluded_ids':[]},
             {'version':1,'selected_ids':['a']*6,'excluded_ids':[]},
             {'version':1,'selected_ids':[],'excluded_ids':['a']*201},
             {'version':1,'selected_ids':['https://invalid'],'excluded_ids':[]},
             {'version':1,'selected_ids':[{'id':'nested'}],'excluded_ids':[]},
             {'version':1,'selected_ids':['a'*201],'excluded_ids':[]},
             {'version':1,'selected_ids':['a'],'excluded_ids':['a']}]
        for scope in bad:
            with self.subTest(scope=scope),self.assertRaises(ValueError):self.lib.input({'query':'Invalid update','repository_scope':scope})
            self.assertEqual(self.lib.input(),before)

    def test_daily_question_metadata_reopens_and_marks_changed_evidence(self):
        ref={'id':self.a['id'],'version':1}
        self.lib.question({'slot':'personal-hub-question-123','subject_id':self.subject['id'],'subject':'Agent surfaces','question':'What do I know?','template':'understanding','sources':[ref],'coverage':{'knowledge':'ready','feedReferences':[{'nativeId':'segment1','url':'/native/source','content':'must not duplicate transcript'}]}})
        q=Library(Store(self.temp.name)).view()['daily_questions'][0]
        self.assertFalse(q['needs_refresh']);self.assertEqual(q['answer_location'],'native_conversation_only')
        self.assertNotIn('text',q)
        self.assertNotIn('content',q['coverage']['feedReferences'][0])
        self.s.withdraw(self.a['id'])
        self.assertTrue(self.lib.view()['daily_questions'][0]['needs_refresh'])
        with self.assertRaises(ValueError):self.lib.question({'slot':'personal-hub-question-124','sources':[ref]})

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.s=Store(self.temp.name);self.lib=Library(self.s)
        self.a=self.s.capture({'key':'a','text':'ACP separates clients and harnesses','title':'Study','kind':'artifact','slug':'study','artifact_version':1})
        self.b=self.s.capture({'key':'b','text':'A dated source says one backend only','title':'Earlier Knowledge','kind':'knowledge_excerpt','native_id':'native-k'})
        self.subject=self.lib.save({'title':'Agent surfaces','sources':[self.a['id'],self.b['id']]})

    def finish(self,workflow='consolidate'):
        r=self.s.start({'workflow':workflow,'subject_id':self.subject['id'],'sources':self.subject['sources']})
        while r['status']=='running':
            ref={'id':self.a['id'],'version':1}
            r=self.s.complete_stage(r['id'],{'index':len(r['outputs']),'result':{'text':'Conclusion [S:'+self.a['id']+'@1]','citations':[ref],'proposals':[{'text':'Version conflict remains open','category':'conflict','citations':[ref]}]}})
        return r

    def test_two_real_selected_inputs_and_adoption_survive_reopen(self):
        r=self.finish();self.assertIsNone(self.lib.view()['subjects'][0]['understanding'])
        self.s.decision(r['id'],'approved','Reviewed cited synthesis')
        reopened=Library(Store(self.temp.name)).view()['subjects'][0]
        self.assertEqual(reopened['understanding']['id'],r['id'])
        self.assertTrue(reopened['revisit'])
        self.assertEqual(reopened['evidence_levels']['analysed'],2)

    def test_correction_withdrawal_and_scope_removal_invalidate_conclusions(self):
        r=self.finish();self.s.decision(r['id'],'approved','Reviewed')
        self.s.capture({'key':'a','text':'Corrected study','title':'Study'})
        v=self.lib.view()['subjects'][0];self.assertIsNone(v['understanding']);self.assertTrue(any(c['kind']=='source_changed' for c in v['revisit']))
        self.assertEqual(len(next(s for s in self.s.state()['sources'] if s['id']==self.a['id'])['versions']),2)
        self.s.withdraw(self.a['id']);self.assertFalse(self.s.search('ACP'))
        with self.assertRaises(ValueError):self.lib.export({'id':self.subject['id'],'runs':[r['id']]})

    def test_relationship_has_evidence_and_explanation_and_changes_require_refresh(self):
        other=self.lib.save({'title':'ACP','sources':[self.a['id']]})
        self.lib.relate({'from':self.subject['id'],'to':other['id'],'reason':'ACP separates the surface from the harness','citations':[{'id':self.a['id'],'version':1}]})
        self.assertTrue(self.lib.view('separates')['subjects'])
        self.s.withdraw(self.a['id'])
        self.assertEqual(self.lib.view()['subjects'][0]['relations'][0]['state'],'needs_refresh')

    def test_private_memory_outputs_cannot_be_exposed(self):
        m=self.s.capture({'key':'m','title':'Recall','kind':'memory_excerpt','text':'Authorized bounded recall'})
        self.subject=self.lib.save({**self.subject,'sources':[m['id']]})
        r=self.s.start({'workflow':'briefing','subject_id':self.subject['id'],'sources':[m['id']]})
        ref={'id':m['id'],'version':1}
        r=self.s.complete_stage(r['id'],{'index':0,'result':{'text':f"Recall [S:{m['id']}@1]",'citations':[ref]}})
        with self.assertRaises(ValueError):self.lib.export({'id':self.subject['id'],'runs':[r['id']]})

    def test_unlinking_material_invalidates_run_and_requested_review_is_not_age_score(self):
        r=self.finish();self.lib.save({**self.subject,'sources':[self.b['id']],'review_date':'2026-01-01'})
        self.assertTrue(self.s.run(r['id'])['stale'])
        self.assertTrue(any(c['kind']=='requested_review' for c in self.lib.view()['subjects'][0]['revisit']))

    def test_existing_withdrawn_history_can_be_retained_during_edits_and_active_linking(self):
        run=self.finish();self.s.decision(run['id'],'approved','Prior reviewed history')
        self.s.withdraw(self.a['id'])
        original=self.s.state()['sources']
        retained=self.lib.save({**self.subject,'purpose':'Updated purpose','review_date':'2026-12-01'})
        self.assertIn(self.a['id'],retained['sources'])
        active=self.s.capture({'key':'new-active','title':'New active evidence','text':'Additional evidence'})
        linked=self.lib.save({**retained,'sources':retained['sources']+[active['id']]})
        self.assertEqual(linked['sources'],retained['sources']+[active['id']])
        reopened=Library(Store(self.temp.name)).view()['subjects'][0]
        withdrawn=next(s for s in reopened['materials'] if s['id']==self.a['id'])
        self.assertTrue(withdrawn['withdrawn'])
        self.assertEqual(withdrawn,next(s for s in original if s['id']==self.a['id']))
        self.assertTrue(self.s.run(run['id'])['stale'])
        self.assertEqual(self.s.run(run['id'])['outputs'],run['outputs'])
        self.assertFalse(any(hit['id']==self.a['id'] for hit in self.s.search('')))
        with self.assertRaises(ValueError):
            self.s.start({'workflow':'consolidate','subject_id':linked['id'],'sources':[self.a['id']]})

    def test_withdrawn_evidence_cannot_be_newly_linked_or_relinked_after_removal(self):
        self.s.withdraw(self.a['id'])
        with self.assertRaises(ValueError):
            self.lib.save({'title':'New topic','sources':[self.a['id']]})
        other=self.lib.save({'title':'Other topic','sources':[self.b['id']]})
        with self.assertRaises(ValueError):
            self.lib.save({**other,'sources':[self.b['id'],self.a['id']]})
        removed=self.lib.save({**self.subject,'sources':[self.b['id']]})
        with self.assertRaises(ValueError):
            self.lib.save({**removed,'sources':[self.b['id'],self.a['id']]})
        with self.assertRaises(ValueError):
            self.lib.save({**removed,'sources':[self.b['id'],'foreign-source-id']})
        self.assertTrue(next(s for s in self.s.state()['sources'] if s['id']==self.a['id'])['withdrawn'])

    def test_method_templates_and_scoped_export(self):
        for method in ('briefing','compare','presentation'):
            r=self.finish(method)
            page=self.lib.export({'id':self.subject['id'],'runs':[r['id']]})
            self.assertFalse(page['published']);self.assertIn('[S:',page['content'])
        self.lib.input({'query':'ACP','job':'Manager briefing'})
        self.assertEqual(Library(Store(self.temp.name)).input()['job'],'Manager briefing')
