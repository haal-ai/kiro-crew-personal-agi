import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.brain_legacy import configured_sources, existing_snapshots, refresh_repositories
from backend.library import Library
from backend.store import Store


class BrainLegacyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name)

    def record(self, record_kind, **value):
        with self.store.db() as db:
            self.store._put(db, record_kind, value)
        return value

    def repository(self, id, **values):
        return self.record('repository-collection', id=id, repository_root='/chosen/' + id,
                           docroots=values.pop('docroots', ['docs']), name=id, **values)

    def feed(self, id, folder, **values):
        return self.record('daily_question', id=id, coverage={'feed': 'folder', 'folder': folder,
                           'sourceId': 'native-folder-' + id, **values})

    def test_confirmed_feeds_only_and_repository_scope_does_not_broaden(self):
        self.repository('selected')
        self.repository('excluded')
        self.repository('hidden', hidden=True)
        Library(self.store).input({'repository_scope': {'version': 1, 'selected_ids': ['selected'], 'excluded_ids': ['excluded']}})
        self.feed('confirmed', '/chosen/personal-notes')
        self.feed('excluded-nested', '/chosen/excluded/docs/inside')
        self.feed('hidden-nested', '/chosen/hidden/docs/inside')
        self.feed('missing-confirmation', '/not-confirmed', sourceId=None)
        self.feed('preview', '/only-previewed', feed='preview')
        self.feed('traversal', '/chosen/../unselected')
        self.record('daily_question', id='hidden-feed', hidden=True, coverage={'feed': 'folder', 'folder': '/hidden', 'sourceId': 'native'})
        self.store.capture_draft({'folder': '/draft-is-not-a-selection', 'folders': ['/draft-list']})
        with patch('pathlib.Path.resolve', side_effect=AssertionError('No source filesystem reads')):
            config = configured_sources(self.store)
        self.assertEqual(config['folders'], ['/chosen/personal-notes'])
        repos = [row for row in config['registries'] if row['type'] == 'repository_collection']
        self.assertEqual([row['collection_id'] for row in repos], ['selected'])
        self.assertEqual(repos[0]['docroots'], ['/chosen/selected/docs'])
        self.assertEqual(repos[0]['scope'], 'selected_git_tracked_documentation_only')
        self.assertTrue(config['notes'])

    def test_empty_saved_repository_selection_remains_empty(self):
        self.repository('not-selected')
        Library(self.store).input({'repository_scope': {'version': 1, 'selected_ids': [], 'excluded_ids': []}})
        self.assertEqual(configured_sources(self.store)['registries'], [])
        source = self.store.capture({'key': 'repository:not-selected:docs/page.md', 'kind': 'repository_excerpt', 'text': 'Saved repository body'})
        self.assertEqual(existing_snapshots(self.store), [])
        self.assertEqual(len(self.store.state()['sources']), 1)
        self.assertFalse(self.store.state()['sources'][0]['withdrawn'])

    def test_latest_snapshot_retains_original_and_native_revision_anchors(self):
        self.store.capture({'key': 'artifact:study', 'kind': 'artifact', 'text': 'Earlier source', 'slug': 'study', 'artifact_version': 4})
        source = self.store.capture({'key': 'artifact:study', 'title': 'Study', 'kind': 'artifact',
                                    'text': 'New source body', 'url': '/artifacts/study', 'slug': 'study',
                                    'artifact_version': 7, 'native_id': 'native-study',
                                    'source_timestamp': '2026-11-01T12:00:00Z', 'origin_session': 'session-1'})
        before = self.store.state()
        item, = existing_snapshots(self.store)
        self.assertEqual(item['key'], source['key'])
        self.assertEqual(item['revision'], '2')
        self.assertEqual(item['text'], 'New source body')
        self.assertEqual(item['origin']['legacy_source_id'], source['id'])
        self.assertEqual(item['origin']['source_version'], 2)
        self.assertEqual(item['origin']['artifact_version'], 7)
        self.assertEqual(item['origin']['native_id'], 'native-study')
        self.assertEqual(item['origin']['slug'], 'study')
        self.assertEqual(item['origin']['source_timestamp'], '2026-11-01T12:00:00Z')
        self.assertEqual(item['origin']['source_hash'], hashlib.sha256(item['text'].encode()).hexdigest())
        self.assertEqual(existing_snapshots(Store(self.temp.name)), [item])
        self.assertEqual(self.store.state(), before)

    def test_hidden_withdrawn_archived_unavailable_and_corrupt_snapshots_are_omitted(self):
        good = self.store.capture({'key': 'good', 'text': 'Keep this source'})
        for key in ('hidden', 'withdrawn', 'archived', 'unavailable', 'corrupt', 'access-lost'):
            source = self.store.capture({'key': key, 'text': key + ' source'})
            if key == 'withdrawn':
                self.store.withdraw(source['id'])
            elif key == 'archived':
                self.record('maintenance-visibility', id='source:' + source['id'], archived=True)
            elif key == 'access-lost':
                self.record('exploration-run', id='observed-loss', created='2026-01-01', sources=[{'source_id': source['id'], 'status': 'inaccessible'}])
            else:
                if key == 'hidden':
                    source['hidden'] = True
                elif key == 'unavailable':
                    source['versions'][-1]['snapshot_available'] = False
                else:
                    source['versions'][-1]['text'] = 'Body changed without digest'
                self.record('source', **source)
        self.assertEqual([item['key'] for item in existing_snapshots(self.store)], [good['key']])

    def test_repository_snapshots_keep_exclusions_and_selected_provenance(self):
        self.repository('allow')
        self.repository('deny')
        self.repository('hidden', hidden=True)
        Library(self.store).input({'repository_scope': {'version': 1, 'selected_ids': ['allow'], 'excluded_ids': ['deny']}})
        for id in ('allow', 'deny', 'hidden', 'unknown'):
            self.store.capture({'key': 'repository:' + id + ':docs/page.md', 'kind': 'repository_excerpt', 'text': id + ' body',
                                'native_id': id + ':docs/page.md', 'native_source_uri': 'docs/page.md'})
        item, = existing_snapshots(self.store)
        self.assertEqual(item['key'], 'repository:allow:docs/page.md')
        self.assertEqual(item['origin']['collection_id'], 'allow')
        self.assertEqual(item['origin']['native_source_uri'], 'docs/page.md')

    def test_application_registry_lineage_is_retained_without_freeform_config(self):
        source = self.store.capture({'key': 'topic-read:example', 'title': 'Generated presentation', 'kind': 'application_excerpt',
                                    'text': 'Extracted slides', 'url': '/api/apps/presentation-forge/output/job-a/deck.html',
                                    'native_id': 'job-a:deck.html', 'native_source_uri': 'presentation-forge:job-a'})
        source['registry'] = {'app_id': 'presentation-forge', 'job_id': 'job-a', 'file': 'deck.html', 'secret': 'not copied', 'prompt': 'not copied'}
        self.record('source', **source)
        item, = existing_snapshots(self.store)
        self.assertEqual(item['origin']['source_app'], 'presentation-forge')
        self.assertEqual(item['origin']['registry'], {'app_id': 'presentation-forge', 'job_id': 'job-a', 'file': 'deck.html'})
        config = configured_sources(self.store)
        self.assertEqual(config['registries'][0]['app_id'], 'presentation-forge')
        self.assertNotIn('secret', json.dumps(config))
        self.assertNotIn('prompt', json.dumps(item))
        self.assertEqual(Store(self.temp.name).state()['sources'][0]['registry']['secret'], 'not copied')

    def test_unsupported_source_url_is_metadata_not_an_active_link(self):
        for number, url in enumerate(('file:///chosen/local.md', 'notes.md', 'javascript:alert(1)', 'https://user:secret@example.test/doc', 'http://[broken')):
            self.store.capture({'key': 'unsupported:' + str(number), 'text': 'Selected saved body', 'url': url})
        items = existing_snapshots(self.store)
        self.assertEqual(len(items), 5)
        self.assertTrue(all(item['url'] == '' for item in items))
        self.assertEqual({item['origin']['source_url'] for item in items if 'source_url' in item['origin']},
                         {'file:///chosen/local.md', 'notes.md'})
        self.assertEqual(items[0]['origin']['path'], '/chosen/local.md')
        self.assertNotIn('secret', json.dumps(items))

    def repository_files(self, id, count=3, **values):
        root = Path(self.temp.name) / id
        (root / 'docs').mkdir(parents=True)
        files = ['docs/page-' + str(index) + '.md' for index in range(count)]
        for path in files:
            (root / path).write_text('# ' + id + ' page\nSelected evidence: ' + path)
        (root / 'docs/untracked.md').write_text('Untracked document must stay unread')
        (root / 'docs/secret.md').write_text('Secret document must stay unread')
        self.record('repository-collection', id=id, repository_root=str(root), docroots=['docs'],
                    name=id, native_source_id='native-' + id, **values)
        return root, files

    def git_fixture(self, listed):
        listed = {str(Path(root).resolve()): paths for root, paths in listed.items()}
        def git(root, *args):
            if args == ('rev-parse', '--show-toplevel'):
                return str(root)
            if args == ('rev-parse', 'HEAD'):
                return 'a' * 40
            if args[:2] == ('ls-files', '-z'):
                return '\0'.join(listed.get(str(root), [])) + '\0'
            return ''
        return patch('backend.repository_sources.git', git)

    def test_repository_refresh_rotates_tracked_files_and_retains_exact_provenance(self):
        first, paths = self.repository_files('selected', 4)
        hidden, hidden_paths = self.repository_files('hidden', hidden=True)
        denied, denied_paths = self.repository_files('denied')
        Library(self.store).input({'repository_scope': {'version': 1, 'selected_ids': ['selected'], 'excluded_ids': ['denied']}})
        listing = {str(first): paths + ['docs/secret.md'], str(hidden): hidden_paths, str(denied): denied_paths}
        with self.git_fixture(listing):
            one = refresh_repositories(self.store, 2)
            two = refresh_repositories(Store(self.temp.name), 2)
            three = refresh_repositories(self.store, 2)
        self.assertEqual([item['key'] for item in one['items']], ['repository:selected:' + path for path in paths[:2]])
        self.assertEqual([item['key'] for item in two['items']], ['repository:selected:' + path for path in paths[2:]])
        self.assertEqual([item['key'] for item in three['items']], [item['key'] for item in one['items']])
        self.assertEqual(one['coverage'][-1]['eligible'], 4)
        self.assertEqual(one['coverage'][-1]['attempted'], 2)
        self.assertEqual(one['coverage'][-1]['status'], 'partial')
        item = one['items'][0]
        body = (first / paths[0]).read_text()
        self.assertEqual(item['revision'], hashlib.sha256(body.encode()).hexdigest())
        self.assertEqual(item['origin']['source_hash'], item['revision'])
        self.assertEqual(item['origin']['excerpt_hash'], hashlib.sha256(item['text'].encode()).hexdigest())
        self.assertEqual(item['origin']['git_revision'], 'a' * 40)
        self.assertEqual(item['origin']['native_id'], 'selected:' + paths[0])
        self.assertEqual(item['origin']['collection_id'], 'selected')
        self.assertFalse(item['origin']['truncated'])
        self.assertTrue(all('untracked' not in str(value) and 'secret.md' not in str(value) for value in one['items'] + two['items']))

    def test_repository_refresh_revision_changes_and_deselection_archives_only_derived_capture(self):
        from backend.brain import Brain
        root, paths = self.repository_files('selected', 1)
        with self.git_fixture({str(root): paths}):
            first = refresh_repositories(self.store, 1)
            Brain(self.store).capture(first)
            (root / paths[0]).write_text('# Updated original\nNew evidence')
            second = refresh_repositories(self.store, 1)
            Brain(self.store).capture(second)
        self.assertEqual(first['items'][0]['key'], second['items'][0]['key'])
        self.assertNotEqual(first['items'][0]['revision'], second['items'][0]['revision'])
        Library(self.store).input({'repository_scope': {'version': 1, 'selected_ids': [], 'excluded_ids': ['selected']}})
        with patch('backend.repository_sources.RepositorySources._eligible', side_effect=AssertionError('Excluded repository must not be listed')):
            excluded = refresh_repositories(self.store, 1)
        self.assertEqual(len(excluded['items']), 1)
        self.assertEqual(excluded['items'][0]['status'], 'archived')
        self.assertEqual(excluded['items'][0]['text'], '')
        Brain(self.store).capture(excluded)
        self.assertEqual(Brain(self.store).state()['items'][0]['status'], 'archived')
        self.assertEqual((root / paths[0]).read_text(), '# Updated original\nNew evidence')

    def test_repository_refresh_failure_and_limit_are_explicit(self):
        self.repository('missing')
        result = refresh_repositories(self.store, 1)
        self.assertEqual(result['items'], [])
        self.assertEqual(result['coverage'][0]['status'], 'unavailable')
        self.assertEqual(result['coverage'][-1]['status'], 'partial')
        for limit in (0, True, 201):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                refresh_repositories(self.store, limit)


