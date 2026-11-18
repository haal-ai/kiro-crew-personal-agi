"""Owner-defined purposes and independent folder/topic associations.

Folder locators are metadata, not permission to read, scan or publish anything.
Matching uses captured provenance only; it never follows a path or URL.
"""
import ntpath
import posixpath
import re
from urllib.parse import unquote, urlsplit, urlunsplit

from .brain import Brain, _strings, _text
from .store import now, uid

INITIATIVE = 'initiative'
FOLDER = 'initiative-folder'
STATUSES = ('draft', 'active', 'paused', 'done', 'archived')
PROVIDERS = ('local', 'artifact', 'artifact_library', 'sharepoint', 'onedrive')


def locator(provider, value):
    value = _text(value, 'Folder location', 3000, required=True)
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError('Folder location contains control characters')
    if provider in ('sharepoint', 'onedrive'):
        parts = urlsplit(value)
        if (parts.scheme != 'https' or not parts.hostname or parts.username or parts.password
                or parts.query or parts.fragment or '\\' in value):
            raise ValueError('Use a direct HTTPS folder URL without query, fragment or credentials')
        path = unquote(parts.path)
        if any(ord(c) < 32 or ord(c) == 127 for c in path) or '\\' in path:
            raise ValueError('Invalid folder URL path')
        if any(p in ('.', '..') for p in path.split('/')):
            raise ValueError('Folder location must not contain dot segments')
        return urlunsplit(('https', parts.netloc.lower(), posixpath.normpath(path or '/'), '', ''))
    if provider == 'artifact_library':
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', value):
            raise ValueError('Choose a Crew library folder ID')
        return value
    if provider == 'artifact':
        if not re.fullmatch(r'[A-Za-z0-9_-]+(?:/[A-Za-z0-9_.-]+)*', value):
            raise ValueError('Use an artifact folder slug, with optional subfolders')
    elif provider == 'local':
        if not (value.startswith('/') or re.match(r'^[A-Za-z]:[\\/]', value) or value.startswith('\\\\')):
            raise ValueError('Use an absolute local folder path')
        if '\\' in value or re.match(r'^[A-Za-z]:/', value):
            value = value.replace('\\', '/')
            if any(p in ('.', '..') for p in value.split('/')):
                raise ValueError('Folder location must not contain dot segments')
            return ntpath.normpath(value).replace('\\', '/').casefold().rstrip('/') or '/'
    else:
        raise ValueError('Unknown folder provider')
    if any(p in ('.', '..') for p in value.split('/')):
        raise ValueError('Folder location must not contain dot segments')
    return posixpath.normpath(value)


def _contains(root, path, recursive):
    if not recursive:
        return posixpath.dirname(path) == root
    return path == root or path.startswith(root.rstrip('/') + '/')


def matches(scope, item):
    origin = item.get('origin') or {}
    provider, root = scope['provider'], scope['locator']
    try:
        if provider == 'artifact_library':
            location = item.get('location') or {}
            return (location.get('folder_id') == root or scope['recursive']
                    and any(r['id'] == root for r in location.get('lineage') or []))
        if provider == 'local':
            path = origin.get('path')
            return bool(path and _contains(root, locator(provider, path), scope['recursive']))
        if provider == 'artifact':
            slug = origin.get('artifact_slug')
            if not slug and item.get('key', '').startswith('artifact:'):
                slug = item['key'][9:]
            if not slug:
                return False
            # A captured artifact is the document for its named artifact folder.
            path = str(slug) + '/' + str(origin.get('native_source_uri') or 'current.html').lstrip('/')
            return _contains(root, path, scope['recursive'])
        for candidate in (item.get('url'), origin.get('source_url')):
            if not candidate:
                continue
            try:
                url = urlsplit(candidate)
                path = locator(provider, urlunsplit((url.scheme, url.netloc, url.path, '', '')))
                if _contains(root, path, scope['recursive']):
                    return True
            except (ValueError, TypeError):
                continue
        return False
    except (ValueError, TypeError):
        return False


