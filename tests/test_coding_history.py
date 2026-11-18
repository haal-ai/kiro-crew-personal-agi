import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from backend.brain import Brain
from backend.coding_history import CodingHistory, conversation
from backend.store import Store
from backend.lifecycle_evidence import freeze


class CodingHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.store = Store(self.home / 'private')
        self.reader = CodingHistory(self.store, home=self.home)
        self.root = self.home / '.codex/sessions/2026/11/17'
        self.root.mkdir(parents=True)
        self.file = self.root / 'rollout-test.jsonl'
        self.file.write_text('\n'.join(json.dumps(record) for record in [
            {'type': 'session_meta', 'timestamp': '2026-11-17T10:00:00Z', 'payload': {'id': 'one'}},
            {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
             'content': [{'type': 'input_text', 'text': 'Why does Personal AGI need history?'}]}},
            {'type': 'response_item', 'payload': {'type': 'reasoning', 'summary': 'SECRET REASONING'}},
            {'type': 'response_item', 'payload': {'type': 'function_call_output', 'output': 'SECRET TOOL OUTPUT'}},
            {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'phase': 'final_answer',
             'content': [{'type': 'output_text', 'text': 'Personal AGI keeps stated decisions and cites their sources.'}]}}
        ]))
        self.query = {'action': 'search', 'providers': ['codex'], 'query': 'Personal AGI'}

    def test_search_is_read_only_and_omits_tool_output_and_reasoning(self):
        result = self.reader.action(self.query)
        self.assertEqual(len(result['items']), 1)
        self.assertNotIn('SECRET', result['items'][0]['text'])
        self.assertEqual(Brain(self.store).state()['items'], [])

    def test_capture_requires_the_reviewed_revision_and_preserves_provenance(self):
        item = self.reader.action(self.query)['items'][0]
        captured = self.reader.action({**self.query, 'action': 'capture',
                                      'selected': [{k: item[k] for k in ('id', 'revision')}]})
        saved = Brain(self.store).state()['items']
        self.assertEqual(captured['evidence_ids'], [saved[0]['id']])
        self.assertEqual(saved[0]['origin']['source_session'], 'codex:one')
        self.assertEqual(saved[0]['origin']['source_timestamp'], '2026-11-17T10:00:00Z')

    def test_stale_or_foreign_selection_captures_nothing(self):
        item = self.reader.action(self.query)['items'][0]
        self.file.write_text(self.file.read_text().replace('need history', 'need cited history'))
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.reader.action({**self.query, 'action': 'capture',
                                'selected': [{k: item[k] for k in ('id', 'revision')}]})
        self.assertEqual(Brain(self.store).state()['items'], [])

    def test_devin_exports_do_not_import_system_or_tool_sections(self):
        text = ('=== MESSAGE 0 - System ===\nDo not import this SECRET.\n'
                '=== MESSAGE 1 - User ===\nWhy keep the decision?\n'
                '=== MESSAGE 2 - Tool ===\nSECRET TOOL RESULT\n'
                '=== MESSAGE 3 - Assistant ===\nKeep the stated reason with its evidence.\n')
        body, session, date = conversation(text, 'devin', '.md')
        self.assertIn('stated reason', body)
        self.assertNotIn('SECRET', body)
        self.assertEqual((session, date), ('', None))

    def test_symlinks_and_other_home_files_are_not_history_sources(self):
        (self.home / 'private-log.jsonl').write_text(self.file.read_text())
        self.file.unlink()
        self.file.symlink_to(self.home / 'private-log.jsonl')
        self.assertEqual(self.reader.action(self.query)['items'], [])

    def test_unknown_paths_and_unselected_provider_cannot_expand_scope(self):
        for change in ({'path': str(self.home)}, {'providers': []}, {'offset': -1}):
            with self.assertRaises(ValueError):
                self.reader.action({**self.query, **change})

    def test_saved_coding_excerpt_is_searchable_beyond_the_old_four_thousand_character_prefix(self):
        saved=Brain(self.store).capture({'items':[{'key':'coding:codex:long','kind':'coding_session',
            'title':'An earlier coding discussion','text':'x'*5000+'\nPersonal AGI needs cited decisions.',
            'origin':{'source_type':'client_work_history','source_app':'codex'}}]})
        with self.store.read() as db:
            packet,_=freeze(self.store,db,{'type':'application','id':'Personal AGI','title':'Personal AGI'},[])
        self.assertEqual({item['item_id'] for item in packet['items']},{saved['items'][0]['id']})

    def test_a_full_codex_catalogue_cannot_hide_devin_or_recent_dates(self):
        for day in ('01', '02', '03'):
            folder=self.home/'.codex/sessions/2027/01'/day
            folder.mkdir(parents=True)
            (folder/'rollout-test.jsonl').write_text(self.file.read_text())
        devin=self.home/'.local/share/devin/cli/summaries'
        devin.mkdir(parents=True)
        (devin/'history_one.md').write_text('=== MESSAGE 1 - User ===\nPersonal AGI needs decisions.\n')
        with patch('backend.coding_history.CATALOG_LIMIT',4):
            result=self.reader.action({**self.query,'providers':['codex','devin']})
        self.assertEqual({item['provider'] for item in result['items']},{'codex','devin'})
        self.assertTrue(any('2027/01/03' in item['path'] for item in result['items']))
        self.assertTrue(result['coverage']['catalog_capped'])

    def test_redaction_covers_preview_titles_and_changed_source_dates_require_review(self):
        self.file.write_text(self.file.read_text().replace('need history?', 'need history? secret-token'))
        self.reader.scrub=SimpleNamespace(outbound=lambda text:SimpleNamespace(text=text.replace('secret-token','[redacted]')))
        row=self.reader.action(self.query)['items'][0]
        self.assertNotIn('secret-token',row['title']+row['text'])
        self.file.write_text(self.file.read_text().replace('10:00:00Z','11:00:00Z'))
        with self.assertRaisesRegex(ValueError,'changed'):
            self.reader.action({**self.query,'action':'capture','selected':[{k:row[k] for k in ('id','revision')}]})
