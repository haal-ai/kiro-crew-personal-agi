import tempfile
import unittest
from backend.brain import Brain
from backend.source_focus import exclusion_reason,internal_processing
from backend.store import Store


class SourceFocusTests(unittest.TestCase):
    def test_only_metadata_identity_controls_internal_exclusion(self):
        cfg={'focus_supporting':True,'excluded_artifacts':['preview']}
        self.assertTrue(internal_processing('session:dashboard:personal-hub-brain-abcd'))
        self.assertTrue(internal_processing('dashboard_personal-hub-question-connect-123'))
        self.assertTrue(internal_processing('personal-hub-1d6317ee339b4ec2-0'))
        self.assertTrue(internal_processing('consolidation:dashboard:personal-hub-brain-abcd'))
        self.assertTrue(internal_processing('{"source_ref":"consolidation:dashboard:personal-hub-brain-abcd"}'))
        self.assertFalse(internal_processing('Native task personal-hub-ask-123 and another document.'))
        self.assertFalse(internal_processing('chat-123'))
        self.assertFalse(internal_processing('We discussed personal-hub-brain-abcd today.'))
        self.assertFalse(internal_processing('https://example.com/personal-hub-brain-abcd'))
        self.assertIsNone(exclusion_reason({'kind':'session','key':'session:chat-123','text':'personal-hub-brain-abcd'},cfg))
        self.assertTrue(exclusion_reason({'kind':'artifact','key':'artifact:preview'},cfg))
        self.assertIsNone(exclusion_reason({'kind':'artifact','key':'artifact:technical-diagram'},cfg))

    def test_memory_with_exact_internal_lineage_is_excluded_without_touching_original_memory(self):
        cfg={'focus_supporting':True}
        item={'kind':'memory','origin':{'derived_from':[{'source_session':'dashboard:personal-hub-maint-test'}]}}
        self.assertTrue(exclusion_reason(item,cfg))
        self.assertIsNone(exclusion_reason({'kind':'memory','origin':{'source_session':'chat-user'}},cfg))
        self.assertIsNone(exclusion_reason(item,{'focus_supporting':False}))

    def test_temporary_artifact_metadata_survives_capture_and_later_focus(self):
        with tempfile.TemporaryDirectory() as root:
            store=Store(root);brain=Brain(store);brain.configure({})
            brain.capture({'items':[{'key':'artifact:new-board','kind':'artifact','text':'Pending work',
                                    'origin':{'supporting_material':'ephemeral-task-board'}}]})
            brain.configure({'focus_supporting':True});result=brain.capture({'items':[]})
            self.assertEqual(result['counts']['archived'],1)
            self.assertEqual(brain.state()['items'][0]['status'],'archived')

    def test_focus_archives_snapshots_retains_versions_and_can_be_reincluded(self):
        with tempfile.TemporaryDirectory() as root:
            store=Store(root);brain=Brain(store);brain.configure({})
            sources=[{'key':'artifact:preview','kind':'artifact','title':'Preview','text':'A temporary status snapshot'},
                     {'key':'artifact:technical','kind':'artifact','title':'Technical paper','text':'Useful engineering evidence'},
                     {'key':'memory:generated','kind':'memory','title':'Worker assertion','text':'A summary of processing work',
                      'origin':{'source_type':'native_memory','source_session':'personal-hub-question-123'}}]
            brain.capture({'items':sources});before={i['key']:i for i in brain.state()['items']}
            original_versions={r['id']:r['versions'] for r in self.records(store,'brain-item')}
            brain.configure({'focus_supporting':True,'excluded_artifacts':['preview']})
            changed=brain.capture({'items':[]});self.assertEqual(changed['counts']['archived'],2)
            state={i['key']:i for i in brain.state()['items']}
            self.assertEqual(state['artifact:preview']['status'],'archived')
            self.assertEqual(state['artifact:technical']['status'],'active')
            self.assertEqual(state['memory:generated']['status'],'archived')
            for row in self.records(store,'brain-item'):
                self.assertEqual(row['versions'][:len(original_versions[row['id']])],original_versions[row['id']])
            repeated=brain.capture({'items':sources});self.assertEqual(repeated['ignored'],2)
            brain.configure({'focus_supporting':False});brain.capture({'items':sources})
            self.assertTrue(all(i['status']!='archived' and not i.get('excluded_from_analysis') for i in brain.state()['items']))

    def test_exclusion_withdraws_cluster_membership_and_invalidates_cited_links(self):
        with tempfile.TemporaryDirectory() as root:
            store=Store(root);brain=Brain(store);brain.configure({})
            brain.capture({'items':[{'key':'artifact:preview','kind':'artifact','text':'Preview'}, {'key':'note:technical','text':'Technical source'}]})
            items=brain.state()['items'];a=next(i for i in items if i['key']=='artifact:preview');b=next(i for i in items if i['key']=='note:technical')
            brain.apply_analysis({'clusters':[{'key':'preview','title':'Preview','summary':'A screenshot','item_ids':[a['id']]},{'key':'technical','title':'Technical','summary':'Engineering','item_ids':[b['id']]}],
               'links':[{'from_key':'preview','to_key':'technical','type':'related','score':.8,'reason':'Recorded link','evidence_ids':[a['id']]}],
               'summary':'Linked evidence','gaps':[]},items)
            brain.configure({'focus_supporting':True,'excluded_artifacts':['preview']});brain.capture({'items':[]})
            state=brain.state();self.assertTrue(all(a['id'] not in c['item_ids'] for c in state['clusters']))
            self.assertEqual(state['links'][0]['status'],'needs_refresh')

    @staticmethod
    def records(store,kind):
        with store.read() as db:return store._list(db,kind)
