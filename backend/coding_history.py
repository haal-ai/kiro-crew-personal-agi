"""Selected local conversation excerpts, not client memory databases.

The route authorizes the dashboard owner before constructing this reader.
Search never captures evidence. Capture rechecks the exact reviewed revision.
"""
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import stat

from .brain import Brain

ROOTS = {
    'codex': (('.codex/sessions', 'rollout-*.jsonl'),
              ('.codex/archived_sessions', 'rollout-*.jsonl')),
    'devin': (('.local/share/devin/cli/summaries', 'history_*.md'),
              ('.local/share/devin/cli/transcripts', '*.json')),
}
FILE_LIMIT = 120
CATALOG_LIMIT = 4000
FILE_BYTES = 524288
TOTAL_BYTES = 16777216
EXCERPT_CHARS = 12000
LIMITS = [
    'Search reads local conversation exports only. It does not read client memory databases or credential files.',
    'Only visible user and assistant text is selected. System prompts, tool output and reasoning records are excluded.',
    'Recent files are searched first. File, byte and excerpt limits can omit relevant work.',
    'Active sessions may have no current export. Missing text is not evidence that no work occurred.',
    'Copies of a conversation are not independent evidence. Devin text exports can overlap.',
    'Saving an excerpt does not approve initiative links, regenerate a report or publish anything.',
]


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _visible(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return '\n'.join(str(p.get('text', '')) for p in value
                         if isinstance(p, dict) and p.get('type') in ('text', 'input_text', 'output_text'))
    return ''


def conversation(text, provider, suffix):
    """Return only supported conversational text and known source dates."""
    messages, session, date = [], '', None

    def add(role, body, at=None):
        if role not in ('user', 'assistant'):
            return
        body = _visible(body)
        body = re.sub(r'<(available_skills|additional_metadata|rules)\b[^>]*>.*?</\1>', '',
                      body, flags=re.S)
        if body.strip():
            messages.append((str(at or '') + ' ' + role + ': ' + body.strip()).strip())

    if provider == 'codex':
        for line in text.splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not isinstance(record, dict) or not isinstance(record.get('payload'), dict):
                continue
            body = record['payload']
            if record.get('type') == 'session_meta':
                session = str(body.get('id') or '')[:256]
                date = record.get('timestamp') if isinstance(record.get('timestamp'), str) else None
            if (record.get('type') == 'response_item' and body.get('type') == 'message'
                    and body.get('phase') in (None, 'final_answer', 'commentary')):
                add(body.get('role'), body.get('content'), record.get('timestamp'))
    elif suffix == '.md':
        blocks = re.split(r'^=== MESSAGE \d+ - (User|Assistant|System|Tool) ===\s*$', text, flags=re.M)
        for role, body in zip(blocks[1::2], blocks[2::2]):
            add(role.lower(), body)
    else:
        try:
            record = json.loads(text)
        except ValueError:
            return '', '', None
        if not isinstance(record, dict) or not str(record.get('schema_version', '')).startswith('ATIF-'):
            return '', '', None
        session = str(record.get('session_id') or '')[:256]
        for step in record.get('steps', []):
            if isinstance(step, dict):
                add({'agent': 'assistant'}.get(step.get('source'), step.get('source')),
                    step.get('message'), step.get('timestamp'))
    return '\n\n'.join(messages), session, date


class CodingHistory:
    def __init__(self, store, home=None, scrub=None):
        self.store = store
        self.home = Path(home or Path.home()).resolve()
        self.scrub = scrub

    def _catalog(self, providers):
        clients, capped, unavailable = [], False, []
        per_client = max(1, CATALOG_LIMIT // len(providers))
        for provider in providers:
            available, files = False, []
            for relative, pattern in ROOTS[provider]:
                root = self.home / relative
                if not root.is_dir() or root.resolve() != root:
                    continue
                available = True
                def paths():
                    if provider == 'codex':
                        # Native rollouts use YYYY/MM/DD; visit recent days before the cap.
                        def dated(parent, expression):
                            return sorted((p for p in parent.iterdir() if re.fullmatch(expression, p.name)
                                           and p.is_dir() and p.resolve() == p), reverse=True)
                        for year in dated(root, r'\d{4}'):
                            for month in dated(year, r'\d{2}'):
                                for day in dated(month, r'\d{2}'):
                                    yield from sorted(day.glob(pattern), reverse=True)
                        yield from sorted(root.glob(pattern), reverse=True)
                    else:
                        yield from root.glob(pattern)
                for index, file in enumerate(itertools.islice(paths(), per_client + 1)):
                    if index == per_client:
                        capped = True
                        break
                    try:
                        if file.resolve() != file or not file.is_file():
                            continue
                        files.append((file.stat().st_mtime_ns, provider, file))
                    except OSError:
                        continue
            if not available:
                unavailable.append(provider)
            files.sort(key=lambda row: (-row[0], str(row[2])))
            if len(files) > per_client:
                capped = True
            clients.append(files[:per_client])
        # One busy client cannot consume the other's search byte allowance.
        combined = [row for rows in itertools.zip_longest(*clients) for row in rows if row is not None]
        return combined, capped, unavailable

    def search(self, data):
        if set(data) - {'action', 'providers', 'query', 'selected', 'offset'}:
            raise ValueError('Unknown coding history field')
        providers, query = data.get('providers'), data.get('query')
        if (not isinstance(providers, list) or not providers or len(providers) > 2
                or len(set(map(str, providers))) != len(providers)
                or any(not isinstance(p, str) or p not in ROOTS for p in providers)):
            raise ValueError('Select Codex, Devin or both')
        if not isinstance(query, str) or not 2 <= len(query.strip()) <= 160 or '\0' in query:
            raise ValueError('Use a search phrase of 2 to 160 characters')
        query = query.strip()
        offset = data.get('offset', 0)
        if type(offset) is not int or not 0 <= offset <= CATALOG_LIMIT:
            raise ValueError('Invalid history search window')
        catalog, capped, unavailable = self._catalog(providers)
        results, used, scanned, errors, partial, attempted = [], 0, 0, 0, 0, 0
        by_client = {provider: 0 for provider in providers}
        for _, provider, file in catalog[offset:]:
            if attempted >= FILE_LIMIT or used + FILE_BYTES > TOTAL_BYTES:
                break
            attempted += 1
            try:
                fd = os.open(file, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
                with os.fdopen(fd, 'rb') as stream:
                    metadata = os.fstat(stream.fileno())
                    if not stat.S_ISREG(metadata.st_mode):
                        continue
                    raw = stream.read(FILE_BYTES // 2)
                    bounded = metadata.st_size > FILE_BYTES
                    if bounded:
                        stream.seek(-FILE_BYTES // 2, os.SEEK_END)
                    tail = stream.read(FILE_BYTES // 2)
                    if bounded and file.suffix == '.md':
                        boundary = re.search(rb'^=== MESSAGE \d+ - (?:User|Assistant|System|Tool) ===', tail, re.M)
                        tail = tail[boundary.start():] if boundary else b''
                        raw += b'\n=== MESSAGE 999999 - System ===\n' + tail
                    elif bounded:
                        raw += b'\n' + tail.partition(b'\n')[2]
                    else:
                        raw += tail
                used += len(raw)
                scanned += 1
                by_client[provider] += 1
                if bounded:
                    partial += 1
                text, session, date = conversation(raw.decode('utf8', errors='replace'), provider, file.suffix)
            except (OSError, ValueError, TypeError, AttributeError):
                errors += 1
                continue
            found = re.search(re.escape(query), text, re.I)
            if not found:
                continue
            chunk = found.start() // EXCERPT_CHARS
            content = text[chunk * EXCERPT_CHARS:(chunk + 1) * EXCERPT_CHARS]
            title = provider.title() + ': ' + text.splitlines()[0][:160]
            if self.scrub:
                content = self.scrub.outbound(content).text
                title = self.scrub.outbound(title).text
            relative = file.relative_to(self.home).as_posix()
            ident = _hash(provider + ':' + relative)[:24] + ':' + str(chunk)
            revision = _hash(json.dumps([title, content, session, date], sort_keys=True))
            results.append({'id': ident, 'provider': provider, 'revision': revision,
                            'title': title,
                            'text': content, 'path': relative, 'session': session,
                            'source_date': date, 'bounded_file': bounded,
                            'excerpt_start': chunk * EXCERPT_CHARS,
                            'excerpt_end': min(len(text), (chunk + 1) * EXCERPT_CHARS)})
        return {'items': results, 'query': query, 'providers': providers,
                'coverage': {'catalog_files': len(catalog), 'scanned_files': scanned,
                             'unsearched_files': max(0, len(catalog) - scanned), 'catalog_capped': capped,
                             'window_start': offset, 'next_offset': offset + attempted if offset + attempted < len(catalog) else None,
                             'files_read_by_client': by_client,
                             'bounded_files': partial, 'unreadable_files': errors, 'bytes_read': used,
                             'unavailable_providers': unavailable},
                'limits': LIMITS}

    def action(self, data):
        if not isinstance(data, dict) or data.get('action') not in ('search', 'capture'):
            raise ValueError('Choose search or capture')
        if data['action'] == 'search':
            if 'selected' in data:
                raise ValueError('Search does not capture evidence')
            return self.search(data)
        selected = data.get('selected')
        if (not isinstance(selected, list) or not 1 <= len(selected) <= 20
                or any(not isinstance(row, dict) or set(row) != {'id', 'revision'} for row in selected)
                or any(not isinstance(row['id'], str) or not isinstance(row['revision'], str) for row in selected)
                or len({row['id'] for row in selected}) != len(selected)):
            raise ValueError('Select 1 to 20 distinct reviewed excerpts')
        fresh = {row['id']: row for row in self.search(data)['items']}
        if any(row['id'] not in fresh or row['revision'] != fresh[row['id']]['revision'] for row in selected):
            raise ValueError('A selected export changed or left the search window. Search again and review it.')
        items = []
        for choice in selected:
            row = fresh[choice['id']]
            # Text exports may overlap without a durable native session identity.
            group = row['session'] or 'unidentified-text-exports'
            items.append({'key': 'coding:' + row['provider'] + ':' + row['id'],
                          'kind': 'coding_session', 'title': row['title'], 'text': row['text'],
                          'revision': row['revision'],
                          'origin': {'source_type': 'client_work_history', 'source_app': row['provider'],
                                     'path': row['path'], 'source_session': row['provider'] + ':' + group,
                                     'source_timestamp': row['source_date'], 'source_hash': row['revision'],
                                     'excerpt_start': row['excerpt_start'], 'excerpt_end': row['excerpt_end'],
                                     'truncated': True, 'coverage': 'Selected conversation excerpt; not full memory'}})
        result = Brain(self.store).capture({'items': items})
        return {'counts': result['counts'], 'evidence_ids': [row['id'] for row in result['items']],
                'limits': LIMITS}
