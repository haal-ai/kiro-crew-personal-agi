"""Bounded lifecycle snapshots of already authorized, account-owned evidence."""
import re
import json

from .brain import Brain, ITEM
from .coding_history import EXCERPT_CHARS
from .problem_analysis import ProblemAnalysis, _hash, STOP_WORDS

# Each AI step may run four minutes, which fits about 72 sources.
LIMIT = 72


def permitted(store, item, config):
    flag = {'session': 'sessions', 'artifact': 'artifacts'}.get(item.get('kind'))
    if config.get('economical'):
        from .knowledge_quality import assess
        if assess(item)['role'] in ('repair','incidental'):return False
    return (not flag or config.get(flag, True)) and Brain(store)._source_allowed(item, config)


def conversation_group(item):
    origin = item.get('origin') or {}
    session = next((origin.get(k) for k in ('source_session', 'origin_session', 'session_id') if origin.get(k)), None)
    if not session and item.get('kind') == 'session':
        session = origin.get('native_id') or item.get('key', '').removeprefix('session:')
    if session:
        session = re.sub(r'^(?:dashboard[:_])+', '', str(session)).removesuffix('.jsonl')
        return 'conversation:' + session
    if origin.get('derived_from') or origin.get('lineage'):
        return 'lineage:' + _hash(origin.get('derived_from') or origin.get('lineage'))[:24]
    return 'content:' + str(item.get('hash') or _hash(item.get('versions', [{}])[-1].get('text', '')))


def applications(graph, store, db):
    result = set()
    config = Brain(store)._config(db)
    rows = db.execute("SELECT id,json_extract(body,'$.origin.app') AS app,"
                      "json_extract(body,'$.origin.source_app') AS source_app FROM records WHERE kind=?", (ITEM,))
    for row in rows:
        ident = row['id']
        meta = graph['items'].get(ident, {})
        if not meta.get('allowed'):
            continue
        flag = {'session': 'sessions', 'artifact': 'artifacts'}.get(meta.get('kind'))
        if flag and not config.get(flag, True):
            continue
        for key in ('app', 'source_app'):
            if isinstance(row[key], str) and row[key].strip():
                result.add(row[key].strip())
    # This application's own history is always available, even though its own
    # work is captured from conversations rather than tagged with an app origin.
    result.add('Personal AGI')
    return sorted(result, key=str.casefold)[:200]


