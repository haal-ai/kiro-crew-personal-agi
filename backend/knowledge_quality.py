"""Local content triage and navigation. Never discard source or history records.

Rules are deliberately conservative: ambiguous content stays available. This
index is preparation, not AI understanding or independent factual verification.
"""
import hashlib
import json
import re
from collections import Counter
from .store import now, uid

VERSION = 1
STOP = {'the','and','with','from','this','that','for','are','was','were','has','have',
        'its','into','how','what','when','use','using','knowledge','source','sources',
        'shared','memory','project','app','application','topic','work','personal'}


def tokens(text):
    return set(re.findall(r'[\w-]{3,}', str(text).casefold())) - STOP


def body(item):
    versions = item.get('versions') or []
    return str(versions[-1].get('text', '') if versions else item.get('text', item.get('excerpt', '')))


def assess(item):
    text = body(item).strip()
    kind = item.get('kind')
    role, reason, organize = 'knowledge', 'Readable content; meaning and truth remain unverified', True
    semantic=item.get('semantic_disposition') or {}
    if semantic.get('fingerprint')==item.get('fingerprint') and semantic.get('role') in ('history','preference','incidental','uncertain'):
        return {'policy_version':VERSION,'role':semantic['role'],'organize':False,
                'reason':semantic['reason'],'lifecycle_available':True,'source_fingerprint':item.get('fingerprint'),'ai_reviewed':True}
    if not text:
        role, reason, organize = 'repair', 'No readable captured content', False
    elif kind == 'artifact' and len(text) < 500 and (
            'no snapshots available' in text.casefold() or
            ('narrate' in text.casefold() and re.search(r'\b(?:prev|next|voice|auto)\b', text, re.I))):
        role, reason, organize = 'repair', 'Empty progress screen or slide-player controls; recover original content', False
    elif kind == 'session':
        user = re.findall(r'\[user\]\s*(.*?)(?=\n\s*\[(?:assistant|user)\]|\Z)', text, re.S)
        greetings = r'(?:hi|hello\w*|hey|bonjour|salut|thanks|thank you|who are you\s*\??|(?:dit|dis) bonjour [\w\s]+)[.!?\s]*'
        if len(text)<600 and not item.get('origin',{}).get('truncated') and user and all(re.fullmatch(greetings, u.strip(), re.I) for u in user) and not re.search(r'\b(?:because|learned|discovered|verified|implemented|tested|decision|requirement)\b',text,re.I):
            role, reason, organize = 'incidental', 'Greeting or identity-only captured exchange', False
    elif kind == 'memory':
        try:
            saved = json.loads(text)
        except (ValueError, TypeError):
            saved = {}
        if isinstance(saved, dict) and saved.get('category') == 'preference':
            role, reason, organize = 'preference', 'Retained personalization; does not need its own topic', False
        elif isinstance(saved, dict) and saved.get('category') == 'knowledge':
            role, reason = 'knowledge', 'Retained learned guidance; not independently verified'
        elif re.search(r'\b(?:failed|fixed|learned|because|discovered|found|decid|verified|resolved|trade.?off|root cause|requested|intent|propos|implemented|tested|rejected)\w*', text, re.I):
            role, reason = 'knowledge_and_history', 'Contains a reported decision, finding, attempt or outcome; preserve chronology'
        elif len(text) < 650 and re.search(r'\b(?:queued|dispatched|started|scheduled|running|checkpoint|awaiting|in progress)\b', text, re.I):
            role, reason = 'history', 'Progress event; AI must assess any knowledge and retain chronology'
    return {'policy_version': VERSION, 'role': role, 'organize': organize,
            'reason': reason, 'lifecycle_available': role != 'repair',
            'source_fingerprint': item.get('fingerprint')}


def overview(items, clusters):
    current = [i for i in items if i.get('status') != 'archived']
    roles = Counter(assess(i)['role'] for i in current)
    return {'policy_version': VERSION, 'captured': len(current), 'roles': dict(roles),
            'semantic_candidates': sum(assess(i)['organize'] for i in current),
            'repair': roles['repair'], 'history_retained': roles['history'],
            'preferences': roles['preference'],
            'small_topics': sum(len(c.get('item_ids', [])) <= 2 for c in clusters if c.get('status') != 'archived')}


