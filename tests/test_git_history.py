import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.brain import Brain
from backend.git_history import find_repositories, history_items, read_log, CHUNK
from backend.lifecycle_history import LifecycleHistory
from backend.store import Store


def git(repo, *args, date=None):
    env = {**os.environ, 'GIT_AUTHOR_NAME': 'T', 'GIT_AUTHOR_EMAIL': 't@example.com',
           'GIT_COMMITTER_NAME': 'T', 'GIT_COMMITTER_EMAIL': 't@example.com'}
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, env=env)


class GitHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / 'crew'
        app = self.home / 'apps' / 'sample-hub'; app.mkdir(parents=True)
        (app / 'app.json').write_text(json.dumps({'name': 'sample-hub', 'displayName': 'Sample AGI'}))
        self.repo = self.home / 'app-sources' / 'org.apps-sample-agi@next'; self.repo.mkdir(parents=True)
        git(self.repo, 'init', '-q')
        for n in range(CHUNK + 3):
            git(self.repo, 'commit', '-q', '--allow-empty', '-m', f'Change {n}', date=f'2026-01-{1 + n % 28:02d}T10:00:00')

    def test_display_name_finds_the_source_checkout_and_chunks_oldest_first(self):
        with mock.patch('pathlib.Path.home', return_value=Path(self.tmp.name) / 'nohome'):
            display, found = find_repositories(self.home, 'Sample AGI')
        self.assertEqual(display, 'Sample AGI'); self.assertEqual(found, [self.repo])
        items = history_items('Sample AGI', display, self.repo, read_log(self.repo))
        self.assertEqual(len(items), 2)
        self.assertTrue(items[0]['text'].splitlines()[1].endswith('Change 0'))
        self.assertEqual(items[0]['key'], 'git:org.apps-sample-agi:0000')
        self.assertEqual(items[0]['origin']['app'], 'Sample AGI')

    def test_application_history_cites_the_commit_log(self):
        store = Store(Path(self.tmp.name) / 'account')
        Brain(store).configure({})
        with mock.patch.dict(os.environ, {'KIROCREW_HOME': str(self.home)}), \
                mock.patch('pathlib.Path.home', return_value=Path(self.tmp.name) / 'nohome'):
            plan = LifecycleHistory(store).prepare({'target_type': 'application', 'target_id': 'Sample AGI'})
        kinds = [i['kind'] for i in plan['packet']['items']]
        self.assertEqual(kinds.count('repository_history'), 2)
        self.assertTrue(all(not i['truncated'] for i in plan['packet']['items']))

    def test_unknown_application_adds_no_history(self):
        display, found = find_repositories(self.home, 'Nothing here')
        self.assertEqual(found, [])


if __name__ == '__main__':
    unittest.main()
