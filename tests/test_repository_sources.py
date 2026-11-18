import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from backend.store import Store
from backend.repository_sources import RepositorySources


class RepositorySourcesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'repo'; self.root.mkdir()
        (self.root / 'pages/study').mkdir(parents=True)
        (self.root / 'pages/study/page.md').write_text('Original repository page')
        self.store = Store(Path(self.temp.name) / 'app')
        self.registry = RepositorySources(self.store)
        def git(root, *args):
            if args == ('rev-parse', '--show-toplevel'): return str(self.root.resolve())
            if args == ('rev-parse', 'HEAD'): return '0123456789abcdef'
            return 'pages/study/page.md\0pages/.env\0pages/secret.txt\0pages/image.png\0'
        self.patch = patch('backend.repository_sources.git', git); self.patch.start(); self.addCleanup(self.patch.stop)
        self.data = {'op': 'add', 'name': 'Confluence pages', 'repository_root': str(self.root),
                     'docroots': ['pages'], 'native_source_id': 'native-only-reference'}

    def test_registry_is_per_store_persistent_and_hide_never_deletes_sources(self):
        source = self.store.capture({'text': 'A native-source snapshot', 'key': 'native:original'})
        value = self.registry.action(self.data)['collection']
        self.assertEqual(self.registry.action(self.data)['collection']['id'], value['id'])
        self.registry.action({'op': 'hide', 'id': value['id']})
        reopened = RepositorySources(Store(self.store.path.parent)).list()[0]
        self.assertTrue(reopened['hidden'])
        self.assertEqual(self.store.state()['sources'], [source])
        self.assertEqual(RepositorySources(Store(Path(self.temp.name) / 'other-user')).list(), [])
        self.assertEqual((self.root / 'pages/study/page.md').read_text(), 'Original repository page')

    def test_preview_only_tracked_eligible_docs_and_no_native_job(self):
        preview = self.registry.action({**self.data, 'op': 'preview'})['preview']
        self.assertEqual(preview['files'], ['pages/study/page.md'])
        self.assertEqual(preview['excluded_count'], 3)
        self.assertEqual(preview['eligible_count'], 1)
        self.assertFalse(preview['index_started'])
        self.assertEqual(self.registry.list(), [])

    def test_scope_traversal_hidden_and_symlink_are_refused(self):
        for roots in (['../repo'], ['.git'], ['pages/../../'], ['/absolute']):
            with self.subTest(roots=roots), self.assertRaises(ValueError):
                self.registry.action({**self.data, 'docroots': roots})
        (self.root / 'alias').symlink_to(self.root / 'pages', target_is_directory=True)
        with self.assertRaises(ValueError): self.registry.action({**self.data, 'docroots': ['alias']})

    def test_literal_search_read_provenance_and_metadata_without_index(self):
        page = self.root / 'pages/study/page.md'
        page.write_text('---\ntags: [knowledge, architecture]\n---\n# Original study\nEvidence for native plumbing. [Published](https://example.invalid/page)\n')
        collection = self.registry.action(self.data)['collection']
        before = self.store.state()
        result = self.registry.action({'op': 'search', 'id': collection['id'], 'query': 'native', 'limit': 1})
        self.assertFalse(result['indexed']); self.assertFalse(result['semantic'])
        hit = result['hits'][0]
        self.assertEqual(hit['title'], 'Original study')
        self.assertIn('native plumbing', hit['excerpt'])
        self.assertEqual(hit['tags'], ['knowledge', 'architecture'])
        self.assertEqual(hit['markdown_links'][0]['target'], 'https://example.invalid/page')
        self.assertTrue(hit['private']); self.assertFalse(hit['external_use_authorized'])
        self.assertEqual(hit['git_revision'], '0123456789abcdef')
        item = self.registry.action({'op': 'read', 'id': collection['id'], 'relative_file': hit['relative_file'],
                                    'expected_hash': hit['source_hash'], 'start': 0, 'length': 25})['item']
        self.assertEqual(len(item['excerpt']), 25)
        self.assertEqual(item['source_hash'], hit['source_hash'])
        self.assertEqual(self.store.state(), before)
        page.write_text('Changed original')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.registry.action({'op': 'read', 'id': collection['id'], 'relative_file': hit['relative_file'], 'expected_hash': hit['source_hash']})

    def test_direct_read_refuses_untracked_outside_hidden_and_unbounded(self):
        collection = self.registry.action(self.data)['collection']
        (self.root / 'pages/untracked.md').write_text('Not tracked')
        for name in ('../outside.md', 'pages/untracked.md', 'pages/secret.txt'):
            with self.subTest(path=name), self.assertRaises(ValueError):
                self.registry.action({'op': 'read', 'id': collection['id'], 'relative_file': name})
        for query, limit in (('', 1), ('a\nb', 1), ('a', 21), ('a', True)):
            with self.subTest(query=query, limit=limit), self.assertRaises(ValueError):
                self.registry.action({'op': 'search', 'id': collection['id'], 'query': query, 'limit': limit})
        self.registry.action({'op': 'hide', 'id': collection['id']})
        with self.assertRaisesRegex(ValueError, 'Restore'):
            self.registry.action({'op': 'search', 'id': collection['id'], 'query': 'original'})

    def test_mapping_preserves_exact_recorded_url_and_groups_duplicate_manifestations(self):
        (self.root / 'spaces').mkdir()
        (self.root / 'pages.yaml').write_text('space:\n  key: PERSONAL\npages:\n  study:\n    folder: pages/study\n    id: "123"\n    url: https://example.invalid/wiki/existing\n')
        (self.root / 'spaces/docs.yaml').write_text('space:\n  key: DOCS\npages:\n  study:\n    folder: pages/study\n    id: "456"\n    url: ""\n')
        collection = self.registry.action(self.data)['collection']
        result = self.registry.action({'op': 'mapping', 'id': collection['id']})['mapping']
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]['evidence_group'], result[1]['evidence_group'])
        self.assertEqual([r['published_url'] for r in result], ['https://example.invalid/wiki/existing', ''])
        self.assertTrue(all(r['git_revision']=='0123456789abcdef' and not r['remote_current_verified'] for r in result))
