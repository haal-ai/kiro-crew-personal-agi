"""Real Git grep fixtures; no index, model, remote, or original repository writes."""
import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.repository_sources import RepositorySources, git, strongest_match


class RepositorySearchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True, capture_output=True)
        (self.root / 'pages').mkdir()
        self.collection = {'id': 'authorized', 'repository_root': str(self.root),
                           'docroots': ['pages'], 'native_source_id': ''}
        self.searcher = RepositorySources(None)
        # An unborn fixture repo has no HEAD; every scope/list/grep/status call
        # still uses real Git and its literal argument handling.
        def fixture_git(root, *args):
            return 'fixture-unborn-head' if args == ('rev-parse', 'HEAD') else git(root, *args)
        self.patch = patch('backend.repository_sources.git', fixture_git)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def tracked(self, path, body):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body)
        subprocess.run(['git', '-C', str(self.root), 'add', '--', path], check=True, capture_output=True)
        return target

    def search(self, query='Agent Commander', limit=20):
        return self.searcher.search(self.collection, {'query': query, 'limit': limit})

    def test_title_after_old_candidate_cap_beats_early_incidental_mentions(self):
        for i in range(45):
            self.tracked(f'pages/a{i:02}.md', '# General overview\nA list mentions agent commanders.\n')
        self.tracked('pages/z.md', '# Agent Commander\nDedicated subject.\n')
        result = self.search(limit=1)
        self.assertEqual(result['hits'][0]['relative_file'], 'pages/z.md')
        self.assertEqual(result['hits'][0]['match']['kind'], 'title')
        self.assertEqual(result['coverage']['inspected_candidates'], 46)
        self.assertTrue(result['coverage']['ranking_complete'])
        self.assertTrue(result['coverage']['output_limited'])

    def test_title_path_tag_heading_phrase_substring_priority_and_stable_ties(self):
        self.tracked('pages/a-body.md', '# Overview\nAgent Commander is mentioned.\n')
        self.tracked('pages/b-plural.md', '# Overview\nagent commanders are mentioned.\n')
        self.tracked('pages/c-section.md', '# Glossary\n### Agent Commander\nDefinition.\n')
        self.tracked('pages/d-tag.md', '---\ntags: [Agent Commander]\n---\n# Tagged\n')
        self.tracked('pages/agent-commander/page.md', '# Different title\nNo body match.\n')
        self.tracked('pages/z-title.md', '# Agent Commander\n')
        self.tracked('pages/y-title.md', '# Agent Commander\n')
        result = self.search()
        self.assertEqual([h['relative_file'] for h in result['hits']], [
            'pages/y-title.md', 'pages/z-title.md', 'pages/agent-commander/page.md',
            'pages/d-tag.md', 'pages/c-section.md', 'pages/a-body.md', 'pages/b-plural.md'])
        self.assertEqual(result, self.search())

    def test_excerpt_uses_strongest_heading_not_early_body_mention(self):
        text = '# Generic overview\nAgent commanders appear in a list.\n' + ('Unrelated text.\n' * 160) + '### Agent Commander\nDedicated explanation.\n'
        self.tracked('pages/overview.md', text)
        hit = self.search()['hits'][0]
        self.assertEqual(hit['match']['kind'], 'heading')
        self.assertEqual(text[hit['match']['start']:hit['match']['end']], 'Agent Commander')
        self.assertIn('Dedicated explanation.', hit['excerpt'])
        self.assertNotIn('appear in a list', hit['excerpt'])
        self.assertEqual(hit['excerpt'], text[hit['excerpt_start']:hit['excerpt_end']])

    def test_queries_are_literal_even_when_option_or_regex_shaped(self):
        body = '# Literal inputs\n.*\n-e\n$(printf example)\n'
        self.tracked('pages/literals.md', body)
        self.tracked('pages/other.md', '# Other\nNothing relevant.\n')
        for query in ('.*', '-e', '$(printf example)'):
            with self.subTest(query=query):
                result = self.search(query)
                self.assertEqual(len(result['hits']), 1)
                match = result['hits'][0]['match']
                self.assertEqual(body[match['start']:match['end']], query)

    def test_unicode_offsets_are_original_text_offsets(self):
        text = '# Overview\nStraße then AGENT COMMANDER and details.\n'
        match = strongest_match('pages/test.md', text, 'Agent Commander')
        self.assertEqual(text[match['start']:match['end']], 'AGENT COMMANDER')
        self.assertEqual(match['start'], text.index('AGENT'))

    def test_scope_untracked_secret_and_symlink_stay_excluded(self):
        self.tracked('pages/good.md', '# Agent Commander\n')
        self.tracked('outside.md', '# Agent Commander\n')
        self.tracked('pages/secret-notes.md', '# Agent Commander\n')
        (self.root / 'pages/untracked.md').write_text('# Agent Commander\n')
        (self.root / 'pages/alias.md').symlink_to(self.root / 'outside.md')
        subprocess.run(['git', '-C', str(self.root), 'add', '--', 'pages/alias.md'], check=True, capture_output=True)
        self.assertEqual([h['relative_file'] for h in self.search()['hits']], ['pages/good.md'])

    def test_candidate_and_byte_limits_are_honestly_reported(self):
        self.tracked('pages/a.md', '# Agent Commander\n')
        self.tracked('pages/b.md', '# Agent Commander\n')
        with patch('backend.repository_sources.SEARCH_CANDIDATE_LIMIT', 1):
            coverage = self.search()['coverage']
            self.assertFalse(coverage['ranking_complete'])
            self.assertEqual(coverage['inspected_candidates'], 1)
            self.assertTrue(coverage['truncated'])
        with patch('backend.repository_sources.SEARCH_BYTE_LIMIT', 1):
            result = self.search()
            self.assertFalse(result['coverage']['ranking_complete'])
            self.assertEqual(result['hits'], [])

    def test_dirty_hash_read_and_published_url_provenance_are_preserved(self):
        target = self.tracked('pages/study/page.md', '# Original\n')
        body = '# Agent Commander\nChanged tracked original.\n'
        target.write_text(body)
        (self.root / 'pages.yaml').write_text('pages:\n  study:\n    folder: pages/study\n    url: https://example.invalid/existing\n')
        hit = self.search()['hits'][0]
        self.assertEqual(hit['source_hash'], hashlib.sha256(body.encode()).hexdigest())
        self.assertTrue(hit['working_tree_modified'])
        self.assertEqual(hit['published_urls'], ['https://example.invalid/existing'])
        self.assertEqual(hit['evidence_group'], 'authorized:pages/study/page.md')
        read = self.searcher.read(self.collection, {'relative_file': hit['relative_file'], 'expected_hash': hit['source_hash']})
        self.assertEqual(read['source_hash'], hit['source_hash'])
        self.assertEqual(target.read_text(), body)


if __name__ == '__main__':
    unittest.main()
