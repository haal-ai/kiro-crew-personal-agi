"""Per-user collection references; native Knowledge remains the sole index."""
import subprocess
import hashlib
import re
from collections import Counter
from pathlib import Path, PurePosixPath
from .store import now, uid

EXTENSIONS = {'.md', '.markdown', '.rst', '.txt', '.html', '.htm'}
EXCLUDED = {'node_modules', 'vendor', 'dist', 'build', 'generated', '__pycache__', 'secrets', 'credentials'}
SEARCH_CANDIDATE_LIMIT = 200
SEARCH_BYTE_LIMIT = 8_388_608


def document_metadata(text):
    heading = re.search(r'^#{1,6}\s+(.+)$', text[:16000], re.MULTILINE)
    tags = []
    if text.startswith('---\n'):
        end = text.find('\n---', 4, 8192)
        if end >= 0:
            import yaml
            try:
                meta = yaml.safe_load(text[4:end])
                value = meta.get('tags', []) if isinstance(meta, dict) else []
                if isinstance(value, str): value = [value]
                if isinstance(value, list): tags = [v[:100] for v in value[:30] if isinstance(v, str)]
            except yaml.YAMLError: pass
    return heading, tags


def strongest_match(relative, text, query):
    """Rank literal evidence; offsets always address original Unicode text."""
    literal = re.compile(re.escape(query), re.IGNORECASE)
    heading, tags = document_metadata(text)
    choices = []

    def add(rank, kind, value, offset=None):
        found = literal.search(value)
        if not found: return
        start = offset + found.start() if offset is not None else None
        end = offset + found.end() if offset is not None else None
        choices.append((rank, start if start is not None else -1, {
            'kind': kind, 'text': value[:300], 'start': start, 'end': end,
            'line': text.count('\n', 0, start)+1 if start is not None else None,
            'query': query, 'rank': rank}))

    if heading:
        title = heading.group(1)
        add(0 if title.casefold() == query.casefold() else 1, 'title', title, heading.start(1))
    # Slug separators are mechanically normalized only for pathname matching.
    add(2, 'path', re.sub(r'[-_/]+', ' ', relative))
    for tag in tags: add(3, 'tag', tag)
    for section in re.finditer(r'^#{1,6}[ \t]+(.+)$', text, re.MULTILINE):
        value = section.group(1)
        add(4 if value.casefold() == query.casefold() else 5, 'heading', value, section.start(1))
    body = literal.search(text)
    if body:
        # Prefer a whole phrase to an incidental substring (e.g. commanders).
        whole = re.search(r'(?<!\w)' + re.escape(query) + r'(?!\w)', text, re.IGNORECASE)
        selected = whole or body
        start, end = selected.span()
        choices.append((6 if whole else 7, start, {
            'kind': 'body', 'text': text[start:end], 'start': start, 'end': end,
            'line': text.count('\n', 0, start)+1, 'query': query, 'rank': 6 if whole else 7}))
    return min(choices, key=lambda item: item[:2])[2] if choices else None


def safe_relative(value):
    if not isinstance(value, str) or not value or '\\' in value:
        raise ValueError('Explicit relative documentation subroot required')
    p = PurePosixPath(value)
    if p.is_absolute() or any(x in ('..', '.') or x.startswith('.') or x.casefold() in EXCLUDED for x in p.parts):
        raise ValueError('Documentation path is outside allowed scope')
    return p.as_posix()


