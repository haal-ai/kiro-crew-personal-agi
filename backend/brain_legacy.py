"""Read-only migration of this account's saved Personal AGI choices and snapshots.

This module never opens an original document, a host database, or a native source.
A saved repository selection remains a tracked-document collection; it is not
converted into a general recursive folder grant.
"""
import hashlib
import json
import posixpath
import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit


def _string(value, maximum=2000):
    return value if isinstance(value, str) and len(value) <= maximum and not any(ord(c) < 32 for c in value) else None


def _absolute(value):
    """Validate stored path syntax without resolving or touching the filesystem."""
    value = _string(value, 4096)
    if not value or not value.startswith('/') or value.startswith('//') or '\\' in value:
        return None
    if '..' in PurePosixPath(value).parts:
        return None
    result = posixpath.normpath(value)
    return result if result != '/' else None


def _docroots(root, values):
    result = []
    if not root or not isinstance(values, list):
        return result
    for value in values:
        value = _string(value, 2000)
        if not value or '\\' in value or value.startswith('/'):
            continue
        path = PurePosixPath(value)
        if any(part == '..' or part.startswith('.') for part in path.parts):
            continue
        # A legacy root of '.' is explicit and remains a collection, never a scan.
        joined = _absolute(posixpath.join(root, str(path)))
        if joined and joined not in result:
            result.append(joined)
    return result


def _setting(db, name):
    row = db.execute('SELECT body FROM settings WHERE id=?', (name,)).fetchone()
    try:
        value = json.loads(row[0]) if row else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _visibility(store, db):
    return {record.get('id') for record in store._list(db, 'maintenance-visibility') if record.get('archived')}


def _active(record, kind, archived):
    return not (record.get('hidden') or record.get('archived') or record.get('withdrawn') or kind + ':' + str(record.get('id', '')) in archived)


def _repositories(store, db, archived):
    all_rows = store._list(db, 'repository-collection')
    visible = [row for row in all_rows if _active(row, 'repository-collection', archived)]
    scope = _setting(db, 'library-input').get('repository_scope')
    valid_scope = (isinstance(scope, dict) and type(scope.get('version')) is int and scope['version'] == 1
                   and isinstance(scope.get('selected_ids'), list) and isinstance(scope.get('excluded_ids'), list))
    if valid_scope:
        selected = {value for value in scope['selected_ids'] if isinstance(value, str)}
        excluded = {value for value in scope['excluded_ids'] if isinstance(value, str)}
        allowed = [row for row in visible if row.get('id') in selected and row.get('id') not in excluded][:5]
    else:
        # Match the prior UI's default limit rather than activating extra sources.
        allowed = visible[:5]
    return all_rows, allowed


def _registry(value):
    """Retain bounded provenance fields, never arbitrary app settings or prompts."""
    if not isinstance(value, dict):
        return None
    result = {}
    for key in ('app_id', 'app', 'id', 'job_id', 'jobId', 'file', 'output_file', 'url', 'revision', 'version', 'updated', 'updated_at'):
        item = value.get(key)
        if _string(item) is not None or type(item) in (int, bool):
            result[key] = item
    return result or None


def _url(value):
    value = _string(value) or ''
    if not value or '\\' in value:
        return ''
    try:
        parsed = urlsplit(value)
        if ((not parsed.scheme and not parsed.netloc and value.startswith('/') and not value.startswith('//'))
                or (parsed.scheme in ('http', 'https') and parsed.hostname and not parsed.username and not parsed.password)):
            return value
    except ValueError:
        pass
    return ''


def _source_registry(source, version):
    registry = _registry(version.get('registry')) or _registry(source.get('registry'))
    app = _string(version.get('source_app'), 200) or _string(source.get('source_app'), 200)
    app = app or _string(version.get('app_id'), 200) or _string(source.get('app_id'), 200)
    uri = _string(version.get('native_source_uri')) or ''
    parsed = urlsplit(_url(version.get('url')))
    match = re.fullmatch(r'/api/apps/([A-Za-z0-9_-]+)/output/([A-Za-z0-9_-]+)/([A-Za-z0-9._-]+)', parsed.path)
    if match and not parsed.scheme and not parsed.netloc:
        app = app or match[1]
        registry = {**(registry or {}), 'app_id': match[1], 'job_id': match[2], 'file': match[3]}
    elif uri.startswith('presentation-forge:') and re.fullmatch(r'[A-Za-z0-9_-]+', uri[len('presentation-forge:'):]):
        app = app or 'presentation-forge'
        registry = {**(registry or {}), 'app_id': 'presentation-forge', 'job_id': uri[len('presentation-forge:'):]}
    return app, registry


