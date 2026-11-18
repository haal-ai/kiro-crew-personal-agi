"""Proposed problem analyses grounded in immutable, bounded saved evidence.

This domain performs no inference, network access, source capture or host-memory
writes. Selection, drafting and AI self-review use the same frozen packet. Source
assertions and proposed solutions never become verified truth through this API.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import hashlib
import json
import math
import re

from .brain import Brain, CLUSTER, ITEM, LINK
from .store import uid

PLAN = 'brain-problem-plan'
RUN = 'brain-problem-analysis'
STATUSES = frozenset(('ready', 'selecting', 'drafting', 'reviewing', 'completed', 'failed',
                      'stopped', 'paused_budget', 'interrupted', 'needs_refresh'))
ACTIVE = frozenset(('ready', 'selecting', 'drafting', 'reviewing'))
STALE = 'Knowledge changed; prepare a fresh problem analysis.'
HYPOTHESIS_GAP = ('No saved evidence selected; this analysis contains hypotheses, not a claim '
                  'that the knowledge base has no information.')
REVIEW_LABEL = 'AI self-review of the same frozen evidence; not independent verification.'
REPORT_KEYS = frozenset(('problem_summary', 'assessment', 'assumptions', 'options', 'recommendation',
                         'plan', 'risks', 'gaps', 'questions', 'review_notes'))
STOP_WORDS = frozenset(('the', 'and', 'for', 'with', 'that', 'this', 'what', 'how', 'our', 'are',
                        'can', 'should', 'would', 'from', 'have', 'has', 'into', 'about', 'then', 'than'))


class StaleProblemAnalysis(ValueError):
    pass


def _hash(value):
    raw = value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _text(value, name, limit, *, required=False):
    if not isinstance(value, str) or len(value) > limit or '\0' in value:
        raise ValueError(f'{name} must be text of at most {limit} characters')
    value = value.strip()
    if required and not value:
        raise ValueError(name + ' is required')
    return value


def _identifier(value, name):
    value = _text(value, name, 200, required=True)
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(name + ' must be a plain identifier')
    return value


def _timestamp(value, name):
    value = _text(value, name, 100, required=True)
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if stamp.tzinfo is None:
            raise ValueError('Timezone required')
    except (ValueError, OverflowError) as exc:
        raise ValueError(name + ' must be a timestamp with timezone') from exc
    return value


class ProblemAnalysis:
    def __init__(self, store, clock=None):
        self.store = store
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _stamp(self):
        value = self.clock()
        if value.tzinfo is None:
            raise ValueError('Problem analysis clock must have a timezone')
        return value.astimezone(timezone.utc).isoformat()

    def _graph(self, db):
        fields = ('key', 'kind', 'status', 'fingerprint', 'hash', 'revision')
        columns = ','.join("json_extract(body,'$." + field + "') AS " + field for field in fields)
        rows = db.execute("SELECT id," + columns + ",json_extract(body,'$.origin.source_type') AS source_type,"
                          "length(trim(coalesce(json_extract(body,'$.versions[#-1].text'),''),char(9)||char(10)||char(13)||' ')) AS readable,"
                          "coalesce(json_extract(body,'$.versions[#-1].snapshot_available'),1) AS snapshot_available "
                          "FROM records WHERE kind=?", (ITEM,))
        items = {row['id']: dict(row) for row in rows}
        config = Brain(self.store)._config(db)
        for row in items.values():
            row['allowed'] = (row['status'] in ('active', 'stale') and row['readable'] > 0 and row['snapshot_available'] == 1
                              and not Brain._generated_session(row)
                              and (config['memories'] or row['source_type'] != 'native_memory'))
        return {'clusters': {c['id']: c for c in self.store._list(db, CLUSTER)},
                'links': self.store._list(db, LINK), 'items': items}

    @staticmethod
    def _live(cluster):
        return bool(cluster and cluster.get('status') != 'archived' and cluster.get('archived') is not True)

    def _cluster_guard(self, graph, ident):
        cluster = graph['clusters'].get(ident)
        if not self._live(cluster):
            return None
        return _hash({'cluster': {key: cluster.get(key) for key in ('id', 'key', 'title', 'summary', 'parent_id', 'status')},
                      'members': [{'id': item_id, **{key: graph['items'].get(item_id, {}).get(key)
                                   for key in ('fingerprint', 'hash', 'revision', 'status', 'allowed')}}
                                  for item_id in sorted(set(cluster.get('item_ids', [])))]})

    def _catalog(self, graph, problem, focus):
        terms = set(re.findall(r'\w{2,}', problem.casefold())) - STOP_WORDS
        def score(cluster):
            title = str(cluster.get('title', '')).casefold()
            summary = str(cluster.get('summary', '')).casefold()
            return sum((5 if term in title else 0) + (2 if term in summary else 0) for term in terms)
        ordered = sorted((c for c in graph['clusters'].values() if self._live(c)),
                         key=lambda c: (c['id'] != focus, -score(c), c['id']))
        rows = []
        for cluster in ordered[:100]:
            row = {'id': cluster['id'], 'title': str(cluster.get('title', ''))[:160],
                   'summary': str(cluster.get('summary', ''))[:240], 'parent_id': cluster.get('parent_id'),
                   'member_count': sum(bool(graph['items'].get(i, {}).get('allowed')) for i in set(cluster.get('item_ids', [])))}
            if len(json.dumps([*rows, row], ensure_ascii=False)) > 40000:
                break
            rows.append(row)
        guards = {row['id']: self._cluster_guard(graph, row['id']) for row in rows}
        return rows, _hash({'catalog': rows, 'guards': guards}), len(ordered) - len(rows)

    def _catalog_current(self, graph, plan):
        if plan.get('cluster_id') and not self._live(graph['clusters'].get(plan['cluster_id'])):
            return False
        _, fingerprint, _ = self._catalog(graph, plan['problem'], plan.get('cluster_id'))
        return fingerprint == plan['catalog_fingerprint']

    def prepare(self, data):
        if not isinstance(data, dict) or set(data) - {'action', 'problem', 'cluster_id'}:
            raise ValueError('Unknown problem analysis preparation field')
        if data.get('action', 'prepare') != 'prepare':
            raise ValueError('Wrong problem analysis preparation action')
        problem = _text(data.get('problem', ''), 'Problem', 8000, required=True)
        focus = data.get('cluster_id')
        if focus not in (None, ''):
            focus = _identifier(focus, 'Knowledge cluster')
        else:
            focus = None
        with self.store.db() as db:
            graph = self._graph(db)
            if focus and not self._live(graph['clusters'].get(focus)):
                raise ValueError('Choose an existing, unarchived knowledge cluster')
            catalog, fingerprint, omitted = self._catalog(graph, problem, focus)
            plan = {'id': 'bpp_' + uid(), 'problem': problem, 'cluster_id': focus, 'created': self._stamp(),
                    'catalog': catalog, 'catalog_fingerprint': fingerprint,
                    'coverage': {'catalog_clusters': len(catalog), 'omitted_catalog_clusters': omitted,
                                 'catalog_characters': len(json.dumps(catalog, ensure_ascii=False)),
                                 'gaps': ['The catalog is bounded; omitted clusters have not been assessed.'] if omitted else []}}
            self.store._put(db, PLAN, plan)
            return plan

    def get_plan(self, plan_id):
        with self.store.read() as db:
            return self.store._get(db, PLAN, _identifier(plan_id, 'Problem analysis plan'))

    def get_run(self, run_id):
        with self.store.read() as db:
            return self.store._get(db, RUN, _identifier(run_id, 'Problem analysis run'))

    read = get_run

    def find_operation(self, operation_id, plan_id):
        operation_id = _identifier(operation_id, 'Problem analysis operation')
        plan_id = _identifier(plan_id, 'Problem analysis plan')
        ident = 'bpa_' + _hash(operation_id)[:24]
        with self.store.read() as db:
            try:
                run = self.store._get(db, RUN, ident)
            except ValueError:
                return None
            if run['operation_id'] != operation_id or run['plan_id'] != plan_id:
                raise ValueError('Analysis operation is already bound to another plan')
            return run

    def begin(self, plan_id, operation_id):
        plan_id = _identifier(plan_id, 'Problem analysis plan')
        operation_id = _identifier(operation_id, 'Problem analysis operation')
        ident = 'bpa_' + _hash(operation_id)[:24]
        with self.store.db() as db:
            prior = next((r for r in self.store._list(db, RUN) if r['id'] == ident), None)
            if prior:
                if prior['operation_id'] != operation_id or prior['plan_id'] != plan_id:
                    raise ValueError('Analysis operation is already bound to another plan')
                return {'run': prior, 'dispatch': False}
            plan = self.store._get(db, PLAN, plan_id)
            if not self._catalog_current(self._graph(db), plan):
                raise StaleProblemAnalysis(STALE)
            if any(run.get('status') in ACTIVE for run in self.store._list(db, RUN)):
                raise ValueError('A problem analysis is already running')
            at = self._stamp()
            run = {'id': ident, 'plan_id': plan_id, 'operation_id': operation_id, 'problem': plan['problem'],
                   'cluster_id': plan['cluster_id'], 'created': at, 'updated': at, 'started_at': at, 'completed_at': None,
                   'status': 'ready', 'phase': 'Ready to select relevant saved knowledge', 'error': None,
                   'packet': None, 'citations': [], 'scope_cluster_ids': [], 'coverage': copy.deepcopy(plan['coverage']),
                   'scope_coverage': {}, 'draft': None, 'report': None, 'report_current': None, 'basis': None,
                   'decision': 'proposed', 'review_kind': 'ai_self_review', 'review_label': REVIEW_LABEL,
                   'truth_verified': False, 'human_approved': False}
            self.store._put(db, RUN, run)
            return {'run': run, 'dispatch': True}

    def _expand(self, graph, selected):
        clusters, items = graph['clusters'], graph['items']
        if any(not self._live(clusters.get(ident)) for ident in selected):
            raise StaleProblemAnalysis(STALE)
        core = selected[:]
        frontier = selected[:]
        for _ in range(2):
            children = sorted(c['id'] for c in clusters.values() if self._live(c)
                              and c.get('parent_id') in frontier and c['id'] not in core)
            core.extend(children)
            frontier = children
        scope = core[:12]
        links = []
        for link in graph['links']:
            score = link.get('score')
            a, b = link.get('from_id'), link.get('to_id')
            if (link.get('status') != 'active' or not isinstance(score, (float, int)) or isinstance(score, bool)
                    or not math.isfinite(score) or not .65 <= score <= 1
                    or not self._live(clusters.get(a)) or not self._live(clusters.get(b))
                    or not (a in core or b in core)):
                continue
            refs = link.get('evidence_hashes', {})
            if any(not items.get(i, {}).get('allowed') or items[i].get('fingerprint') != fp for i, fp in refs.items()):
                continue
            links.append(link)
        links.sort(key=lambda link: (-link['score'], link['id']))
        for link in links:
            for ident in (link['from_id'], link['to_id']):
                if ident not in scope and len(scope) < 12:
                    scope.append(ident)
        eligible = set(core)
        for link in links:
            eligible.update((link['from_id'], link['to_id']))
        scoped_links = [link for link in links if link['from_id'] in scope and link['to_id'] in scope]
        guard = _hash({'clusters': {ident: self._cluster_guard(graph, ident) for ident in scope},
                       'links': [{key: link.get(key) for key in ('id', 'from_id', 'to_id', 'score', 'type', 'reason', 'evidence_hashes')}
                                 for link in sorted(scoped_links, key=lambda x: x['id'])]})
        return scope, guard, max(0, len(eligible) - len(scope)), scoped_links

    @staticmethod
    def _origin(origin):
        if not isinstance(origin, dict):
            return {}, True, _hash(origin)
        preferred = ('source_type', 'evidence_level', 'media_type', 'memory_store', 'memory_kind', 'memory_derived',
                     'source_ref', 'derived_from', 'source_session', 'origin_session', 'app', 'source_app',
                     'native_id', 'memory_record_id', 'memory_revision', 'source_timestamp', 'source_hash',
                     'artifact_slug', 'artifact_version', 'registry_id', 'lineage', 'registry', 'native_source_uri')
        result = {}
        for key in dict.fromkeys((*preferred, *sorted(origin))):
            if key in origin and len(json.dumps({**result, key: origin[key]}, ensure_ascii=False, allow_nan=False)) <= 2000:
                result[key] = copy.deepcopy(origin[key])
        return result, len(result) != len(origin), _hash(origin)

    def _scope_current(self, graph, run):
        if not run.get('packet'):
            return False
        try:
            scope, fingerprint, _, _ = self._expand(graph, run['selection']['cluster_ids'])
            return scope == run['scope_cluster_ids'] and fingerprint == run['baseline_fingerprint']
        except StaleProblemAnalysis:
            return False

    @staticmethod
    def _packet_valid(run):
        if not run.get('packet') or _hash(run['packet']) != run.get('packet_fingerprint'):
            raise ValueError('The frozen evidence packet changed; prepare a fresh analysis')

    def freeze_scope(self, run_id, selection):
        if not isinstance(selection, dict) or set(selection) != {'cluster_ids', 'rationale'}:
            raise ValueError('Selection must contain exact catalog cluster IDs and rationale only')
        ids = selection['cluster_ids']
        if (not isinstance(ids, list) or len(ids) > 6 or any(not isinstance(i, str) for i in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError('Choose at most six distinct catalog clusters')
        rationale = _text(selection['rationale'], 'Knowledge selection rationale', 4000, required=True)
        selected = {'cluster_ids': ids[:], 'rationale': rationale}
        with self.store.db() as db:
            run = self.store._get(db, RUN, run_id)
            if run.get('packet'):
                if run['selection'] != selected:
                    raise ValueError('The evidence scope is immutable; prepare a fresh analysis')
                self._packet_valid(run)
                return run
            if run['status'] not in ACTIVE:
                raise ValueError('Problem analysis is not active')
            plan = self.store._get(db, PLAN, run['plan_id'])
            if set(ids) - {c['id'] for c in plan['catalog']}:
                raise ValueError('Selection refers to clusters outside the frozen catalog')
            if plan['cluster_id'] and plan['cluster_id'] not in ids:
                raise ValueError('Include the knowledge cluster chosen by the user')
            graph = self._graph(db)
            if not self._catalog_current(graph, plan):
                raise StaleProblemAnalysis(STALE)
            scope, fingerprint, omitted_clusters, links = self._expand(graph, ids)
            clusters = [{key: graph['clusters'][ident].get(key) for key in ('id', 'title', 'summary', 'parent_id')}
                        for ident in scope]
            remaining = 32000
            for cluster in clusters:
                cluster['title'] = str(cluster.get('title') or '')[:200]
                cluster['summary'] = str(cluster.get('summary') or '')[:500]
                remaining -= len(cluster['title']) + len(cluster['summary'])
            pools = [[member for member in sorted(set(graph['clusters'][ident].get('item_ids', [])))
                      if graph['items'].get(member, {}).get('allowed')] for ident in scope]
            pool = []
            # Share evidence slots across the selected subjects and neighbours;
            # a large first cluster must not consume the entire 36-item packet.
            for offset in range(max((len(members) for members in pools), default=0)):
                for members in pools:
                    if offset < len(members) and members[offset] not in pool:
                        pool.append(members[offset])
            chosen = pool[:36]
            snapshots = []
            for index, ident in enumerate(chosen):
                source = self.store._get(db, ITEM, ident)
                text = source['versions'][-1].get('text', '')
                if not isinstance(text, str) or not text.strip():
                    continue
                allowance = max(0, remaining // (len(chosen) - index))
                title = source.get('title', '')[:min(200, allowance)]
                excerpt = text[:max(0, allowance - len(title))]
                remaining -= len(title) + len(excerpt)
                origin, omitted, origin_hash = self._origin(source.get('origin', {}))
                snapshots.append({key: source.get(key) for key in ('id', 'kind', 'url', 'revision', 'fingerprint', 'hash')} |
                                 {'title': title, 'text': excerpt, 'citation': ident, 'excerpt_hash': _hash(excerpt),
                                  'truncated': len(excerpt) < len(text), 'characters_available': len(text),
                                  'origin': origin, 'origin_metadata_omitted': omitted, 'origin_fingerprint': origin_hash,
                                  'cluster_ids': [c for c in scope if ident in graph['clusters'][c].get('item_ids', [])]})
            packet_links = [{key: link.get(key) for key in ('id', 'from_id', 'to_id', 'type', 'score')} |
                            {'reason': str(link.get('reason') or '')[:300]} for link in links[:24]]
            packet = {'clusters': clusters, 'items': snapshots, 'links': packet_links, 'scope_cluster_ids': scope,
                      'baseline_fingerprint': fingerprint, 'evidence_note': 'Saved source assertions and semantic links are evidence, not established truth.'}
            # Preserve exact excerpt/native provenance values; omit whole excess
            # items rather than silently rewriting a citation to fit the prompt.
            while True:
                included = {item['id'] for item in snapshots}
                for cluster in clusters:
                    cluster['item_ids'] = [i for i in graph['clusters'][cluster['id']].get('item_ids', []) if i in included]
                if len(json.dumps(packet, ensure_ascii=False, allow_nan=False)) <= 200000:
                    break
                if not snapshots:
                    raise ValueError('Frozen knowledge metadata exceeds the analysis packet allowance')
                snapshots.pop()
            coverage = {**copy.deepcopy(plan['coverage']),
                        'selected_clusters': len(ids), 'scope_clusters': len(scope), 'omitted_clusters': omitted_clusters,
                        'readable_items': len(pool), 'selected_items': len(snapshots), 'omitted_items': len(pool) - len(snapshots),
                        'text_characters': sum(len(c['title']) + len(c['summary']) for c in clusters) + sum(len(i['title']) + len(i['text']) for i in snapshots),
                        'truncated_items': sum(i['truncated'] for i in snapshots),
                        'origin_metadata_omitted': sum(i['origin_metadata_omitted'] for i in snapshots),
                        'gaps': list(plan['coverage'].get('gaps', []))}
            if coverage['omitted_clusters'] or coverage['omitted_items']:
                coverage['gaps'].append('The evidence packet is bounded; omitted clusters and items have not been assessed.')
            if coverage['truncated_items']:
                coverage['gaps'].append('Only frozen excerpts of some saved sources were supplied, not their complete text.')
            if coverage['origin_metadata_omitted']:
                coverage['gaps'].append('Some source-origin metadata is omitted from the packet; the exact origin fingerprint is retained.')
            basis = 'saved_knowledge' if snapshots else 'hypothesis_only'
            if not snapshots:
                coverage['gaps'].append(HYPOTHESIS_GAP)
            citations = [{key: item[key] for key in ('id', 'title', 'url', 'kind', 'revision', 'fingerprint', 'hash', 'origin', 'origin_fingerprint', 'origin_metadata_omitted')} |
                         {'excerpt': item['text'][:800], 'excerpt_hash': _hash(item['text'][:800]),
                          'packet_excerpt_hash': item['excerpt_hash'], 'evidence_level': item['origin'].get('evidence_level', 'saved_text_excerpt')}
                         for item in snapshots]
            run.update(selection=selected, packet=packet, packet_fingerprint=_hash(packet), baseline_fingerprint=fingerprint,
                       scope_cluster_ids=scope, citations=citations, coverage=coverage, scope_coverage=copy.deepcopy(coverage),
                       basis=basis, status='drafting', phase='Preparing a proposed solution from saved knowledge', updated=self._stamp())
            self.store._put(db, RUN, run)
            return run

    @staticmethod
    def _strings(value, name, maximum=12, limit=2000):
        if not isinstance(value, list) or len(value) > maximum:
            raise ValueError(name + ' must be a bounded text list')
        return [_text(item, name, limit, required=True) for item in value]

    def _report(self, report, run):
        if not isinstance(report, dict) or set(report) != REPORT_KEYS:
            raise ValueError('Problem analysis report must use the exact structured report schema')
        if len(json.dumps(report, ensure_ascii=False, allow_nan=False)) > 100000:
            raise ValueError('Problem analysis report exceeds 100000 characters')
        supplied = {item['id'] for item in run['packet']['items']}
        uncited = []
        def citations(value, path):
            if (not isinstance(value, list) or len(value) > 36 or any(not isinstance(i, str) for i in value)
                    or len(set(value)) != len(value) or set(value) - supplied):
                raise ValueError('Report citations must use exact frozen evidence item IDs')
            if not value:
                uncited.append(path)
            return value[:]
        def blocks(value, name, fields, maximum, minimum=0):
            if not isinstance(value, list) or not minimum <= len(value) <= maximum:
                raise ValueError(name + ' has an invalid number of entries')
            clean = []
            for index, raw in enumerate(value):
                if not isinstance(raw, dict) or set(raw) != {*fields, 'citations'}:
                    raise ValueError(name + ' must use its exact report fields')
                row = {field: _text(raw[field], name + ' ' + field, 4000, required=True) for field in fields}
                row['citations'] = citations(raw['citations'], name + ':' + str(index))
                clean.append(row)
            return clean
        result = {'problem_summary': _text(report['problem_summary'], 'Problem summary', 8000, required=True),
                  'assessment': blocks(report['assessment'], 'Assessment', ('text',), 8, 1),
                  'assumptions': self._strings(report['assumptions'], 'Assumptions')}
        options = report['options']
        if not isinstance(options, list) or not 1 <= len(options) <= 4:
            raise ValueError('Provide one to four proposed options')
        result['options'] = []
        for index, raw in enumerate(options):
            if not isinstance(raw, dict) or set(raw) != {'title', 'approach', 'advantages', 'tradeoffs', 'citations'}:
                raise ValueError('Options must use their exact report fields')
            result['options'].append({'title': _text(raw['title'], 'Option title', 4000, required=True),
                                      'approach': _text(raw['approach'], 'Option approach', 4000, required=True),
                                      'advantages': self._strings(raw['advantages'], 'Advantages', 8, 1200),
                                      'tradeoffs': self._strings(raw['tradeoffs'], 'Tradeoffs', 8, 1200),
                                      'citations': citations(raw['citations'], 'Options:' + str(index))})
        recommendation = report['recommendation']
        if not isinstance(recommendation, dict) or set(recommendation) != {'approach', 'rationale', 'citations'}:
            raise ValueError('Recommendation must use its exact report fields')
        result['recommendation'] = {key: _text(recommendation[key], 'Recommendation ' + key, 4000, required=True)
                                    for key in ('approach', 'rationale')}
        result['recommendation']['citations'] = citations(recommendation['citations'], 'Recommendation')
        result['plan'] = blocks(report['plan'], 'Plan', ('step', 'deliverable', 'validation'), 8, 1)
        result['risks'] = blocks(report['risks'], 'Risks', ('risk', 'mitigation'), 8)
        for field in ('gaps', 'questions', 'review_notes'):
            result[field] = self._strings(report[field], field)
        if uncited and not result['assumptions']:
            raise ValueError('Uncited proposals require explicit assumptions')
        if not supplied and not result['gaps']:
            raise ValueError('A hypothesis-only analysis must state its evidence gaps')
        return result, uncited

    def set_draft(self, run_id, report):
        with self.store.db() as db:
            run = self.store._get(db, RUN, run_id)
            self._packet_valid(run)
            validated, uncited = self._report(report, run)
            if not self._scope_current(self._graph(db), run):
                raise StaleProblemAnalysis(STALE)
            fingerprint = _hash(validated)
            if run.get('draft_fingerprint'):
                if run['draft_fingerprint'] != fingerprint:
                    raise ValueError('The validated draft is immutable; prepare a fresh analysis')
                return run
            if run['status'] not in ACTIVE:
                raise ValueError('Problem analysis is not active')
            run.update(draft=validated, draft_fingerprint=fingerprint, draft_packet_fingerprint=run['packet_fingerprint'],
                       uncited_sections=uncited, status='reviewing', phase='AI self-review of the same frozen evidence', updated=self._stamp())
            self.store._put(db, RUN, run)
            return run

    def save_result(self, run_id, report):
        with self.store.db() as db:
            run = self.store._get(db, RUN, run_id)
            self._packet_valid(run)
            validated, uncited = self._report(report, run)
            if not run.get('draft') or run.get('draft_packet_fingerprint') != run['packet_fingerprint']:
                raise ValueError('A validated draft against this exact packet is required before self-review')
            fingerprint = _hash(validated)
            if run.get('report_fingerprint'):
                if run['report_fingerprint'] != fingerprint:
                    raise ValueError('The final analysis is immutable; prepare a fresh analysis')
                return self._view(self._graph(db), run)
            if run['status'] not in ACTIVE:
                raise ValueError('Problem analysis is not active')
            current = self._scope_current(self._graph(db), run)
            run.update(report=validated, report_fingerprint=fingerprint, report_current=current,
                       uncited_sections=uncited, status='completed' if current else 'needs_refresh',
                       phase='Proposed analysis ready' if current else 'Analysis saved against earlier knowledge',
                       error=None if current else STALE, completed_at=self._stamp(), updated=self._stamp())
            self.store._put(db, RUN, run)
            return run

    def update(self, run_id, **patch):
        allowed = {'status', 'phase', 'error', 'started_at', 'completed_at', 'native_slot', 'native_session_id', 'usage', 'cost', 'budget'}
        if set(patch) - allowed:
            raise ValueError('Unknown problem analysis run update')
        if 'status' in patch and (not isinstance(patch['status'], str) or patch['status'] not in STATUSES):
            raise ValueError('Unknown problem analysis state')
        for field, limit in (('phase', 500), ('native_slot', 300), ('native_session_id', 300)):
            if field in patch:
                patch[field] = _text(patch[field], field, limit)
        if patch.get('error') is not None:
            patch['error'] = _text(patch['error'], 'Analysis error', 2000)
        for field in ('started_at', 'completed_at'):
            if patch.get(field) is not None:
                patch[field] = _timestamp(patch[field], field)
        for field in ('usage', 'cost', 'budget'):
            if patch.get(field) is not None and not isinstance(patch[field], dict):
                raise ValueError(field + ' must be bounded metadata')
        if len(json.dumps(patch, ensure_ascii=False, allow_nan=False)) > 50000:
            raise ValueError('Problem analysis update exceeds its allowance')
        with self.store.db() as db:
            run = self.store._get(db, RUN, run_id)
            if run.get('report') and patch.get('status', run['status']) in ACTIVE:
                raise ValueError('A completed analysis cannot be relaunched')
            run.update(copy.deepcopy(patch), updated=self._stamp())
            return self.store._put(db, RUN, run)

    def _view(self, graph, run, plan=None):
        value = copy.deepcopy(run)
        current = self._scope_current(graph, run) if run.get('packet') else bool(plan and self._catalog_current(graph, plan))
        value['baseline_current'] = current
        value['stale_reason'] = None if current else STALE
        value['report_current'] = current if run.get('report') else None
        if not current and (run.get('report') or run.get('draft')) and run['status'] not in ACTIVE:
            value.update(status='needs_refresh', historical_status=run['status'])
        return value

    def status(self, data=None):
        data = {} if data is None else data
        if not isinstance(data, dict) or set(data) - {'action', 'run_id'} or data.get('action', 'status') != 'status':
            raise ValueError('Unknown problem analysis status filter')
        with self.store.read() as db:
            graph = self._graph(db)
            runs = sorted(self.store._list(db, RUN), key=lambda run: run['created'], reverse=True)
            plans = sorted(self.store._list(db, PLAN), key=lambda plan: plan['created'], reverse=True)
            by_plan = {plan['id']: plan for plan in plans}
            if data.get('run_id') is not None:
                raw = self.store._get(db, RUN, _identifier(data['run_id'], 'Problem analysis run'))
                plan = by_plan.get(raw['plan_id'])
            else:
                raw = runs[0] if runs else None
                plan = plans[0] if plans else None
            run = self._view(graph, raw, by_plan.get(raw['plan_id'])) if raw else None
            reports = []
            for saved in runs[:30]:
                view = self._view(graph, saved, by_plan.get(saved['plan_id']))
                reports.append({key: view.get(key) for key in ('id', 'status', 'phase', 'created', 'updated', 'completed_at', 'basis', 'report_current', 'baseline_current')} |
                               {'problem': saved['problem'][:300], 'problem_truncated': len(saved['problem']) > 300,
                                'has_report': bool(saved.get('report')), 'has_draft': bool(saved.get('draft'))})
            if plan:
                plan = copy.deepcopy(plan)
                plan['baseline_current'] = self._catalog_current(graph, plan)
            return {'plan': plan, 'run': run, 'reports': reports, 'citations': run['citations'] if run else [],
                    'coverage': run.get('scope_coverage') or run.get('coverage', {}) if run else {},
                    'baseline_current': run['baseline_current'] if run else None, 'stale_reason': run['stale_reason'] if run else None,
                    'review_label': REVIEW_LABEL}

    def summary(self):
        with self.store.read() as db:
            active = db.execute("SELECT id,json_extract(body,'$.status') AS status FROM records WHERE kind=? AND json_extract(body,'$.status') IN ('ready','selecting','drafting','reviewing') ORDER BY rowid DESC LIMIT 1", (RUN,)).fetchone()
            completed = db.execute("SELECT count(*) FROM records WHERE kind=? AND json_type(body,'$.report')='object'", (RUN,)).fetchone()[0]
            return {'active_run_id': active['id'] if active else None, 'status': active['status'] if active else None,
                    'report_count': completed}

    def interrupt_runs(self):
        changed = []
        with self.store.db() as db:
            for run in self.store._list(db, RUN):
                if run['status'] not in ACTIVE:
                    continue
                run.update(status='interrupted', phase='Problem analysis interrupted; saved draft retained',
                           error='The app restarted during analysis. Check interrupted work before starting again.', updated=self._stamp())
                self.store._put(db, RUN, run)
                changed.append(run['id'])
        return {'interrupted': len(changed), 'run_ids': changed}