def freeze(store, db, target, explicit_ids):
    helper = ProblemAnalysis(store)
    graph = helper._graph(db)
    clusters = graph['clusters']
    if target['type'] in ('cluster', 'subcluster'):
        chosen = clusters.get(target['id'])
        if not helper._live(chosen):
            raise ValueError('Choose an existing, unarchived cluster')
        if bool(chosen.get('parent_id')) != (target['type'] == 'subcluster'):
            raise ValueError('Target kind does not match the cluster hierarchy')
        scope = {target['id']}
        for _ in range(2):
            scope.update(c['id'] for c in clusters.values() if helper._live(c) and c.get('parent_id') in scope)
        ids = sorted({i for c in scope for i in clusters[c].get('item_ids', [])})
        target = {**target, 'title': chosen['title']}
        # Historical memories need not create a topic to remain available for
        # that topic's lifecycle. Retrieve candidates; the LLM judges relevance.
        from .knowledge_quality import tokens
        terms=tokens(chosen.get('title','')+' '+chosen.get('summary',''))
        if len(terms)>=2:
            historical=[]
            for row in db.execute("SELECT id,json_extract(body,'$.title') AS title,substr(json_extract(body,'$.versions[#-1].text'),1,4000) AS text FROM records WHERE kind=?",(ITEM,)):
                if not graph['items'].get(row['id'],{}).get('allowed') or row['id'] in ids:continue
                score=5*len(terms&tokens(row['title']))+len(terms&tokens(row['text']))
                if len(terms&tokens(str(row['title'])+' '+str(row['text'])))>=3 and score>=5:
                    historical.append((-score,row['id']))
            ids.extend(i for _,i in sorted(historical)[:LIMIT])
    else:
        scope = set(); dated = {}
        terms = set(re.findall(r'\w{2,}', target['id'].casefold())) - STOP_WORDS - {'app', 'application'}
        ranked = []
        rows = db.execute("SELECT id,json_extract(body,'$.title') AS title,"
                          "json_extract(body,'$.origin.app') AS app,"
                          "json_extract(body,'$.origin.source_app') AS source_app,"
                          "substr(json_extract(body,'$.versions[#-1].text'),1,"
                          "CASE WHEN json_extract(body,'$.kind')='coding_session' THEN ? ELSE 4000 END) AS text,"
                          "coalesce(json_extract(body,'$.origin.source_timestamp'),json_extract(body,'$.updated'),'') AS at, "
                          "json_extract(body,'$.kind') AS kind "
                          "FROM records WHERE kind=?", (EXCERPT_CHARS, ITEM))
        git = []
        phrases = {target['id'].casefold(), target['id'].casefold().replace('-', ' '), target['id'].casefold().replace(' ', '-')}
        for row in rows:
            ident = row['id']
            meta = graph['items'].get(ident, {})
            if not meta.get('allowed'):
                continue
            title = str(row['title'] or '').casefold()
            exact = target['id'].casefold() in [str(row[k] or '').casefold() for k in ('app', 'source_app')]
            text = str(row['text'] or '').casefold()
            # The application named in the title or text counts, not only provenance.
            score = 100 if exact else (20 if any(p in title for p in phrases) else 0) + \
                (10 if any(p in text for p in phrases) else 0) + sum(5 for term in terms if term in title)
            if score:
                ranked.append((-score, ident))
                dated[ident] = str(row['at'] or '')
                if exact and row['kind'] == 'repository_history':
                    git.append(ident)
        ids = [i for _, i in sorted(ranked)]
        # Topic pages that name the application carry its distilled decisions.
        for c in clusters.values():
            words = (str(c.get('title', '')) + ' ' + str(c.get('summary', ''))).casefold()
            if helper._live(c) and c.get('source') == 'topic-pages' and any(p in words for p in phrases):
                scope.add(c['id'])
    unknown = set(explicit_ids) - {i for i, v in graph['items'].items() if v.get('allowed')}
    if unknown:
        raise ValueError('Selected evidence is unavailable in this account')
    ids = list(dict.fromkeys([*explicit_ids, *ids]))
    config = Brain(store)._config(db)
    eligible = []
    for ident in ids:
        if graph['items'].get(ident, {}).get('allowed'):
            source = store._get(db, ITEM, ident)
            if permitted(store, source, config):
                eligible.append(ident)
            elif ident in explicit_ids:
                raise ValueError('Selected evidence is outside the current source scope')
    selected = eligible[:LIMIT]
    if target['type'] == 'application' and len(eligible) > LIMIT:
        # A history needs the whole span: the newest work plus earlier stages evenly.
        # Up to ten git-history chunks are always kept, spread over the whole log.
        log = sorted((i for i in git if i in eligible and i not in explicit_ids), key=lambda i: dated.get(i, ''))
        if len(log) > 10:
            log = [log[round(k * (len(log) - 1) / 9)] for k in range(10)]
        chosen = list(dict.fromkeys([*(i for i in eligible if i in explicit_ids), *log]))[:LIMIT]
        rest = sorted((i for i in eligible if i not in chosen), key=lambda i: dated.get(i, ''))
        newest = rest[-12:] if len(chosen) < 24 else []
        earlier = rest[:len(rest) - len(newest)]
        room = LIMIT - len(chosen) - len(newest)
        step = max(1, len(earlier) / room) if room > 0 else 0
        spread = [earlier[int(k * step)] for k in range(room) if int(k * step) < len(earlier)] if room > 0 else []
        selected = list(dict.fromkeys(chosen + spread + newest))[:LIMIT]
    items, omitted_versions, truncated = [], 0, 0
    # Share the character allowance across sources rather than privileging the
    # first long transcript. Keep up to three historical revisions per source.
    remaining = 64000
    for index, ident in enumerate(selected):
        source = store._get(db, ITEM, ident)
        versions = source.get('versions', [])
        available = [(n + 1, v) for n, v in enumerate(versions)
                     if v.get('snapshot_available', True) and isinstance(v.get('text'), str) and v['text'].strip()
                     and permitted(store, {**source, **v}, config)]
        # Preserve the earliest retained origin as well as recent changes.
        retained = available if len(available) <= 3 else [available[0], *available[-2:]]
        omitted_versions += len(versions) - len(retained)
        # Commit logs are dense, dated lines: keep each chunk whole (they are short).
        allowance = 2400 if source.get('kind') == 'repository_history' else remaining // max(1, len(selected) - index)
        for version, snapshot in retained:
            origin, origin_omitted, origin_hash = helper._origin(snapshot.get('origin', source.get('origin', {})))
            text = snapshot['text'][:allowance // max(1, len(retained))]
            if not text:
                continue
            remaining -= len(text)
            shortened = len(text) < len(snapshot['text'])
            truncated += int(shortened)
            cite = ident + '@' + str(version) + ':' + _hash(snapshot['text'])[:12]
            items.append({'id': cite, 'item_id': ident, 'version': version,
                          'source_revision': snapshot.get('revision', source.get('revision')),
                          'title': str(source.get('title', ''))[:240], 'text': text,
                          'url': source.get('url'), 'kind': source.get('kind'),
                          'source_date': origin.get('source_timestamp'),
                          'captured_at': snapshot.get('captured') or snapshot.get('at'),
                          'hash': snapshot.get('hash') or _hash(snapshot['text']),
                          'excerpt_hash': _hash(text), 'truncated': shortened,
                          'origin': origin, 'origin_metadata_omitted': origin_omitted,
                          'origin_hash': origin_hash, 'corroboration_group': conversation_group(
                              {**source, 'origin': snapshot.get('origin', source.get('origin', {})),
                               'hash': snapshot.get('hash') or _hash(snapshot['text'])})})
    graph_snapshot = {
        'clusters': [{**{k: clusters[i].get(k) for k in ('id', 'title', 'summary', 'parent_id', 'created', 'updated')},
                      **({'page': str(clusters[i]['page'])[:2500]} if clusters[i].get('page') else {})}
                     for i in sorted(scope)[:100]],
        'links': [{k: link.get(k) for k in ('id', 'from_id', 'to_id', 'type', 'score', 'created', 'updated', 'history')}
                  for link in graph['links'] if link.get('from_id') in scope or link.get('to_id') in scope][:100]}
    groups = {i['corroboration_group'] for i in items}
    coverage = {'eligible_items': len(eligible), 'selected_items': len(selected), 'source_versions': len(items),
                'omitted_items': len(eligible) - len(selected), 'omitted_versions': omitted_versions,
                'truncated_versions': truncated, 'provenance_groups': len(groups),
                'graph_clusters': len(scope), 'omitted_graph_clusters': max(0, len(scope) - 100),
                'gaps': [
                    'Only already captured, permitted readable evidence is used; no fresh original or cloud-history search is implied.',
                    'Codex and Devin work is included only after selected conversation excerpts are saved. This is not direct client-memory retrieval; active sessions and unexported work may be missing.',
                    'Capture timestamps do not establish when an event occurred. Unknown event dates remain unknown.',
                    'Current graph structure does not prove a historical split or merge. Such claims require dated evidence.',
                    'Conversation copies and their derived memories are not independent corroboration; provenance groups may remain incomplete.',
                    'Relevant retained history may be retrieved beyond current topic membership; inclusion is a candidate relevance judgment, not proof of a historical event.',
                    'Outcome stages describe what sources report; this generation performs no new implementation or independent verification.']}
    if not items:
        coverage['gaps'].append('No readable evidence selected; a supported lifecycle cannot yet be generated.')
    if coverage['omitted_items'] or omitted_versions or truncated:
        coverage['gaps'].append('The evidence packet is bounded; omitted items, versions and text have not been assessed.')
    signatures = {i: {k: graph['items'][i].get(k) for k in ('fingerprint', 'hash', 'revision', 'status', 'allowed')}
                  for i in eligible}
    packet = {'target': target, 'items': items, 'graph_snapshot': graph_snapshot, 'coverage': coverage}
    if len(json.dumps(packet, ensure_ascii=False)) > 220000:
        raise ValueError('Lifecycle provenance exceeds its bounded packet; narrow the selected evidence')
    return packet, _hash({'target': target, 'items': signatures, 'graph': graph_snapshot})