def configured_sources(store):
    """Recover confirmed app-owned choices; do not discover or authorize new ones."""
    folders, registries, notes = [], [], []
    with store.db() as db:
        archived = _visibility(store, db)
        all_repositories, repositories = _repositories(store, db, archived)
        allowed_ids = {row.get('id') for row in repositories}
        excluded_roots = [path for row in all_repositories if row.get('id') not in allowed_ids
                          for path in _docroots(_absolute(row.get('repository_root')), row.get('docroots'))]
        for row in repositories:
            root = _absolute(row.get('repository_root'))
            roots = _docroots(root, row.get('docroots'))
            if not root or not roots:
                continue
            registries.append({'type': 'repository_collection', 'collection_id': row.get('id'),
                               'name': _string(row.get('name'), 200) or 'Saved repository',
                               'repository_root': root, 'docroots': roots,
                               'native_source_id': _string(row.get('native_source_id'), 200),
                               'scope': 'selected_git_tracked_documentation_only',
                               'extensions': ['.md', '.markdown', '.rst', '.txt', '.html', '.htm']})
        for row in store._list(db, 'daily_question'):
            coverage = row.get('coverage', {})
            if not _active(row, 'daily_question', archived) or not isinstance(coverage, dict):
                continue
            # A typed draft or a folder preview did not confirm source scanning.
            if coverage.get('feed') not in ('folder', 'knowledge-excerpt') or not _string(coverage.get('sourceId'), 200):
                continue
            folder = _absolute(coverage.get('folder'))
            if not folder or any(folder == root or folder.startswith(root + '/') for root in excluded_roots):
                continue
            if folder not in folders:
                folders.append(folder)
        for row in store._list(db, 'subject'):
            if not _active(row, 'subject', archived):
                continue
            for ref in row.get('references', []):
                if not isinstance(ref, dict) or ref.get('hidden') or ref.get('withdrawn'):
                    continue
                key = _string(ref.get('key'), 300) or ''
                if key.startswith('presentation-forge:') and re.fullmatch(r'[A-Za-z0-9_-]+', key[len('presentation-forge:'):]):
                    registries.append({'type': 'app_reference', 'app_id': 'presentation-forge',
                                       'job_id': key[len('presentation-forge:'):], 'key': key,
                                       'url': '/presentation-forge', 'evidence': 'reference_only'})
        for row in store._list(db, 'source'):
            if not _active(row, 'source', archived) or not row.get('versions'):
                continue
            app, registry = _source_registry(row, row['versions'][-1])
            if app and registry:
                registries.append({'type': 'app_reference', 'app_id': app, **registry, 'evidence': 'saved_snapshot_reference'})
    if all_repositories:
        notes.append('Saved repositories retain their selected tracked-document scope; no repository was converted into a recursive folder scan.')
    notes.append('Only confirmed folder feeds saved in this account are recovered. Folder drafts and unsaved native-source selections are unavailable here.')
    unique = {json.dumps(value, sort_keys=True): value for value in registries}
    return {'folders': sorted(folders), 'registries': [unique[key] for key in sorted(unique)], 'notes': notes}


