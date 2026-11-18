"""Immutable, account-scoped lifecycle histories and evidence revisions."""
import copy
from datetime import date, datetime
import json

from .brain import ITEM
from .lifecycle_evidence import applications, freeze
from .problem_analysis import ProblemAnalysis, _hash, _identifier, _text
from .store import now, uid

HISTORY = 'lifecycle-history'
PLAN = 'lifecycle-plan'
RUN = 'lifecycle-run'
REVISION = 'lifecycle-revision'
STAGES = ('requested', 'attempted', 'implemented', 'installed', 'tested', 'live_verified', 'user_accepted', 'unknown')
ACTIVE = ('ready', 'drafting', 'reviewing')
STATES = (*ACTIVE, 'completed', 'failed', 'stopped', 'paused_budget', 'interrupted', 'needs_refresh')
SECTIONS = ('original_intent', 'milestones', 'decisions', 'issues', 'knowledge_changes', 'contradictions')


def _event_date(value):
    if value is None:
        return None
    value = _text(value, 'Event date', 100, required=True)
    try:
        if len(value) == 10:
            date.fromisoformat(value)
        else:
            stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
            if stamp.tzinfo is None:
                raise ValueError('Timezone required')
    except ValueError as exc:
        raise ValueError('Use an ISO event date or null when unknown') from exc
    return value


def section_changes(previous, current):
    changes = []
    for section in SECTIONS:
        old = {str(row.get('title') or row.get('text')): row for row in previous.get(section, [])}
        new = {str(row.get('title') or row.get('text')): row for row in current.get(section, [])}
        if old == new:
            continue
        added, removed = sorted(new.keys() - old.keys()), sorted(old.keys() - new.keys())
        changed = sorted(key for key in old.keys() & new.keys() if old[key] != new[key])
        changes.append({'section': section, 'before_count': len(previous.get(section, [])),
                        'after_count': len(current.get(section, [])), 'added': added[:32],
                        'removed': removed[:32], 'changed': changed[:32],
                        'omitted_titles': max(0, len(added) - 32) + max(0, len(removed) - 32) + max(0, len(changed) - 32)})
    return changes


