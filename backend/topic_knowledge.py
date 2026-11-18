"""Reviewed topic snapshots over existing Store sources and consolidate runs.

Drafts, versions and review events are separate records: reviewing a draft never
rewrites its evidence or a previously approved version. Store.db serializes the
version check and writes in the same transaction, including legacy run approval.
"""
import copy
import hashlib
import json
import re

from .store import now, uid


class TopicKnowledge:
    def __init__(self, store):
        self.store = store

    def _versions(self, db, subject_id):
        return sorted((v for v in self.store._list(db, 'topic-knowledge-version')
                       if v['subject_id'] == subject_id), key=lambda v: v['version'])

    @staticmethod
    def _base(data, expected):
        if type(data.get('base_version')) is not int or data['base_version'] != expected:
            raise ValueError('Knowledge version changed; refresh and review again')

    def _manifest(self, db, subject):
        sources = []
        for source_id in sorted(subject['sources']):
            source = self.store._get(db, 'source', source_id)
            revision = source['versions'][-1]
            sources.append({'id': source_id, 'version': revision['version'],
                            'hash': revision['hash'], 'title': source['title'],
                            'withdrawn': source['withdrawn']})
        return {'sources': sources,
                'references': sorted(copy.deepcopy(subject.get('references', [])), key=lambda r: r['key']),
                'topic': {k: subject.get(k, '') for k in ('title', 'purpose', 'scope', 'project')}}

    def _current_citations(self, db, refs):
        for ref in refs:
            source = self.store._get(db, 'source', ref['id'])
            if not self.store.citation_current(db, source, ref):
                raise ValueError('Source evidence changed or was withdrawn; run a fresh consolidation')
            revision = source['versions'][ref['version'] - 1]
            if hashlib.sha256(revision['text'].encode()).hexdigest() != revision['hash']:
                raise ValueError('Stored source evidence digest mismatch')

    def _run(self, db, subject, run_id):
        run = self.store._get(db, 'run', run_id)
        stages = run.get('workflow', {}).get('stages', [])
        outputs = run.get('outputs', [])
        if (run.get('subject_id') != subject['id'] or run.get('workflow', {}).get('id') != 'consolidate'
                or run.get('portable_import') or run.get('stale')
                or run.get('status') not in ('human_decision_pending', 'approved')
                or not stages or len(outputs) != len(stages)
                or stages[-1].get('kind') != 'reconcile'
                or any(o.get('stage') != s.get('kind') for o, s in zip(outputs, stages))):
            raise ValueError('Choose a completed, current consolidate run belonging to this topic')
        refs = run.get('sources', [])
        if not refs or any(c['id'] not in subject['sources'] for c in refs):
            raise ValueError('Run sources must still belong to this topic')
        self._current_citations(db, refs)
        final = outputs[-1]
        permitted = {(c['id'], c['version']) for c in refs}
        citations = final.get('citations', [])
        text = final.get('text', '')
        if (not isinstance(text, str) or not text.strip() or not citations
                or any((c.get('id'), c.get('version')) not in permitted for c in citations)
                or any((m[1], int(m[2])) not in permitted for m in re.finditer(r'\[S:([^@\]]+)@(\d+)\]', text))
                or not any(f"[S:{c['id']}@{c['version']}]" in text for c in citations)):
            raise ValueError('Completed run has invalid source citations')
        return run

    def _documents(self, db, subject, run):
        selected = {c['id']: c['version'] for c in run['sources']}
        cited = {c['id'] for c in run['outputs'][-1]['citations']}
        documents = []
        read_references = set()
        for source_id in subject['sources']:
            source = self.store._get(db, 'source', source_id)
            version = selected.get(source_id, source['versions'][-1]['version'])
            revision = source['versions'][version - 1]
            if source_id in selected and revision.get('native_source_uri'):
                read_references.add(revision['native_source_uri'])
            # Keep original anchors and extraction limits. No file or linked
            # reference is opened here, and selected text is never a whole-file claim.
            documents.append({'id': source_id, 'source_id': source_id, 'version': version,
                              'title': source['title'], 'kind': source['kind'],
                              'selected': source_id in selected, 'cited': source_id in cited,
                              'assessment': 'selected_text_only' if source_id in selected else 'unassessed',
                              'action': 'retain' if source_id in selected else 'review-unread',
                              'reason': 'Captured text supplied; retain original.' if source_id in selected else 'Not supplied to this consolidation; review original.',
                              'evidence_level': revision.get('evidence_level', 'text_extracted'),
                              'original': {k: copy.deepcopy(v) for k, v in revision.items() if k != 'text'},
                              'coverage': 'Only the captured text was supplied; original file coverage is unassessed.'})
        for reference in subject.get('references', []):
            if reference['key'] in read_references:
                continue  # The captured-text entry above already carries its original anchor and limits.
            documents.append({'id': reference['key'], 'title': reference.get('title', ''),
                              'kind': reference.get('kind', 'reference'), 'selected': False, 'cited': False,
                              'assessment': 'unassessed', 'evidence_level': 'reference_only_content_not_read',
                              'action': 'review-unread', 'reason': 'Reference link only; review the original content.',
                              'original': copy.deepcopy(reference),
                              'coverage': 'Reference link only; content was not read or assessed.'})
        return documents

    def _reasons(self, db, subject, snapshot):
        reasons = []
        if snapshot['source_manifest'] != self._manifest(db, subject):
            reasons.append('Topic sources, source revisions, or reference links changed since this snapshot')
        run = self.store._get(db, 'run', snapshot['run_id'])
        try:
            # Inventory includes unselected and already withdrawn originals as
            # coverage gaps. Only the actual pinned run inputs support claims;
            # manifest equality above still catches later inventory changes.
            self._current_citations(db, run['sources'])
        except ValueError as exc:
            reasons.append(str(exc))
        if run.get('stale'):
            reasons.append(run.get('invalidated') or 'Originating consolidation needs refresh')
        return list(dict.fromkeys(reasons))

    def _status(self, db, subject):
        versions = self._versions(db, subject['id'])
        drafts = [p for p in self.store._list(db, 'topic-knowledge-proposal') if p['subject_id'] == subject['id']]
        reviews = {r['proposal_id']: r for r in self.store._list(db, 'topic-knowledge-review')
                   if r['subject_id'] == subject['id']}
        current = versions[-1] if versions else None
        reasons = self._reasons(db, subject, current) if current else []
        proposals = []
        for draft in drafts:
            review = reviews.get(draft['id'])
            stale_reasons = self._reasons(db, subject, draft)
            if draft['base_version'] != len(versions):
                stale_reasons.append('Knowledge version changed since this proposal')
            state = {'approve': 'approved', 'reject': 'rejected'}[review['action']] if review else 'proposed'
            proposals.append({**draft, 'state': state, 'status': state,
                              'review': review, 'needs_refresh': bool(stale_reasons), 'reasons': stale_reasons})
        return {'id': subject['id'], 'subject_id': subject['id'], 'title': subject['title'],
                'current_version': len(versions), 'current': current, 'proposals': proposals,
                'history': versions, 'needs_refresh': bool(reasons), 'reasons': reasons}

    def status(self, data):
        with self.store.db() as db:
            return self._status(db, self.store._get(db, 'subject', data['subject_id']))

    def summary(self, db, subject):
        """Library overview using its existing account-local transaction."""
        versions = self._versions(db, subject['id'])
        reviewed = {r['proposal_id'] for r in self.store._list(db, 'topic-knowledge-review')}
        return {'current_version': len(versions),
                'proposal_count': sum(p['subject_id'] == subject['id'] and p['id'] not in reviewed
                                      for p in self.store._list(db, 'topic-knowledge-proposal')),
                'needs_refresh': bool(versions and self._reasons(db, subject, versions[-1]))}

    def propose(self, data):
        if set(data) - {'subject_id', 'run_id', 'base_version'}:
            raise ValueError('Knowledge drafts accept only topic, completed run and base version; text is server-held')
        with self.store.db() as db:
            subject = self.store._get(db, 'subject', data['subject_id'])
            run = self._run(db, subject, data['run_id'])
            # Retry the same immutable draft even after its review/version advance.
            prior = next((p for p in self.store._list(db, 'topic-knowledge-proposal')
                          if p['subject_id'] == subject['id'] and p['run_id'] == data['run_id']
                          and type(data.get('base_version')) is int and p['base_version'] == data['base_version']), None)
            if prior:
                return self._status(db, subject)
            self._base(data, len(self._versions(db, subject['id'])))
            # Legacy runs do not pin topic references. Refuse to retroactively
            # attribute a changed topic to one; the next run pins the new context.
            if subject.get('updated', '') > run['created']:
                raise ValueError('Topic changed after this run started; run a fresh consolidation')
            final = run['outputs'][-1]
            documents = self._documents(db, subject, run)
            gaps = [{'kind': p['category'], 'text': p['text'], 'citations': copy.deepcopy(p['citations'])}
                    for p in self.store._list(db, 'proposal')
                    if p.get('run') == run['id'] and p.get('category') in ('question', 'conflict')
                    and p.get('state') != 'superseded']
            gaps.extend({'kind': 'coverage', 'text': d['title'] + ': ' + d['coverage'],
                         'document_id': d['id'], 'citations': []} for d in documents)
            draft = {'id': uid(), 'subject_id': subject['id'], 'run_id': run['id'],
                     'base_version': data['base_version'], 'text': final['text'],
                     'citations': copy.deepcopy(final['citations']), 'source_manifest': self._manifest(db, subject),
                     'documents': documents, 'gaps': gaps, 'created': now()}
            self.store._put(db, 'topic-knowledge-proposal', draft)
            return self._status(db, subject)

    def review(self, data):
        if set(data) - {'subject_id', 'proposal_id', 'action', 'base_version', 'rationale'}:
            raise ValueError('Knowledge review accepts only topic, proposal, action, base version and rationale')
        action, rationale = data.get('action'), data.get('rationale')
        if action not in ('approve', 'reject') or not isinstance(rationale, str) or not rationale.strip() or len(rationale) > 20000:
            raise ValueError('Explicit approve/reject review needs a rationale of 1–20000 characters')
        with self.store.db() as db:
            subject = self.store._get(db, 'subject', data['subject_id'])
            versions = self._versions(db, subject['id'])
            self._base(data, len(versions))
            draft = self.store._get(db, 'topic-knowledge-proposal', data['proposal_id'])
            if draft['subject_id'] != subject['id']:
                raise ValueError('Proposal belongs to another topic')
            if any(r['proposal_id'] == draft['id'] for r in self.store._list(db, 'topic-knowledge-review')):
                raise ValueError('Proposal was already reviewed')
            if draft['base_version'] != len(versions):
                raise ValueError('Proposal base version changed; propose a fresh draft')
            reviewed = now()
            if action == 'approve':
                run = self._run(db, subject, draft['run_id'])
                reasons = self._reasons(db, subject, draft)
                if reasons:
                    raise ValueError('; '.join(reasons))
                final = run['outputs'][-1]
                if final['text'] != draft['text'] or final['citations'] != draft['citations']:
                    raise ValueError('Originating output changed; propose a fresh draft')
                version = {**copy.deepcopy(draft), 'id': subject['id'] + ':' + str(len(versions) + 1),
                           'proposal_id': draft['id'], 'version': len(versions) + 1,
                           'reviewed': reviewed, 'rationale': rationale.strip()}
                self.store._put(db, 'topic-knowledge-version', version)
                # Same Store.decision semantics, inside this version transaction.
                run.update(decision='approved', status='approved', decision_rationale=rationale.strip(), decided=reviewed)
                self.store._put(db, 'run', run)
                for proposal in self.store._list(db, 'proposal'):
                    if proposal.get('run') == run['id'] and proposal.get('state') != 'superseded':
                        proposal.update(state='approved', updated=reviewed, decision_rationale=rationale.strip())
                        self.store._put(db, 'proposal', proposal)
            self.store._put(db, 'topic-knowledge-review', {'id': uid(), 'subject_id': subject['id'],
                            'proposal_id': draft['id'], 'action': action, 'base_version': data['base_version'],
                            'reviewed': reviewed, 'rationale': rationale.strip()})
            return self._status(db, subject)