if __name__ == '__main__':
    unittest.main()


class GitChangedRefreshTests(BrainLegacyTests):
    """The daily refresh asks Git once and reads only changed documents."""

    def fake_git(self, root, state):
        root = str(Path(root).resolve())
        def git(r, *args):
            if args == ('rev-parse', '--show-toplevel'): return str(r)
            if args == ('rev-parse', 'HEAD'): return state['head']
            if args[:2] == ('ls-files', '-z'): return '\0'.join(state['files']) + '\0'
            if args[0] == 'diff': return '\n'.join(state['diff'])
            if args[0] == 'status': return '\n'.join(state.get('status', []))
            return ''
        return patch('backend.repository_sources.git', git)

    def test_only_changed_files_are_read_and_deleted_ones_withdrawn(self):
        from backend.brain import Brain
        from backend.knowledge_wiki import refresh_repository_sources
        root, paths = self.repository_files('selected', 4)
        state = {'head': 'a' * 40, 'files': list(paths), 'diff': []}
        with self.fake_git(root, state):
            first = refresh_repository_sources(self.store)          # nothing captured yet: all 4 read
            self.assertEqual(first['read'], 4)
            again = refresh_repository_sources(self.store)          # same head, no changes
            self.assertEqual(again['read'], 0)
            (root / paths[1]).write_text('# changed\nNew evidence')
            state.update(head='b' * 40, diff=[paths[1]], files=[p for p in paths if p != paths[3]])
            third = refresh_repository_sources(self.store)
        self.assertEqual(third['read'], 1, 'only the edited file is re-read')
        self.assertEqual(third['withdrawn'], 1, 'the file Git no longer tracks is withdrawn')
        items = {i['key']: i for i in Brain(self.store).state()['items']}
        self.assertEqual(items['repository:selected:' + paths[3]]['status'], 'archived')
        self.assertIn('New evidence', items['repository:selected:' + paths[1]]['text'])
        self.assertEqual(sum(i['status'] != 'archived' for i in items.values()), 3)

    def test_uncommitted_edit_is_seen_through_git_status(self):
        from backend.knowledge_wiki import refresh_repository_sources
        root, paths = self.repository_files('selected', 2)
        state = {'head': 'a' * 40, 'files': list(paths), 'diff': []}
        with self.fake_git(root, state):
            refresh_repository_sources(self.store)
            (root / paths[0]).write_text('# edited, not committed')
            state['status'] = [' M ' + paths[0]]
            r = refresh_repository_sources(self.store)
        self.assertEqual(r['read'], 1)