def existing_snapshots(store):
    """Normalize latest current evidence, preserving native and immutable anchors."""
    items = []
    with store.db() as db:
        archived = _visibility(store, db)
        repositories, allowed = _repositories(store, db, archived)
        allowed_ids = {row.get('id') for row in allowed}
        repository_ids = sorted((str(row.get('id')) for row in repositories if row.get('id')), key=len, reverse=True)
        for source in store._list(db, 'source'):
            versions = source.get('versions')
            if not _active(source, 'source', archived) or not isinstance(versions, list) or not versions:
                continue
            version = versions[-1]
            text = version.get('text')
            if not isinstance(text, str) or not text.strip() or len(text) > 200000 or version.get('snapshot_available') is False:
                continue
            number = version.get('version')
            if type(number) is not int or number != len(versions):
                continue
            digest = hashlib.sha256(text.encode()).hexdigest()
            if digest != version.get('hash') or not store.citation_current(db, source, {'id': source['id'], 'version': number}):
                continue
            key = _string(source.get('key'), 200) or 'legacy-source:' + str(source['id'])
            kind = _string(source.get('kind'), 80) or 'note'
            collection = None
            if kind == 'repository_excerpt' or key.startswith('repository:'):
                collection = next((id for id in repository_ids if key.startswith('repository:' + id + ':')
                                   or str(version.get('native_id', '')).startswith(id + ':')), None)
                if collection not in allowed_ids:
                    continue
            origin = {'legacy_source_id': source['id'], 'source_version': number, 'source_hash': digest,
                      'captured': version.get('captured'), 'local_updated': source.get('updated'),
                      'coverage': 'latest saved account snapshot; original source was not refreshed during migration'}
            for name in ('slug', 'artifact_version', 'origin_session', 'source_timestamp', 'native_id',
                         'evidence_level', 'media_type', 'access_checked', 'native_source_uri'):
                value = version.get(name)
                if _string(value) is not None or type(value) in (int, bool):
                    origin[name] = value
            if collection:
                origin['collection_id'] = collection
            app, registry = _source_registry(source, version)
            if app:
                origin['source_app'] = app
            if registry:
                origin['registry'] = registry
            url = _url(version.get('url'))
            original_url = _string(version.get('url'))
            if original_url and not url:
                try:
                    locator = urlsplit(original_url)
                    if not locator.netloc and not locator.scheme and ':' not in original_url:
                        origin['source_url'] = original_url
                    elif locator.scheme == 'file' and not locator.netloc and _absolute(locator.path):
                        origin['source_url'] = original_url
                        origin['path'] = locator.path
                except ValueError:
                    pass
            items.append({'key': key, 'title': _string(source.get('title'), 200) or 'Saved source',
                          'text': text, 'kind': kind, 'url': url,
                          'revision': str(number), 'origin': origin})
    return sorted(items, key=lambda item: item['key'])


