import json
import tempfile
import unittest
from pathlib import Path
from backend.library import Library, LIBRARY_SECTIONS
from backend.store import Store


class LibraryNavigationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store=Store(self.tmp.name); self.library=Library(self.store)
        self.subject=self.library.save({'title':'Navigation subject','sources':[]})
        self.navigation={'version':1,'section':'Connect','subject_id':self.subject['id'],'repository_query':'Agent Commander'}

    def test_echo_reopen_and_omission_preserve_inputs_and_scope(self):
        scope={'version':1,'selected_ids':['repo-one'],'excluded_ids':['repo-two']}
        self.library.input({'query':'Question','job':'Brief','note':'Notes','repository_scope':scope})
        saved=self.library.input({'ui_navigation':self.navigation})
        self.assertEqual(saved,{'query':'Question','job':'Brief','note':'Notes','repository_scope':scope,'ui_navigation':self.navigation})
        self.assertEqual(Library(Store(self.tmp.name)).input(),saved)
        updated=self.library.input({'note':'Updated'})
        self.assertEqual(updated['ui_navigation'],self.navigation)
        self.assertEqual(updated['repository_scope'],scope)

    def test_explicit_empty_selection_and_query_clear_only_navigation(self):
        self.library.input({'ui_navigation':self.navigation,'query':'Keep'})
        empty={'version':1,'section':'Explore','subject_id':'','repository_query':''}
        self.assertEqual(self.library.input({'ui_navigation':empty})['ui_navigation'],empty)
        self.assertEqual(self.library.input()['query'],'Keep')

    def test_invalid_navigation_is_atomic_including_scope_and_input_updates(self):
        prior=self.library.input({'query':'Keep','ui_navigation':self.navigation})
        bad=[None,{}, {**self.navigation,'version':True},{**self.navigation,'version':2},
             {**self.navigation,'section':'Run action'},{**self.navigation,'section':[]},
             {**self.navigation,'subject_id':'missing'},{**self.navigation,'subject_id':'../outside'},
             {**self.navigation,'subject_id':'a'*201},{**self.navigation,'subject_id':None},
             {**self.navigation,'repository_query':123},{**self.navigation,'repository_query':'x'*301},
             {**self.navigation,'repository_query':'line\nbreak'},{**self.navigation,'repository_query':'line\rbreak'},
             {**self.navigation,'repository_query':'line\u2028break'},
             {**self.navigation,'operation':'start'}]
        for value in bad:
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.library.input({'query':'Overwrite','repository_scope':{'version':1,'selected_ids':[],'excluded_ids':[]},'ui_navigation':value})
            self.assertEqual(self.library.input(),prior)

    def test_preferences_are_per_store_and_subject_must_belong_to_store(self):
        other=Library(Store(Path(self.tmp.name)/'other-user'))
        self.library.input({'ui_navigation':self.navigation})
        self.assertNotIn('ui_navigation',other.input())
        with self.assertRaises(ValueError):other.input({'ui_navigation':self.navigation})
        self.assertNotIn('ui_navigation',other.input())

    def test_all_sections_roundtrip_without_action_or_history_mutations(self):
        before=self.store.state()
        for section in LIBRARY_SECTIONS:
            navigation={**self.navigation,'section':section}
            self.assertEqual(self.library.input({'ui_navigation':navigation})['ui_navigation'],navigation)
        self.assertEqual(self.store.state(),before)

    def test_section_allowlist_matches_current_frontend(self):
        frontend=(Path(__file__).resolve().parents[1]/'ui/library_navigation.mjs').read_text()
        declaration=frontend.split('LIBRARY_SECTIONS=',1)[1].split(';',1)[0]
        self.assertEqual(list(LIBRARY_SECTIONS),json.loads(declaration.replace("'",'"')))

    def test_unset_and_bounded_literal_query_roundtrip(self):
        self.assertNotIn('ui_navigation',self.library.input())
        navigation={**self.navigation,'repository_query':'$() .* -e '+('x'*290)}
        self.assertEqual(len(navigation['repository_query']),300)
        self.assertEqual(self.library.input({'ui_navigation':navigation})['ui_navigation'],navigation)