class LifecycleHistory:
    def __init__(self, store):
        self.store = store

    def targets(self):
        with self.store.read() as db:
            helper = ProblemAnalysis(self.store)
            graph = helper._graph(db)
            return {'applications': applications(graph, self.store, db),
                    'clusters': [{'id': c['id'], 'title': c['title'], 'parent_id': c.get('parent_id'),
                                  'type': 'subcluster' if c.get('parent_id') else 'cluster'}
                                 for c in graph['clusters'].values() if helper._live(c)][:500],
                    'limits': ['Application suggestions come from captured provenance; name an application to search saved titles.']}

    def prepare(self, data):
        allowed = {'action', 'target_type', 'target_id', 'title', 'history_id', 'evidence_ids'}
        if not isinstance(data, dict) or set(data) - allowed:
            raise ValueError('Unknown lifecycle preparation field')
        kind = data.get('target_type')
        if kind not in ('application', 'cluster', 'subcluster'):
            raise ValueError('Choose application, cluster or subcluster')
        target = {'type': kind, 'id': _identifier(data.get('target_id'), 'Lifecycle target'),
                  'title': _text(data.get('title') or data.get('target_id'), 'Lifecycle title', 240, required=True)}
        evidence = data.get('evidence_ids', [])
        if not isinstance(evidence, list) or len(evidence) > 72 or len(set(map(str, evidence))) != len(evidence):
            raise ValueError('Choose at most 72 distinct evidence IDs')
        evidence = [_identifier(i, 'Evidence item') for i in evidence]
        if kind == 'application':
            # The app's own commit log gives real dates for what changed.
            from .brain import Brain
            from .git_history import capture_history
            capture_history(self.store, Brain(self.store), target['id'])
        with self.store.db() as db:
            packet, baseline = freeze(self.store, db, target, evidence)
            packet['coverage']['gaps'].append('Compact synthesis: selected milestones and up to three issues fit each bounded AI turn; original evidence remains available and the report is not exhaustive.')
            target = packet['target']
            history_id = 'lh_' + _hash([kind, target['id']])[:24]
            if data.get('history_id') and data['history_id'] != history_id:
                raise ValueError('Updates must retain their original lifecycle target')
            row = db.execute('SELECT body FROM records WHERE kind=? AND id=?', (HISTORY, history_id)).fetchone()
            history = json.loads(row[0]) if row else {'id': history_id, 'target': target, 'created': now(), 'revision_ids': []}
            plan = {'id': 'lhp_' + uid(), 'history_id': history_id, 'target': target, 'created': now(),
                    'base_revision': len(history['revision_ids']), 'evidence_ids': evidence,
                    'packet': packet, 'packet_fingerprint': _hash(packet), 'baseline_fingerprint': baseline}
            self.store._put(db, HISTORY, history)
            return self.store._put(db, PLAN, plan)

    def get_plan(self, ident):
        with self.store.read() as db:
            return self.store._get(db, PLAN, _identifier(ident, 'Lifecycle plan'))

    def get_run(self, ident):
        with self.store.read() as db:
            return self.store._get(db, RUN, _identifier(ident, 'Lifecycle run'))

    def find_operation(self, operation_id, plan_id):
        operation_id = _identifier(operation_id, 'Lifecycle operation')
        with self.store.read() as db:
            ident = 'lhr_' + _hash(operation_id)[:24]
            row = db.execute('SELECT body FROM records WHERE kind=? AND id=?', (RUN, ident)).fetchone()
            run = json.loads(row[0]) if row else None
            if run and run['plan_id'] != plan_id:
                raise ValueError('Lifecycle operation is already bound to another plan')
            return run

    def _current(self, db, plan):
        try:
            _, baseline = freeze(self.store, db, plan['target'], plan['evidence_ids'])
            return baseline == plan['baseline_fingerprint']
        except ValueError:
            return False

    def begin(self, plan_id, operation_id):
        existing = self.find_operation(operation_id, plan_id)
        if existing:
            return {'run': existing, 'dispatch': False}
        with self.store.db() as db:
            plan = self.store._get(db, PLAN, _identifier(plan_id, 'Lifecycle plan'))
            history = self.store._get(db, HISTORY, plan['history_id'])
            if len(history['revision_ids']) != plan['base_revision'] or not self._current(db, plan):
                raise ValueError('Lifecycle evidence or revision changed; prepare an update')
            if not plan['packet']['items']:
                raise ValueError('Capture readable evidence before generating a lifecycle history')
            if any(r['status'] in ACTIVE for r in self.store._list(db, RUN)):
                raise ValueError('A lifecycle history is already running')
            run = {'id': 'lhr_' + _hash(operation_id)[:24], 'plan_id': plan_id, 'operation_id': operation_id,
                   'history_id': history['id'], 'status': 'ready', 'created': now(), 'updated': now(),
                   'phase': 'Preparing lifecycle history', 'error': None, 'draft': None, 'revision_id': None}
            self.store._put(db, RUN, run)
            return {'run': run, 'dispatch': True}

    def validate(self, report, packet):
        keys = {'summary', *SECTIONS, 'gaps', 'review_notes'}
        if not isinstance(report, dict) or set(report) != keys:
            raise ValueError('Lifecycle report must use the exact report schema')
        if len(json.dumps(report, ensure_ascii=False, allow_nan=False)) > 100000:
            raise ValueError('Lifecycle report exceeds 100000 characters')
        supplied = {i['id'] for i in packet['items']}
        def cites(value):
            if (not isinstance(value, list) or not value or len(value) > 72 or
                    any(not isinstance(v, str) for v in value) or len(set(value)) != len(value) or set(value) - supplied):
                raise ValueError('Every lifecycle claim must cite exact frozen source-version IDs')
            return value[:]
        def strings(value):
            if not isinstance(value, list) or len(value) > 24:
                raise ValueError('Expected at most 24 gap/review notes')
            return [_text(v, 'Lifecycle note', 2000, required=True) for v in value]
        def event(raw, change=False):
            fields = {'date', 'title', 'text', 'status', 'citations'} | ({'change_type'} if change else set())
            if not isinstance(raw, dict) or set(raw) != fields or raw.get('status') not in STAGES:
                raise ValueError('Lifecycle events require exact fields and a separate outcome stage')
            result = {'date': _event_date(raw['date']), 'title': _text(raw['title'], 'Event title', 240, required=True),
                      'text': _text(raw['text'], 'Event evidence', 6000, required=True), 'status': raw['status'],
                      'citations': cites(raw['citations'])}
            if change:
                if raw['change_type'] not in ('accumulated', 'changed', 'split', 'merged', 'connected'):
                    raise ValueError('Unknown evidenced knowledge change')
                result['change_type'] = raw['change_type']
            return result
        result = {'summary': _text(report['summary'], 'Lifecycle summary', 8000, required=True)}
        for key in ('original_intent', 'milestones', 'decisions', 'knowledge_changes'):
            rows = report[key]
            if not isinstance(rows, list) or len(rows) > 32:
                raise ValueError('Lifecycle section exceeds 32 events')
            result[key] = [event(v, key == 'knowledge_changes') for v in rows]
        issues = report['issues']
        if not isinstance(issues, list) or len(issues) > 24:
            raise ValueError('Lifecycle issues exceed 24 entries')
        result['issues'] = []
        for issue in issues:
            if not isinstance(issue, dict) or set(issue) != {'title', 'date', 'problem', 'attempts', 'outcomes', 'gaps', 'citations'}:
                raise ValueError('Lifecycle issues must distinguish attempts from outcomes')
            if any(not isinstance(issue[k], list) or len(issue[k]) > 12 for k in ('attempts', 'outcomes')):
                raise ValueError('Issue attempts/outcomes exceed their limits')
            result['issues'].append({'title': _text(issue['title'], 'Issue', 240, required=True),
                                    'date': _event_date(issue['date']), 'problem': _text(issue['problem'], 'Problem', 6000, required=True),
                                    'attempts': [event(v) for v in issue['attempts']], 'outcomes': [event(v) for v in issue['outcomes']],
                                    'gaps': strings(issue['gaps']), 'citations': cites(issue['citations'])})
        contradictions = report['contradictions']
        if not isinstance(contradictions, list) or len(contradictions) > 24:
            raise ValueError('Lifecycle contradictions exceed 24 entries')
        result['contradictions'] = []
        for row in contradictions:
            if not isinstance(row, dict) or set(row) != {'text', 'citations'}:
                raise ValueError('Contradictions require text and exact citations')
            result['contradictions'].append({'text': _text(row['text'], 'Contradiction', 4000, required=True),
                                             'citations': cites(row['citations'])})
        result.update(gaps=strings(report['gaps']), review_notes=strings(report['review_notes']))
        return result

    def set_draft(self, ident, report):
        with self.store.db() as db:
            run = self.store._get(db, RUN, ident)
            plan = self.store._get(db, PLAN, run['plan_id'])
            if run['status'] not in ACTIVE or _hash(plan['packet']) != plan['packet_fingerprint']:
                raise ValueError('Lifecycle run or frozen packet is no longer valid')
            run.update(draft=self.validate(report, plan['packet']), status='reviewing', updated=now())
            return self.store._put(db, RUN, run)

    def save_result(self, ident, report):
        with self.store.db() as db:
            run = self.store._get(db, RUN, ident)
            plan = self.store._get(db, PLAN, run['plan_id'])
            history = self.store._get(db, HISTORY, run['history_id'])
            if _hash(plan['packet']) != plan['packet_fingerprint']:
                raise ValueError('Frozen lifecycle evidence changed')
            validated = self.validate(report, plan['packet'])
            if run.get('revision_id'):
                revision = self.store._get(db, REVISION, run['revision_id'])
                if revision['report_digest'] != _hash(validated):
                    raise ValueError('Saved lifecycle revisions are immutable')
                return revision
            if run['status'] not in ACTIVE or not run.get('draft'):
                raise ValueError('A validated lifecycle draft is required before self-review')
            if len(history['revision_ids']) != plan['base_revision'] or not self._current(db, plan):
                raise ValueError('Lifecycle evidence or revision changed; prepare an update')
            previous = self.store._get(db, REVISION, history['revision_ids'][-1]) if history['revision_ids'] else None
            number = len(history['revision_ids']) + 1
            old = previous['report'] if previous else {}
            revision = {'id': history['id'] + '-v' + str(number), 'history_id': history['id'], 'number': number,
                        'created': now(), 'target': plan['target'], 'report': validated, 'report_digest': _hash(validated),
                        'packet': copy.deepcopy(plan['packet']), 'packet_digest': plan['packet_fingerprint'],
                        'baseline_fingerprint': plan['baseline_fingerprint'], 'evidence_ids': plan['evidence_ids'],
                        'previous_revision_id': previous['id'] if previous else None,
                        'changes': {'changed_sections': [key for key in ('summary', *SECTIONS, 'gaps') if old.get(key) != validated.get(key)],
                                    'section_deltas': section_changes(old, validated),
                                    'added_citations': sorted({i['id'] for i in plan['packet']['items']} - {i['id'] for i in previous['packet']['items']}) if previous else [i['id'] for i in plan['packet']['items']],
                                    'removed_citations': sorted({i['id'] for i in previous['packet']['items']} - {i['id'] for i in plan['packet']['items']}) if previous else []},
                        'assurance': 'AI self-review of frozen source assertions; no new independent verification or user acceptance.'}
            self.store._put(db, REVISION, revision)
            history['revision_ids'].append(revision['id'])
            history.update(updated=now(), target=plan['target'])
            self.store._put(db, HISTORY, history)
            run.update(status='completed', phase='Lifecycle history saved', revision_id=revision['id'], updated=now())
            self.store._put(db, RUN, run)
            return revision

    def update(self, ident, **patch):
        if set(patch) - {'status', 'phase', 'error', 'native_slot'} or patch.get('status') not in (*STATES, None):
            raise ValueError('Unknown lifecycle run update')
        with self.store.db() as db:
            run = self.store._get(db, RUN, ident)
            if run.get('revision_id'):
                raise ValueError('Completed lifecycle runs cannot be changed')
            run.update(copy.deepcopy(patch), updated=now())
            return self.store._put(db, RUN, run)

    def status(self, data=None):
        data = data or {}
        if set(data) - {'action', 'history_id', 'revision_id', 'run_id'}:
            raise ValueError('Unknown lifecycle status filter')
        with self.store.read() as db:
            histories = sorted(self.store._list(db, HISTORY), key=lambda h: h.get('updated', h['created']), reverse=True)
            runs = sorted(self.store._list(db, RUN), key=lambda r: r['created'], reverse=True)
            result = {'histories': histories, 'runs': [{k: v for k, v in r.items() if k != 'draft'} for r in runs[:30]]}
            if data.get('run_id'):
                result['run'] = self.store._get(db, RUN, _identifier(data['run_id'], 'Lifecycle run'))
            if data.get('history_id'):
                history = self.store._get(db, HISTORY, _identifier(data['history_id'], 'Lifecycle history'))
                result['history'] = history
                result['revisions'] = [{k: r[k] for k in ('id', 'number', 'created', 'report_digest', 'changes')}
                                       for r in [self.store._get(db, REVISION, i) for i in history['revision_ids']]]
                selected = data.get('revision_id') or (history['revision_ids'][-1] if history['revision_ids'] else None)
                if selected:
                    if selected not in history['revision_ids']:
                        raise ValueError('Revision does not belong to this lifecycle history')
                    revision = self.store._get(db, REVISION, selected)
                    result['revision'] = revision
                    result['evidence_current'] = self._current(db, {'target': revision['target'], 'evidence_ids': revision['evidence_ids'], 'baseline_fingerprint': revision['baseline_fingerprint']})
            elif data.get('revision_id'):
                raise ValueError('Choose the owning lifecycle history before a revision')
            return result

    def interrupt_runs(self):
        with self.store.db() as db:
            for run in self.store._list(db, RUN):
                if run['status'] in ACTIVE:
                    run.update(status='interrupted', phase='App restarted; prepare a new history after checking interrupted work', updated=now())
                    self.store._put(db, RUN, run)