def eligible(item):
    return item.get('status') != 'archived' and assess(item)['organize']


def relevant_clusters(clusters, batch, max_characters=6000):
    """Rank the entire catalogue before bounding the prompt; include parents."""
    terms = tokens(' '.join(i.get('title', '') + ' ' + body(i)[:1000] for i in batch))
    ids = {i['id'] for i in batch}
    live = [c for c in clusters if c.get('status') != 'archived']
    by_key = {c['key']: c for c in live}
    def score(c):
        return (1000 if ids.intersection(c.get('item_ids', [])) else 0) + 5 * len(terms & tokens(c.get('title', ''))) + len(terms & tokens(c.get('summary', '')))
    ordered = sorted(live, key=lambda c: (-score(c), c['key']))
    result, seen, used = [], set(), 2
    for c in ordered:
        candidates = [by_key[c['parent_key']], c] if c.get('parent_key') in by_key else [c]
        rows = [{k: value.get(k) for k in ('key','title','parent_key','summary')} for value in candidates if value['key'] not in seen]
        for row in rows:
            row['summary'] = str(row.get('summary') or '')[:180]
        size = len(json.dumps(rows, ensure_ascii=False))
        if used + size > max_characters:
            continue
        result.extend(rows); seen.update(r['key'] for r in rows); used += size
    return result


class KnowledgePreparation:
    def __init__(self, store): self.store = store

    def prepare(self, archive=False):
        from .brain import Brain
        brain = Brain(self.store)
        with self.store.db() as db:
            items = [i for i in self.store._list(db, 'brain-item') if brain._source_allowed(i, brain._config(db))]
            clusters = self.store._list(db, 'brain-cluster')
            if archive:
                useless=[i for i in items if i.get('status')!='archived' and
                         (assess(i)['role']=='incidental' or
                          (i.get('kind')=='artifact' and len(body(i))<500 and not i.get('origin',{}).get('truncated') and 'no snapshots available' in body(i).casefold()))]
                if useless:
                    brain._archive_items(db,useless,'Greeting-only exchange or explicitly empty progress capture; recoverable quality archive')
                    items=[i for i in self.store._list(db,'brain-item') if brain._source_allowed(i,brain._config(db))]
            digest = hashlib.sha256(json.dumps(sorted((i['id'], i.get('fingerprint')) for i in items)).encode()).hexdigest()
            old = brain._setting(db, 'knowledge-preparation', {})
            summary = overview(items, clusters)
            if old.get('digest') == digest and old.get('policy_version') == VERSION:
                return {**old, **summary}
            value = {**summary,'id':uid(),'prepared_at':now(),'digest':digest,
                     'ai_calls':0,'semantically_complete':False,
                     'note':'Content triage complete. Semantic AI initialization remains required; original records and prior analyses remain unchanged.'}
            self.store._put(db, 'knowledge-preparation', value)
            brain._save(db, 'knowledge-preparation', value)
            return value


def coherent_candidates(candidates, clusters):
    """Retrieval only. The LLM establishes semantic groups, never these scores."""
    ids={i['id'] for i in candidates}
    pending=[c for c in clusters if c.get('status')!='archived' and ids.intersection(c.get('item_ids',[]))]
    if pending:
        focus=max(pending,key=lambda c:len(ids.intersection(c.get('item_ids',[]))))
        terms=tokens(focus.get('title','')+' '+focus.get('summary',''))
        members=set(focus.get('item_ids',[]))
    elif candidates:
        terms=tokens(candidates[0].get('title','')+' '+body(candidates[0])[:500]);members={candidates[0]['id']}
    else:return candidates
    return sorted(candidates,key=lambda i: (i['id'] not in members, -len(terms & tokens(i.get('title','')+' '+body(i)[:1000]))))