class Initiatives:
    def __init__(self, store):
        self.store = store

    def _existing(self, db, kind, data):
        if not data.get('id'):
            return {}
        saved = self.store._get(db, kind, _text(data['id'], 'Identifier', 200, required=True))
        if type(data.get('revision')) is not int or data['revision'] != saved['revision']:
            raise ValueError('This record changed. Reload before saving your edit.')
        return saved

    def save(self, data):
        title = _text(data.get('title', ''), 'Initiative title', 200, required=True)
        why = _text(data.get('why', ''), 'Why', 6000, required=True)
        status = data.get('status', 'draft')
        if status not in STATUSES:
            raise ValueError('Choose a valid initiative status')
        topics = _strings(data.get('topic_ids', []), 'Topic links')
        with self.store.db() as db:
            saved = self._existing(db, INITIATIVE, data)
            available = {c['id'] for c in self.store._list(db, 'brain-cluster') if c.get('status') != 'archived'}
            if set(topics) - available - set(saved.get('topic_ids', [])):
                raise ValueError('Choose existing current topics')
            at = now()
            value = {'id': saved.get('id') or uid(), 'title': title, 'why': why,
                     'status': status, 'topic_ids': topics, 'created': saved.get('created', at),
                     'updated': at, 'revision': saved.get('revision', 0) + 1}
            return self.store._put(db, INITIATIVE, value)

    def save_folder(self, data):
        label = _text(data.get('label', ''), 'Folder label', 200, required=True)
        provider = data.get('provider')
        if provider not in PROVIDERS:
            raise ValueError('Choose a folder provider')
        path = locator(provider, data.get('locator', ''))
        recursive, shared = data.get('recursive', True), data.get('all_initiatives', False)
        if type(recursive) is not bool or type(shared) is not bool:
            raise ValueError('Folder options must be true or false')
        ids = _strings(data.get('initiative_ids', []), 'Initiative links')
        if shared and ids:
            raise ValueError('Choose named initiatives or all initiatives, not both')
        with self.store.db() as db:
            saved = self._existing(db, FOLDER, data)
            known = {i['id'] for i in self.store._list(db, INITIATIVE)}
            if set(ids) - known:
                raise ValueError('Unknown initiative')
            at = now()
            value = {'id': saved.get('id') or uid(), 'label': label, 'provider': provider,
                     'locator': path, 'recursive': recursive, 'all_initiatives': shared,
                     'initiative_ids': ids, 'created': saved.get('created', at),
                     'updated': at, 'revision': saved.get('revision', 0) + 1}
            return self.store._put(db, FOLDER, value)

    def view(self):
        with self.store.read() as db:
            initiatives = self.store._list(db, INITIATIVE)
            folders = self.store._list(db, FOLDER)
            topics = self.store._list(db, 'brain-cluster')
            brain = Brain(self.store)
            config = brain._config(db)
            items = {i['id']: i for i in self.store._list(db, 'brain-item')
                     if i.get('status') != 'archived' and brain._source_allowed(i, config)}
        topic_index = {c['id']: c for c in topics if c.get('status') != 'archived'}
        matched = {f['id']: {i for i, item in items.items() if matches(f, item)} for f in folders}
        for f in folders:
            f['item_count'] = len(matched[f['id']])
        for row in initiatives:
            selected = [f for f in folders if f['all_initiatives'] or row['id'] in f['initiative_ids']]
            folder_items = set().union(*(matched[f['id']] for f in selected))
            topic_items = {i for t in row['topic_ids'] for i in topic_index.get(t, {}).get('item_ids', []) if i in items}
            row.update(folder_ids=[f['id'] for f in selected], folder_item_ids=sorted(folder_items),
                       topic_item_ids=sorted(topic_items), item_count=len(folder_items | topic_items),
                       unavailable_topic_ids=[t for t in row['topic_ids'] if t not in topic_index])
        from .initiative_mapping import InitiativeMapping
        library_folders = {}
        for item in items.values():
            lineage = (item.get('location') or {}).get('lineage') or []
            for n, folder in enumerate(lineage):
                library_folders[folder['id']] = {'id': folder['id'], 'label': ' / '.join(f['name'] for f in lineage[:n+1])}
        return {'initiatives': sorted(initiatives, key=lambda i: (i['status'] == 'archived', i['title'].casefold(), i['id'])),
                'library_folders': sorted(library_folders.values(), key=lambda r: r['label'].casefold()),
                'mapping': InitiativeMapping(self.store).view(),
                'folders': sorted(folders, key=lambda f: (f['label'].casefold(), f['id'])),
                'topics': [{k: c.get(k) for k in ('id', 'title', 'summary', 'parent_id', 'status', 'source')}
                           for c in topics],
                'coverage_note': 'Matches use saved source locations only. A folder link does not read files, grant access or prove that all folder contents are captured.'}
