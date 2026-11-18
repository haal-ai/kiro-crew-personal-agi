"""Reviewable many-to-many mapping suggestions over saved account knowledge."""
import asyncio
import hashlib
import json
import math
import ntpath
import posixpath
from urllib.parse import urlsplit, urlunsplit

import aiohttp

from .brain import Brain, _strings, _text
from .initiatives import INITIATIVE, FOLDER, locator, matches
from .knowledge_wiki import EMBED_MODEL, ollama
from .store import now, uid

PROPOSAL = 'initiative-mapping'
_RUNNING = set()
MAX_TOPICS = 8
MAX_FOLDERS = 12
MIN_SIMILARITY = 0.5


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def purpose(row):
    return digest({k: row.get(k) for k in ('id', 'title', 'why', 'status')})


def topic_signature(row):
    return digest({k: row.get(k) for k in ('id', 'title', 'summary', 'page', 'item_ids', 'status')})


def folders_for(item):
    """Use recorded locations only. Never infer a folder from title words."""
    origin = item.get('origin') or {}
    found = set()
    slug = origin.get('artifact_slug')
    if not slug and item.get('key', '').startswith('artifact:'):
        slug = item['key'][9:]
    if slug:
        found.add(('artifact', slug))
    path = origin.get('path')
    if path:
        parent = ntpath.dirname(path) if '\\' in path else posixpath.dirname(path)
        found.add(('local', parent))
    for value in (item.get('url'), origin.get('source_url')):
        if not value:
            continue
        try:
            url = urlsplit(value)
            host = (url.hostname or '').lower()
            if host.endswith('.sharepoint.com'):
                found.add(('sharepoint', urlunsplit((url.scheme, url.netloc, posixpath.dirname(url.path), '', ''))))
            elif host in ('onedrive.live.com', '1drv.ms'):
                found.add(('onedrive', urlunsplit((url.scheme, url.netloc, posixpath.dirname(url.path), '', ''))))
        except ValueError:
            continue
    result = []
    location = item.get('location') or {}
    if location.get('folder_id') and location.get('lineage'):
        result.append({'provider': 'artifact_library', 'locator': location['folder_id'], 'recursive': True,
                       'label': ' / '.join(r['name'] for r in location['lineage'])})
    for provider, path in sorted(found):
        try:
            result.append({'provider': provider, 'locator': locator(provider, path), 'recursive': True,
                           'label': posixpath.basename(path.rstrip('/')) or path})
        except ValueError:
            continue
    return result


def unit(vector):
    if (not isinstance(vector, list) or not vector or len(vector) > 8192
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in vector)):
        raise ValueError('The local embedding service returned an invalid vector')
    length = math.sqrt(sum(v*v for v in vector))
    if not length:
        raise ValueError('The local embedding service returned an empty vector')
    return [v/length for v in vector]