def refresh_repositories(store, max_files=40, only=None):
    """Read one rotating page of previously selected Git-tracked documentation.

    The repository adapter remains the authority for selection, symlinks, file
    eligibility, size bounds, source hashing and publication mappings. The cursor
    stores only the last selected identity; a file edit never changes its key.
    """
    from .repository_sources import RepositorySources
    if type(max_files) is not int or not 1 <= max_files <= 200:
        raise ValueError('Refresh 1–200 selected repository files at a time')
    registry = RepositorySources(store)
    cursor_key = 'brain-repository-refresh-cursor'
    with store.db() as db:
        archived = _visibility(store, db)
        _, collections = _repositories(store, db, archived)
        cursor = _setting(db, cursor_key).get('after_key', '')
    cursor = _string(cursor, 500) or ''
    candidates, coverage, by_id = [], [], {}
    for collection in collections:
        id = collection.get('id')
        if not _string(id, 200):
            continue
        by_id[id] = collection
        row = {'source': 'Repository: ' + (_string(collection.get('name'), 200) or id),
               'collection_id': id, 'status': 'ready', 'read': 0, 'errors': 0,
               'scope': 'selected_git_tracked_documentation_only',
               'excerpt_limit': 8000, 'index_started': False,
               'detail': 'Bounded original text excerpts; publication references share the original evidence chain.'}
        coverage.append(row)
        try:
            # This is the same bounded authority used by preview, search and read.
            # Unlike preview's first-200 display page it returns the complete
            # selected tracked set (at most 20,000 paths per collection).
            _, _, paths, excluded = registry._eligible(collection['repository_root'], collection['docroots'])
            row.update(eligible=len(paths), excluded=excluded)
            candidates.extend(('repository:' + id + ':' + path, id, path) for path in paths)
        except (OSError, ValueError, KeyError) as exc:
            row.update(status='unavailable', error=str(exc)[:500])
    candidates.sort()
    # A lexical continuation survives additions/deletions without missing a tail.
    later = [entry for entry in candidates if entry[0] > cursor]
    earlier = [entry for entry in candidates if entry[0] <= cursor]
    page = (later + earlier)[:max_files]
    if only is not None:
        # Read exactly these source keys (changed files), leaving the rotating cursor alone.
        page = [entry for entry in candidates if entry[0] in only][:max_files]
    items = []
    rows = {row['collection_id']: row for row in coverage}
    for key, id, path in page:
        row = rows[id]
        try:
            # Re-read the current account selection for every source read. A
            # hidden or explicitly excluded collection cannot bypass scope.
            with store.db() as db:
                _, current = _repositories(store, db, _visibility(store, db))
            if id not in {value.get('id') for value in current}:
                row.update(status='excluded', detail='Selection changed during refresh; no further source reads.')
                continue
            result = registry.action({'op': 'read', 'id': id, 'relative_file': path, 'start': 0, 'length': 8000})
            item = result.get('item')
            if not isinstance(item, dict) or item.get('collection_id') != id or item.get('relative_file') != path:
                raise ValueError('Repository read returned evidence outside its selected identity')
            text = item.get('excerpt')
            digest = item.get('source_hash')
            if not isinstance(text, str) or not text.strip() or len(text) > 8000 or '\0' in text:
                raise ValueError('Repository returned no bounded readable text')
            if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
                raise ValueError('Repository returned no exact original source hash')
            if hashlib.sha256(text.encode()).hexdigest() != item.get('excerpt_hash'):
                raise ValueError('Repository excerpt digest mismatch')
            published = [_url(value) for value in item.get('published_urls', []) if _url(value)]
            origin = {'source_type': 'selected_git_tracked_repository', 'collection_id': id,
                      'path': posixpath.join(by_id[id]['repository_root'], path),
                      'native_id': id + ':' + path, 'native_source_uri': path,
                      'source_hash': digest, 'excerpt_hash': item['excerpt_hash'],
                      'git_revision': item.get('git_revision'),
                      'working_tree_modified': bool(item.get('working_tree_modified')),
                      'excerpt_start': item.get('excerpt_start', 0), 'excerpt_end': item.get('excerpt_end'),
                      'truncated': len(text) >= 8000,
                      'evidence_level': 'bounded_selected_repository_excerpt_not_full_document',
                      'registry': {'app_id': 'personal-hub', 'id': id},
                      'coverage': 'First 8000 characters; original/publication copies are one evidence chain.'}
            normalized = {'key': key, 'title': _string(item.get('title'), 200) or path,
                          'kind': 'repository_excerpt', 'text': text, 'url': published[0] if published else '',
                          'revision': digest, 'origin': origin}
            if PurePosixPath(path).suffix.casefold() in ('.html', '.htm'):
                normalized['format'] = 'html'
            items.append(normalized)
            row['read'] += 1
        except (OSError, ValueError, KeyError) as exc:
            row['errors'] += 1
            row['status'] = 'partial'
            row['error'] = str(exc)[:500]
    with store.db() as db:
        _, current = _repositories(store, db, _visibility(store, db))
        allowed_ids = {value.get('id') for value in current}
        # Do not publish a read if its collection was deselected while reading.
        items = [item for item in items if item['origin']['collection_id'] in allowed_ids]
        if page and only is None:
            db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',
                       (cursor_key, json.dumps({'after_key': page[-1][0]})))
        # Prior captures of this adapter's selected repositories become hidden
        # derived evidence when the collection is excluded. Originals remain.
        for prior in store._list(db, 'brain-item'):
            origin = prior.get('origin', {})
            if (origin.get('source_type') == 'selected_git_tracked_repository'
                    and origin.get('collection_id') not in allowed_ids and prior.get('status') != 'archived'):
                items.append({k: prior.get(k) for k in ('key', 'title', 'kind', 'url', 'revision', 'origin')} |
                             {'text': '', 'status': 'archived'})
    attempted = {id: sum(entry[1] == id for entry in page) for id in rows}
    for id, row in rows.items():
        row['remaining_in_pass'] = max(0, row.get('eligible', 0) - attempted[id])
        row['rotating'] = bool(row['remaining_in_pass'])
        if row['status'] == 'ready' and row['remaining_in_pass']:
            row['status'] = 'partial'
    coverage.append({'source': 'Selected repository refresh', 'status': 'partial' if len(candidates) > len(page) or any(row['status'] != 'ready' for row in rows.values()) else 'ready',
                     'read': sum(row['read'] for row in rows.values()), 'eligible': len(candidates),
                     'attempted': len(page), 'file_limit': max_files, 'next_after_key': page[-1][0] if page else cursor,
                     'detail': 'Rotates through saved selected collections only. Missing sources remain coverage gaps; originals are never deleted.'})
    return {'items': items, 'coverage': coverage}
