"""Explicit user review of app-owned relation proposals; native originals untouched."""
from .store import now, uid


def review_relation(store, id, action, rationale=''):
    if action not in ('accept', 'dismiss', 'later'): raise ValueError('Choose accept, dismiss or later')
    if not isinstance(rationale, str) or len(rationale) > 4000: raise ValueError('Rationale must be bounded text')
    with store.db() as db:
        relation = store._get(db, 'relation', id)
        row = db.execute("SELECT body FROM records WHERE kind='maintenance-visibility' AND id=?", ('relation:' + id,)).fetchone()
        if row:
            import json
            if json.loads(row[0]).get('archived'): raise ValueError('Restore the archived relation before reviewing it')
        a = store._get(db, 'subject', relation['from'])
        b = store._get(db, 'subject', relation['to'])
        if not relation.get('citations'): raise ValueError('Current cited evidence required for relation review')
        for ref in relation['citations']:
            if ref['id'] not in a['sources'] + b['sources']: raise ValueError('Relation citation no longer belongs to selected subjects')
            source = store._get(db, 'source', ref['id'])
            if not store.citation_current(db,source,ref): raise ValueError('Relation evidence changed; refresh before reviewing')
        previous = relation['state']
        state = {'accept': 'accepted', 'dismiss': 'dismissed', 'later': 'proposed'}[action]
        event = {'id': uid(), 'relation_id': id, 'action': action, 'prior_state': previous,
                 'state': state, 'at': now(), 'rationale': rationale,
                 'citations': relation['citations']}
        store._put(db, 'relation-review', event)
        relation.setdefault('review_history', []).append(event)
        relation.update(state=state, updated=event['at'])
        return store._put(db, 'relation', relation)