class InitiativeMapping:
    def __init__(self, store):
        self.store = store

    def _snapshot(self, db):
        brain = Brain(self.store)
        config = brain._config(db)
        return ({i['id']: i for i in self.store._list(db, INITIATIVE)},
                {t['id']: t for t in self.store._list(db, 'brain-cluster')},
                {i['id']: i for i in self.store._list(db, 'brain-item')
                 if i.get('status') != 'archived' and brain._source_allowed(i, config)})

    def _current(self, row, initiatives, topics, items):
        owner = initiatives.get(row['initiative_id'])
        if not owner or owner.get('status') == 'archived' or purpose(owner) != row['purpose_signature']:
            return False
        for ident, signature in row['topic_signatures'].items():
            topic = topics.get(ident)
            if not topic or topic.get('status') == 'archived' or topic_signature(topic) != signature:
                return False
        if row['kind'] == 'folder' and row['target'].get('provider') == 'artifact_library':
            if any(i not in items or not matches(row['target'], items[i]) for i in row['evidence']):
                return False
        return all(i in items and items[i].get('fingerprint') == fp for i, fp in row['evidence'].items())

    def view(self):
        with self.store.read() as db:
            initiatives, topics, items = self._snapshot(db)
            rows = self.store._list(db, PROPOSAL)
            last = db.execute("SELECT body FROM settings WHERE id='initiative-mapping-last'").fetchone()
        for row in rows:
            row['stale'] = not self._current(row, initiatives, topics, items)
            row['initiative_title'] = initiatives.get(row['initiative_id'], {}).get('title', 'Unavailable initiative')
            row['sources'] = [{'id': i, 'title': items.get(i, {}).get('title', i),
                               'url': items.get(i, {}).get('url', '')} for i in list(row['evidence'])[:8]]
        rows.sort(key=lambda r: (r['status'] != 'proposed', r['initiative_title'].casefold(), r['kind'], -r['score'], r['id']))
        return {'proposals': rows[:500], 'total': len(rows), 'shown': min(len(rows), 500),
                'pending': sum(r['status'] == 'proposed' for r in rows),
                'last_run': json.loads(last[0]) if last else None}

    async def suggest(self, data, *, embed=None, model=None):
        key = str(self.store.path)
        if key in _RUNNING:
            raise ValueError('A mapping search is already running. Reload before starting another.')
        _RUNNING.add(key)
        try:
            return await self._suggest(data, embed=embed, model=model)
        except aiohttp.ClientError as exc:
            raise ValueError('The existing local embedding service is unavailable. No links were applied.') from exc
        finally:
            _RUNNING.discard(key)

    async def _suggest(self, data, *, embed=None, model=None):
        model = model or EMBED_MODEL

        def prepare():
            with self.store.read() as db:
                initiatives, topics, items = self._snapshot(db)
                for key in ('brain-runtime', 'wiki-build'):
                    saved = db.execute('SELECT body FROM settings WHERE id=?', (key,)).fetchone()
                    if saved and json.loads(saved[0]).get('status') in ('running', 'starting', 'stopping', 'interrupted'):
                        raise ValueError('Finish or settle current knowledge work before suggesting mappings')
            ids = _strings(data.get('initiative_ids', list(initiatives)), 'Initiatives', 50)
            if not ids or any(i not in initiatives or initiatives[i]['status'] == 'archived' for i in ids):
                raise ValueError('Choose one or more existing, non-archived initiatives')
            selected = [initiatives[i] for i in ids]
            current = sorted((t for t in topics.values() if t.get('status') != 'archived'), key=lambda t: t['id'])
            if not current:
                raise ValueError('Capture and organize topics before suggesting mappings')
            if len(current) > 500:
                raise ValueError('This bounded mapping search supports at most 500 current topics')
            return selected, current, items

        initiatives, topics, items = await asyncio.to_thread(prepare)
        texts = [i['title']+'\n'+i['why'][:4000] for i in initiatives]
        texts += [t['title']+'\n'+t.get('summary', '')+'\n'+t.get('page', '')[:1800] for t in topics]
        vectors = []

        async def collect(session=None):
            for start in range(0, len(texts), 32):
                batch = texts[start:start+32]
                if embed:
                    values = await embed(batch)
                else:
                    values = (await ollama(session, '/api/embed', {'model': model, 'input': batch}, 30))['embeddings']
                if not isinstance(values, list) or len(values) != len(batch):
                    raise ValueError('The local embedding service returned an incomplete result')
                vectors.extend(unit(v) for v in values)
        if embed:
            await collect()
        else:
            async with aiohttp.ClientSession() as session:
                await collect(session)
        if len({len(v) for v in vectors}) != 1:
            raise ValueError('The local embedding vectors have different dimensions')
        proposals = []
        for n, initiative in enumerate(initiatives):
            ranked = sorted(((sum(a*b for a, b in zip(vectors[n], vector)), t)
                             for t, vector in zip(topics, vectors[len(initiatives):])),
                            key=lambda pair: (-pair[0], pair[1]['id']))
            chosen = [(score, t) for score, t in ranked if score >= MIN_SIMILARITY][:MAX_TOPICS]
            folder_candidates = {}
            for score, topic in chosen:
                evidence = {i: items[i]['fingerprint'] for i in topic.get('item_ids', []) if i in items}
                signatures = {topic['id']: topic_signature(topic)}
                if topic['id'] not in initiative['topic_ids']:
                    proposals.append(self._proposal(initiative, 'topic', {'id': topic['id'], 'title': topic['title']},
                        score, f'The saved topic "{topic["title"]}" is close to this initiative purpose in the local text comparison. '
                               'This is a candidate link, not a confirmed relationship.',
                        signatures, evidence, model))
                for ident in evidence:
                    for folder in folders_for(items[ident]):
                        key = (folder['provider'], folder['locator'], folder['recursive'])
                        candidate = folder_candidates.setdefault(key, {'folder': folder, 'score': score, 'topics': {}, 'evidence': {}})
                        candidate['topics'].update(signatures)
                        candidate['evidence'][ident] = evidence[ident]
            for candidate in sorted(folder_candidates.values(), key=lambda c: (-c['score'], c['folder']['locator']))[:MAX_FOLDERS]:
                names = [t['title'] for _, t in chosen if t['id'] in candidate['topics']]
                proposals.append(self._proposal(initiative, 'folder', candidate['folder'], candidate['score'],
                    f'{len(candidate["evidence"])} captured source(s) in this folder support these candidate topics: '
                    + '; '.join(names)+'. Neither the topic links nor the folder link is approved.',
                    candidate['topics'], candidate['evidence'], model))
        return await asyncio.to_thread(self._save, proposals, model, len(initiatives), len(topics), [i['id'] for i in initiatives])

    def _proposal(self, initiative, kind, target, score, reason, signatures, evidence, model):
        value = {'initiative_id': initiative['id'], 'purpose_signature': purpose(initiative),
                 'kind': kind, 'target': target, 'score': round(score, 4), 'reason': reason,
                 'topic_signatures': signatures, 'evidence': evidence, 'model': model,
                 'method': 'local_embedding_similarity'}
        return {**value, 'id': 'im_'+digest(value)[:24], 'status': 'proposed', 'revision': 1, 'created': now()}

    def _save(self, proposals, model, initiative_count, topic_count, initiative_ids):
        added = 0
        with self.store.db() as db:
            initiatives, topics, items = self._snapshot(db)
            if any(not self._current(p, initiatives, topics, items) for p in proposals):
                raise ValueError('Knowledge or initiative purposes changed. Run the search again.')
            previous = self.store._list(db, PROPOSAL)
            known = {r['id'] for r in previous}
            for row in previous:
                if (row['status'] == 'proposed' and row['initiative_id'] in initiative_ids
                        and not self._current(row, initiatives, topics, items)):
                    row.update(status='superseded', superseded_at=now(), revision=row['revision']+1)
                    self.store._put(db, PROPOSAL, row)
            for proposal in proposals:
                if proposal['id'] not in known:
                    self.store._put(db, PROPOSAL, proposal)
                    added += 1
            last = {'created': now(), 'added': added, 'candidates': len(proposals), 'initiatives_checked': initiative_count,
                    'topics_checked': topic_count, 'model': model, 'method': 'local_embedding_similarity',
                    'limits': f'At most {MAX_TOPICS} topics and {MAX_FOLDERS} folders per initiative. '
                              'Below-threshold and unselected candidates stay unmapped. Locations come only from captured provenance.'}
            db.execute("INSERT OR REPLACE INTO settings VALUES('initiative-mapping-last',?)", (json.dumps(last),))
        return last

    def review(self, data):
        action = data.get('action')
        if action not in ('accept', 'reject'):
            raise ValueError('Choose accept or reject')
        with self.store.db() as db:
            row = self.store._get(db, PROPOSAL, _text(data.get('id'), 'Proposal', 200, required=True))
            if type(data.get('revision')) is not int or data['revision'] != row['revision'] or row['status'] != 'proposed':
                raise ValueError('This proposal changed or was already reviewed. Reload it.')
            initiatives, topics, items = self._snapshot(db)
            note = _text(data.get('reason', row['reason']), 'Review reason', 6000, required=True)
            destination = data.get('initiative_id', row['initiative_id'])
            if action == 'accept':
                if not self._current(row, initiatives, topics, items):
                    raise ValueError('This proposal is stale. Search again before accepting it.')
                owner = initiatives.get(destination)
                if not owner or owner['status'] == 'archived':
                    raise ValueError('Choose an available initiative')
                at = now()
                if row['kind'] == 'topic':
                    topic_id = row['target']['id']
                    if topic_id not in owner['topic_ids']:
                        owner.update(topic_ids=[*owner['topic_ids'], topic_id], revision=owner['revision']+1, updated=at)
                        self.store._put(db, INITIATIVE, owner)
                else:
                    target = row['target']
                    folders = self.store._list(db, FOLDER)
                    folder = next((f for f in folders if all(f[k] == target[k] for k in ('provider', 'locator', 'recursive'))), None)
                    if folder:
                        if not folder['all_initiatives'] and destination not in folder['initiative_ids']:
                            folder.update(initiative_ids=[*folder['initiative_ids'], destination], revision=folder['revision']+1, updated=at)
                            self.store._put(db, FOLDER, folder)
                    else:
                        self.store._put(db, FOLDER, {**target, 'id': uid(), 'initiative_ids': [destination],
                            'all_initiatives': False, 'revision': 1, 'created': at, 'updated': at})
            row.update(status='accepted' if action == 'accept' else 'rejected', revision=row['revision']+1,
                       reviewed=now(), review_reason=note, reviewed_initiative_id=destination)
            return self.store._put(db, PROPOSAL, row)
