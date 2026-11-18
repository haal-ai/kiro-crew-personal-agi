"""Explicit bounded topic grouping; original records and knowledge stay owned.

Preview pins account-local records. Apply and undo serialize validation and all
writes in Store.db; neither operation launches a model or approves knowledge.
"""
import copy
import hashlib
import json

from .store import now, uid


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class TopicGroups:
    def __init__(self, store):
        self.store = store

    @staticmethod
    def _rationale(data):
        value = data.get('rationale')
        if not isinstance(value, str) or not value.strip() or len(value) > 4000:
            raise ValueError('Explicit grouping review needs a rationale of 1–4000 characters')
        return value.strip()

    def _build(self, db, ids, title, purpose, mode):
        topics = [self.store._get(db, 'subject', i) for i in ids]
        blockers, warnings, sources, references = [], [], {}, {}
        visibility = {v['id']: v for v in self.store._list(db, 'maintenance-visibility')}
        if len({(t.get('scope', 'personal'), t.get('project', '')) for t in topics}) != 1:
            blockers.append('Selected topics must have the same scope and project; choose compatible topics explicitly')
        for topic in topics:
            if topic.get('merged_into'):
                blockers.append(topic['title'] + ': already grouped into another topic; undo that merge first')
            if visibility.get('subject:' + topic['id'], {}).get('archived'):
                blockers.append(topic['title'] + ': archived; restore it before grouping')
            for source_id in topic['sources']:
                source = self.store._get(db, 'source', source_id)
                revision = source['versions'][-1]
                if source_id not in sources:
                    available = not source['withdrawn'] and revision.get('snapshot_available', True)
                    current = available and self.store.citation_current(db, source, {'id': source_id, 'version': revision['version']})
                    sources[source_id] = {'id': source_id, 'title': source['title'], 'version': revision['version'],
                        'hash': revision['hash'], 'fingerprint': fingerprint(source), 'withdrawn': source['withdrawn'],
                        'included': bool(current), 'characters': len(revision['text']), 'topic_ids': []}
                    if hashlib.sha256(revision['text'].encode()).hexdigest() != revision['hash']:
                        blockers.append(source['title'] + ': stored evidence digest mismatch')
                    if not current:
                        warnings.append(source['title'] + ': withdrawn or unavailable evidence excluded; original retained')
                sources[source_id]['topic_ids'].append(topic['id'])
            for reference in topic.get('references', []):
                key = reference['key']
                if key in references and references[key]['reference'].get('url') != reference.get('url'):
                    blockers.append('Reference identity collision: ' + key + ' has different original URLs')
                if key not in references:
                    references[key] = {'reference': copy.deepcopy(reference), 'origins': []}
                references[key]['origins'].append({'subject_id': topic['id'], 'reference': copy.deepcopy(reference)})
        active = [s for s in sources.values() if s['included']]
        characters = sum(s['characters'] for s in active)
        if len(active) > 20:
            blockers.append('Choose topics with at most 20 active sources total')
        if len(references) > 100:
            blockers.append('Combined topic exceeds the existing 100 reference-link limit')
        if mode == 'consolidate' and not active:
            blockers.append('Consolidation needs at least one active readable source')
        if characters > 100000:
            if mode == 'consolidate':
                blockers.append('Selected source text exceeds the 100000-character consolidation budget')
            else:
                warnings.append('Combined topic exceeds one consolidation run budget; select smaller evidence before running a model')
        warnings.append('Existing topic knowledge and run histories remain under their original topics; new knowledge requires a fresh explicit review')
        return {'mode': mode, 'subject_ids': ids, 'title': title, 'purpose': purpose,
                'topics': [{'id': t['id'], 'title': t['title'], 'scope': t.get('scope', 'personal'),
                            'project': t.get('project', ''), 'source_count': len(t['sources']),
                            'reference_count': len(t.get('references', [])), 'fingerprint': fingerprint(t)} for t in topics],
                'sources': list(sources.values()), 'references': list(references.values()),
                'counts': {'sources': len(active), 'references': len(references), 'topics': len(topics)},
                'warnings': list(dict.fromkeys(warnings)), 'characters': characters,
                'can_apply': not blockers, 'blockers': list(dict.fromkeys(blockers))}

    def preview(self, data):
        if set(data) - {'subject_ids', 'title', 'purpose', 'mode'}:
            raise ValueError('Preview accepts selected topic IDs, title, purpose and mode only')
        ids, mode = data.get('subject_ids'), data.get('mode')
        if (not isinstance(ids, list) or not 2 <= len(ids) <= 5
                or any(not isinstance(i, str) or not i or len(i) > 200 for i in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError('Choose 2–5 distinct existing topics')
        if mode not in ('consolidate', 'merge'):
            raise ValueError('Choose consolidate or merge')
        title, purpose = data.get('title'), data.get('purpose', '')
        if not isinstance(title, str) or not title.strip() or len(title) > 200:
            raise ValueError('Combined topic title needs 1–200 characters')
        if not isinstance(purpose, str) or len(purpose) > 4000:
            raise ValueError('Combined topic purpose must be at most 4000 characters')
        with self.store.db() as db:
            preview = {'id': uid(), 'created': now(), **self._build(db, ids, title.strip(), purpose, mode)}
            return self.store._put(db, 'topic-group-preview', preview)

    def apply(self, data):
        if set(data) - {'preview_id', 'rationale'}:
            raise ValueError('Apply accepts only the reviewed preview and rationale')
        rationale = self._rationale(data)
        with self.store.db() as db:
            preview = self.store._get(db, 'topic-group-preview', data['preview_id'])
            existing = next((g for g in self.store._list(db, 'topic-group') if g['preview_id'] == preview['id']), None)
            if existing:
                return {'topic': self.store._get(db, 'subject', existing['topic_id']), 'group': existing}
            current = self._build(db, preview['subject_ids'], preview['title'], preview['purpose'], preview['mode'])
            # Full subject/source fingerprints plus current availability checks:
            # no revision, link change, scope change or archive can slip through.
            if not current['can_apply']:
                raise ValueError('; '.join(current['blockers']))
            for key in ('topics', 'sources', 'references'):
                if current[key] != preview[key]:
                    raise ValueError('Selected topics or evidence changed; preview the exact grouping again')
            if not preview['can_apply']:
                raise ValueError('This preview is blocked; create a new reviewed preview')
            stamp, group_id, topic_id = now(), uid(), uid()
            parents = [self.store._get(db, 'subject', i) for i in preview['subject_ids']]
            topic = {'id': topic_id, 'title': preview['title'], 'purpose': preview['purpose'],
                     'sources': [s['id'] for s in preview['sources'] if s['included']],
                     'references': [copy.deepcopy(r['reference']) for r in preview['references']],
                     'scope': parents[0].get('scope', 'personal'), 'project': parents[0].get('project', ''),
                     'review_date': '', 'private': True, 'created': stamp, 'updated': stamp,
                     'parent_topic_ids': list(preview['subject_ids']), 'group_id': group_id,
                     'topic_group': {'id': group_id, 'mode': preview['mode'], 'status': 'applied', 'can_undo': preview['mode'] == 'merge'}}
            group = {'id': group_id, 'preview_id': preview['id'], 'mode': preview['mode'], 'topic_id': topic_id,
                     'subject_ids': list(preview['subject_ids']), 'status': 'applied', 'created': stamp,
                     'parent_ids': list(preview['subject_ids']), 'can_undo': preview['mode'] == 'merge',
                     'rationale': rationale, 'topics': copy.deepcopy(preview['topics']),
                     'sources': copy.deepcopy(preview['sources']), 'references': copy.deepcopy(preview['references']),
                     'warnings': copy.deepcopy(preview['warnings'])}
            self.store._put(db, 'subject', topic)
            if preview['mode'] == 'merge':
                for parent in parents:
                    parent.update(merged_into=topic_id, merged_group_id=group_id)
                    # Preserve content/update timestamp: this is a display
                    # grouping marker, not a source or topic-context revision.
                    self.store._put(db, 'subject', parent)
            self.store._put(db, 'topic-group', group)
            return {'topic': topic, 'group': group}

    def undo(self, data):
        if set(data) - {'group_id', 'rationale'}:
            raise ValueError('Undo accepts only a grouping ID and rationale')
        rationale = self._rationale(data)
        with self.store.db() as db:
            group = self.store._get(db, 'topic-group', data['group_id'])
            if group['mode'] != 'merge':
                raise ValueError('Only merged parent visibility needs Undo; consolidated parent topics were preserved')
            if group['status'] == 'undone':
                return {'topic': self.store._get(db, 'subject', group['topic_id']), 'group': group}
            combined = self.store._get(db, 'subject', group['topic_id'])
            if combined.get('merged_into'):
                raise ValueError('Combined topic was regrouped; undo that later grouping first')
            parents = [self.store._get(db, 'subject', i) for i in group['subject_ids']]
            if any(p.get('merged_into') != group['topic_id'] or p.get('merged_group_id') != group['id'] for p in parents):
                raise ValueError('A parent was regrouped; Undo would conflict with another grouping')
            for parent in parents:
                parent.pop('merged_into')
                parent.pop('merged_group_id')
                self.store._put(db, 'subject', parent)
            group.update(status='undone', can_undo=False, undone=now(), undo_rationale=rationale)
            self.store._put(db, 'topic-group', group)
            topic = self.store._get(db, 'subject', group['topic_id'])
            topic['topic_group'] = {'id': group['id'], 'mode': group['mode'], 'status': 'undone', 'can_undo': False}
            self.store._put(db, 'subject', topic)
            return {'topic': topic, 'group': group}