def git(root, *args):
    try: result = subprocess.run(['git', '--no-optional-locks', '--literal-pathspecs', '-C', str(root), *args], capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc: raise ValueError('Git metadata read unavailable or timed out') from exc
    if result.returncode and not (args and args[0] == 'grep' and result.returncode == 1): raise ValueError('Selected directory must be a readable Git repository')
    if len(result.stdout) > 4_000_000: raise ValueError('Repository listing exceeds bounded preview; narrow documentation roots')
    return result.stdout.decode('utf-8', errors='strict').strip('\n')


def selection(root, roots):
    if not isinstance(root, str) or not Path(root).is_absolute(): raise ValueError('Absolute repository root required')
    try: root = Path(root).resolve(strict=True)
    except OSError as exc: raise ValueError('Selected repository root does not exist or is inaccessible') from exc
    if git(root, 'rev-parse', '--show-toplevel') != str(root): raise ValueError('Select the repository root itself')
    if not isinstance(roots, list) or not 1 <= len(roots) <= 20: raise ValueError('Select 1–20 documentation subroots')
    roots = sorted(set(safe_relative(x) for x in roots))
    for relative in roots:
        p = root / relative
        if not p.is_dir() or not p.resolve().is_relative_to(root): raise ValueError('Documentation subroot must be inside selected repository')
        if any(part.is_symlink() for part in [p, *list(p.parents)[:len(PurePosixPath(relative).parts)-1]]):
            raise ValueError('Symlink documentation roots are excluded')
    return root, roots


class RepositorySources:
    def __init__(self, store): self.store = store

    def action(self, data):
        op = data.get('op', 'list')
        if op == 'preview': return {'collections': self.list(), 'preview': self.preview(data['repository_root'], data['docroots'])}
        if op == 'mapping':
            with self.store.db() as db: record = self.store._get(db, 'repository-collection', data['id'])
            return {'collections': self.list(), 'mapping': self.mapping(record)}
        if op in ('search', 'read'):
            with self.store.db() as db: record = self.store._get(db, 'repository-collection', data['id'])
            if record.get('hidden'): raise ValueError('Restore the collection before reading its files')
            return self.search(record, data) if op == 'search' else {'item': self.read(record, data), 'indexed': False, 'semantic': False}
        if op == 'list': return {'collections': self.list(), 'index_authority': 'native_knowledge'}
        if op not in ('add', 'update', 'hide'): raise ValueError('Unknown repository collection operation')
        with self.store.db() as db:
            prior = self.store._get(db, 'repository-collection', data['id']) if op != 'add' else None
            if op == 'hide':
                if type(data.get('hidden', True)) is not bool: raise ValueError('hidden must be boolean')
                value = {**prior, 'hidden': data.get('hidden', True), 'updated': now()}
            else:
                values = {**(prior or {}), **data}
                root, roots = selection(values.get('repository_root'), values.get('docroots'))
                name = str(values.get('name', '')).strip()
                if not name or len(name) > 200: raise ValueError('Collection name required (1–200 characters)')
                native = values.get('native_source_id', '')
                if not isinstance(native, str) or len(native) > 200: raise ValueError('native_source_id must be a bounded reference')
                value = {**(prior or {}), 'id': prior['id'] if prior else uid(), 'name': name,
                         'repository_root': str(root), 'docroots': roots, 'native_source_id': native,
                         'hidden': prior.get('hidden', False) if prior else False,
                         'created': prior['created'] if prior else now(), 'updated': now(),
                         'index_authority': 'native_knowledge'}
                if not prior:
                    duplicate = next((r for r in self.store._list(db, 'repository-collection') if r['repository_root']==str(root) and r['docroots']==roots), None)
                    if duplicate: return {'collection': duplicate, 'collections': self.store._list(db, 'repository-collection')}
            self.store._put(db, 'repository-collection', value)
            return {'collection': value, 'collections': self.store._list(db, 'repository-collection')}

    def list(self):
        with self.store.db() as db: return self.store._list(db, 'repository-collection')

    def _eligible(self, repository_root, docroots):
        root, roots = selection(repository_root, docroots)
        paths = git(root, 'ls-files', '-z', '--', *roots).split('\0')
        paths = [p for p in paths if p]
        if len(paths) > 20000: raise ValueError('Preview exceeds 20000 tracked paths; narrow documentation roots')
        files = []
        for relative in paths:
            try: clean = safe_relative(relative)
            except ValueError: continue
            p = root / clean
            if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(root): continue
            if any(parent.is_symlink() for parent in p.parents if parent != root and parent.is_relative_to(root)): continue
            if p.suffix.casefold() not in EXTENSIONS: continue
            if p.name.casefold() in ('confluence_id.txt', 'page.storage.html', 'page.storage.xml'): continue
            if any(word in p.name.casefold() for word in ('credential', 'secret', 'private-key')): continue
            files.append(clean)
        return root, roots, files, len(paths)-len(files)

    def preview(self, repository_root, docroots):
        root, roots, files, excluded = self._eligible(repository_root, docroots)
        return {'eligible_count': len(files), 'types': dict(Counter(Path(p).suffix.casefold() for p in files)),
                'excluded_count': excluded, 'files': files[:200], 'truncated': len(files)>200,
                'git_revision': git(root, 'rev-parse', 'HEAD'), 'index_started': False,
                'eligibility': 'tracked documentation preview only; native intake remains authoritative'}

    def _body(self, root, relative):
        path = root / safe_relative(relative)
        # Recheck immediately before opening; do not follow symlink documents.
        if path.is_symlink() or not path.resolve().is_relative_to(root): raise ValueError('Document escaped selected root')
        if any(p.is_symlink() for p in path.parents if p != root and p.is_relative_to(root)):
            raise ValueError('Symlink documentation is excluded')
        try:
            with path.open('rb') as file: raw = file.read(1_048_577)
            if len(raw) > 1_048_576 or b'\0' in raw: raise ValueError('Document exceeds 1 MiB or is binary')
            return raw.decode('utf-8'), hashlib.sha256(raw).hexdigest()
        except (OSError, UnicodeError) as exc: raise ValueError('Document is unreadable or not UTF-8 text') from exc

    def _item(self, collection, root, relative, text, digest, start, length, mappings, head):
        excerpt = text[start:start+length]
        heading, tags = document_metadata(text)
        links = [{'label': m.group(1)[:200], 'target': m.group(2)[:500]}
                 for m in list(re.finditer(r'(?<!!)\[([^\]\n]{1,200})\]\(([^)\s]{1,500})\)', text[:64000]))[:50]]
        published = [m for m in mappings if m['relative_file'] == relative]
        return {'collection_id': collection['id'], 'title': heading.group(1)[:200] if heading else Path(relative).stem,
                'relative_file': relative, 'excerpt': excerpt, 'excerpt_start': start, 'excerpt_end': start+len(excerpt),
                'source_hash': digest, 'excerpt_hash': hashlib.sha256(excerpt.encode()).hexdigest(),
                'git_revision': head, 'working_tree_modified': bool(git(root, 'status', '--porcelain', '--', relative)),
                'published_urls': sorted({m['published_url'] for m in published if m['published_url']}),
                'publication_mappings': published, 'evidence_group': collection['id'] + ':' + relative,
                'tags': tags, 'markdown_links': links, 'private': True, 'external_use_authorized': False,
                'metadata_coverage': {'frontmatter_scan_characters': 8192, 'link_scan_characters': min(len(text),64000), 'link_limit': 50, 'tags_limit': 30}}

    def search(self, collection, data):
        query, limit = data.get('query'), data.get('limit', 10)
        if not isinstance(query, str) or not query.strip() or len(query)>300 or '\n' in query or '\r' in query:
            raise ValueError('Literal query must contain 1–300 characters on one line')
        if type(limit) is not int or not 1 <= limit <= 20: raise ValueError('Search limit must be 1–20')
        root, roots, eligible, _ = self._eligible(collection['repository_root'], collection['docroots'])
        matched = git(root, 'grep', '--no-recurse-submodules', '--no-textconv', '-l', '-z', '-I', '-i', '-F', '-e', query, '--', *roots).split('\0')
        allowed = set(eligible)
        path_matches = {p for p in eligible if re.search(re.escape(query), re.sub(r'[-_/]+', ' ', p), re.IGNORECASE)}
        matches = sorted(({p for p in matched if p in allowed} | path_matches), key=lambda p: (p not in path_matches, p))
        mappings = self.mapping(collection); head = git(root, 'rev-parse', 'HEAD')
        ranked, skipped, inspected, inspected_bytes = [], 0, 0, 0
        for path in matches:
            if inspected >= SEARCH_CANDIDATE_LIMIT or inspected_bytes >= SEARCH_BYTE_LIMIT: break
            inspected += 1
            try: text, digest = self._body(root, path)
            except ValueError: skipped += 1; continue
            size = len(text.encode('utf-8'))
            if inspected_bytes + size > SEARCH_BYTE_LIMIT:
                inspected -= 1
                break
            inspected_bytes += size
            match = strongest_match(path, text, query)
            if not match: skipped += 1; continue
            ranked.append((match['rank'], path, text, digest, match))
        ranked.sort(key=lambda item: item[:2])
        hits = []
        for _, path, text, digest, match in ranked[:limit]:
            item = self._item(collection, root, path, text, digest, max(0,(match['start'] or 0)-200), 1600, mappings, head)
            item['match'] = match
            hits.append(item)
        return {'hits': hits, 'retrieval': 'literal_git_worktree', 'indexed': False, 'semantic': False,
                'coverage': {'eligible_files': len(eligible), 'matched_paths': len(matches), 'returned': len(hits),
                             'skipped_unreadable_or_changed': skipped, 'truncated': len(matches)>len(hits), 'scope': collection['docroots'],
                             'inspected_candidates': inspected, 'candidate_limit': SEARCH_CANDIDATE_LIMIT,
                             'inspected_bytes': inspected_bytes, 'byte_limit': SEARCH_BYTE_LIMIT,
                             'ranking_complete': inspected == len(matches) and skipped == 0, 'output_limited': len(ranked)>limit,
                             'ordering': 'title/path/tag/heading/whole-phrase/body; relative_file tie-break',
                             'path_matching': 'literal phrase with slug separators normalized'}}

    def read(self, collection, data):
        root, roots, eligible, _ = self._eligible(collection['repository_root'], collection['docroots'])
        path = safe_relative(data.get('relative_file'))
        if path not in eligible: raise ValueError('Read only tracked eligible files in registered documentation roots')
        start, length = data.get('start', 0), data.get('length', 4000)
        if type(start) is not int or start < 0 or type(length) is not int or not 1 <= length <= 8000:
            raise ValueError('Excerpt requires nonnegative start and length1–8000')
        text, digest = self._body(root, path)
        if data.get('expected_hash') is not None and data['expected_hash'] != digest: raise ValueError('Document changed; search again before reading')
        if start > len(text): raise ValueError('Excerpt starts after document end')
        return self._item(collection,root,path,text,digest,start,length,self.mapping(collection),git(root,'rev-parse','HEAD'))

    def mapping(self, collection):
        # PyYAML is already a host dependency, never installed by the app.
        import yaml
        root, roots = selection(collection['repository_root'], collection['docroots'])
        revision = git(root, 'rev-parse', 'HEAD')
        dirty = bool(git(root, 'status', '--porcelain', '--', *roots, 'pages.yaml', 'spaces/docs.yaml'))
        items = []
        for mapping_file in ('pages.yaml', 'spaces/docs.yaml'):
            path = root / mapping_file
            if not path.exists(): continue
            if path.is_symlink() or not path.resolve().is_relative_to(root) or path.stat().st_size > 2_000_000:
                raise ValueError('Publication mapping is outside bounded selected repository')
            try: content = yaml.safe_load(path.read_text()) or {}
            except (yaml.YAMLError, OSError) as exc: raise ValueError('Publication mapping is unreadable or invalid YAML') from exc
            if not isinstance(content, dict) or not isinstance(content.get('pages', {}), dict): raise ValueError('Invalid publication mapping')
            for entry in content.get('pages', {}).values():
                if not isinstance(entry, dict): continue
                try: relative = safe_relative(str(entry.get('folder', '')) + '/page.md')
                except ValueError: continue
                if not any(PurePosixPath(relative).is_relative_to(PurePosixPath(r)) for r in roots): continue
                if not (root / relative).is_file() or (root / relative).is_symlink() or not (root / relative).resolve().is_relative_to(root): continue
                url = entry.get('url') or ''
                if not isinstance(url, str) or (url and not url.startswith('https://')): url = ''
                items.append({'relative_file': relative, 'git_revision': revision,
                    'worktree_dirty': dirty,
                    'mapping_file': mapping_file, 'space': content.get('space', {}).get('key', ''),
                    'page_id': str(entry.get('id') or ''), 'published_url': url,
                    'recorded_sync_version': entry.get('last_synced_version'),
                    'evidence_group': collection['id'] + ':' + relative,
                    'native_source_id': collection['native_source_id'], 'remote_current_verified': False})
                if len(items) > 2000: raise ValueError('Publication mapping exceeds bounded limit')
        return items
