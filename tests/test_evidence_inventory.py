import os
import unittest
from unittest.mock import patch

from backend.evidence_inventory import metadata_memory, topic_role


class MetadataLabelsTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, {'KIRO_CREW_PRIVATE_CONFIG': str(Path(tmp.name) / 'not-configured.json'),
                                      'PERSONAL_AGI_META_LABELS': ''})
        env.start()
        self.addCleanup(env.stop)

    def memory(self, text):
        return {'kind': 'memory', 'origin': {'memory_kind': 'fact'}, 'versions': [{'text': text}]}

    def test_generic_owner_progress_is_metadata_without_private_configuration(self):
        with patch.dict(os.environ, {'PERSONAL_AGI_META_LABELS': ''}):
            self.assertTrue(metadata_memory('Owner requested the next update.'))
            self.assertTrue(metadata_memory('USER asked for a status check.'))
            self.assertIsNone(topic_role(self.memory('Requester supplied the maintenance note.')))
            self.assertEqual(topic_role(self.memory('A useful lesson about cache capacity.')), 'lesson')

    def test_legacy_labels_are_runtime_values_and_literal_not_patterns(self):
        with patch.dict(os.environ, {'PERSONAL_AGI_META_LABELS': 'Casey,Team (Ops)'}):
            self.assertIsNone(topic_role(self.memory('Casey requested a progress check.')))
            self.assertIsNone(topic_role(self.memory('Team (Ops) supplied the update.')))
            self.assertEqual(topic_role(self.memory('Team Ops supplied an architecture lesson.')), 'lesson')
        with patch.dict(os.environ, {'PERSONAL_AGI_META_LABELS': ''}):
            self.assertEqual(topic_role(self.memory('Casey requested a progress check.')), 'lesson')

    def test_private_label_matching_has_the_same_bounded_excerpt(self):
        with patch.dict(os.environ, {'PERSONAL_AGI_META_LABELS': 'Casey'}):
            self.assertFalse(metadata_memory('x' * 401 + ' Casey requested an update.'))
            self.assertFalse(metadata_memory('NotCasey requested an update.'))
            self.assertFalse(metadata_memory('Casey requestedness is not an action.'))

    def test_private_file_changes_are_reloaded_without_mutating_the_file(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'private.json'
            original = json.dumps({'personal_agi': {'legacy_metadata_labels': ['Casey']}})
            path.write_text(original)
            with patch.dict(os.environ, {'KIRO_CREW_PRIVATE_CONFIG': str(path), 'PERSONAL_AGI_META_LABELS': ''}):
                self.assertIsNone(topic_role(self.memory('Casey asked for a progress check.')))
                self.assertEqual(path.read_text(), original)
                path.write_text(json.dumps({'personal_agi': {'legacy_metadata_labels': ['Example Owner']}}))
                self.assertEqual(topic_role(self.memory('Casey asked for a progress check.')), 'lesson')
                self.assertIsNone(topic_role(self.memory('Example Owner asked for a progress check.')))
                path.write_text('{invalid')
                with self.assertRaisesRegex(ValueError, 'Private metadata settings'):
                    topic_role(self.memory('A useful substantive lesson.'))
