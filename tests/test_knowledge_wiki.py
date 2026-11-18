import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from backend.brain import Brain
from backend.knowledge_wiki import TopicPages, TopicPagesService, select_sources, cleanup, parse_page, packet, PAGE
from backend.store import Store

TOPICS = ['benchmark judge score', 'gateway harness sandbox', 'travel booking agent', 'voice cloning speech']


def vector(text):
    """Deterministic fake embedding: one axis per topic word set."""
    v = np.zeros(16)
    for n, words in enumerate(TOPICS):
        v[n] = sum(text.lower().count(w) for w in words.split())
    v[8] = 3 * text.lower().count('wave3'); v[9] = 3 * text.lower().count('wave4')
    v[15] = 0.01
    return list(v / np.linalg.norm(v))


class TopicPagesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name)); self.brain = Brain(self.store); self.brain.configure({})
        items = []
        for n, words in enumerate(TOPICS):
            for i in range(12 if n == 0 else 4):
                items.append({'key': f'doc:{n}:{i}', 'title': f'{words} doc {i}', 'kind': 'artifact',
                              'text': f'{words} {words} details {i}' + (' wave3' if n == 0 and i < 6 else ' wave4' if n == 0 else '')})
            items.append({'key': f'mem:{n}', 'title': 'lesson', 'kind': 'memory', 'text': f'Lesson about {words}',
                          'origin': {'memory_kind': 'fact'}})
        items.append({'key': 'mem:episode', 'title': 'episode', 'kind': 'memory', 'text': 'Something happened',
                      'origin': {'memory_kind': 'episode'}})
        items.append({'key': 'mem:meta', 'title': 'meta', 'kind': 'memory', 'text': 'Maintainer cycle 7 woke up',
                      'origin': {'memory_kind': 'fact'}})
        items.append({'key': 'session:1', 'title': 'chat', 'kind': 'session', 'text': '[user] hi'})
        self.brain.capture({'items': items})
        self.calls = []

    async def embed(self, inputs):
        return [vector(t) for t in inputs]

    async def generate(self, prompt):
        self.calls.append(prompt)
        if 'Name a broad knowledge domain' in prompt:
            return json.dumps({'title': 'Domain', 'summary': 'A domain.'})
        first = prompt.split('SOURCES:\n')[1].split('\n')[0]
        return json.dumps({'title': 'Topic ' + first[:20], 'summary': 'What it is.', 'page': '## Results\n- A [D1]'})

    def pages(self):
        return TopicPages(self.store, embed=self.embed, generate=self.generate)

    def test_selection_keeps_documents_and_lessons_only(self):
        sources, left = select_sources(self.store)
        roles = {s['role'] for s in sources}
        self.assertEqual(roles, {'document', 'lesson'})
        self.assertEqual(sum(s['role'] == 'lesson' for s in sources), 4, 'episode and maintainer memory left out')
        self.assertIn('session', left)

    def test_status_counts_current_topics_without_rewriting_old_build_progress(self):
        builder = self.pages()
        builder._set(status='completed', topics_total=134, topics_done=134)
        with self.store.db() as db:
            for ident, status, source in [('one', 'active', 'topic-pages'),
                                          ('two', 'needs_refresh', 'topic-pages'),
                                          ('old', 'archived', 'topic-pages'),
                                          ('legacy', 'active', 'legacy')]:
                self.store._put(db, 'brain-cluster', {'id': ident, 'title': ident, 'status': status, 'source': source})
        status = builder.status()
        self.assertEqual(status['current_topics'], 2)
        self.assertEqual((status['topics_total'], status['topics_done']), (134, 134))

    async def test_build_publishes_tree_network_and_archives_old(self):
        with self.store.db() as db:
            self.store._put(db, 'brain-cluster', {'id': 'old', 'key': 'old', 'title': 'Old', 'status': 'active', 'item_ids': []})
            self.store._put(db, 'brain-initialization', {'id': 'init', 'status': 'failed'})
        result = await self.pages().build()
        self.assertEqual(result['status'], 'completed', result.get('error'))
        state = self.brain.state()
        live = [c for c in state['clusters'] if c.get('status') != 'archived']
        self.assertTrue(all(c.get('page') and c.get('citations') for c in live))
        self.assertTrue(any(c.get('parent_id') for c in live), 'the broad topic has subclusters')
        self.assertTrue(state['domains'] and all(d['root_ids'] for d in state['domains']))
        old = next(c for c in state['clusters'] if c['id'] == 'old')
        self.assertEqual(old['status'], 'archived')
        with self.store.read() as db:
            self.assertEqual(self.store._get(db, 'brain-initialization', 'init')['status'], 'cancelled')
        self.assertTrue(all('Maintainer cycle' not in p for p in self.calls))

    async def test_rebuild_reuses_unchanged_pages(self):
        await self.pages().build(); first = len(self.calls)
        await self.pages().build()
        writes = [p for p in self.calls[first:] if 'Name a broad knowledge domain' not in p]
        self.assertEqual(writes, [], 'unchanged topics are not rewritten')

    async def test_stop_pauses_and_keeps_saved_pages(self):
        builder = self.pages()
        original = builder.generate
        async def stopping(prompt):
            builder.stop.set(); return await original(prompt)
        builder.generate = stopping
        result = await builder.build()
        self.assertEqual(result['status'], 'paused')
        with self.store.read() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM records WHERE kind=?", (PAGE,)).fetchone()[0], 1)

    async def test_cleanup_removes_only_previous_data(self):
        with self.store.db() as db:
            self.store._put(db, 'brain-cluster', {'id': 'old', 'key': 'old', 'title': 'Old', 'status': 'active', 'item_ids': []})
            self.store._put(db, 'brain-report', {'id': 'r1'})
        await self.pages().build()
        removed = cleanup(self.store)
        self.assertEqual(removed['brain-cluster'], 1); self.assertEqual(removed['brain-report'], 1)
        live = [c for c in self.brain.state()['clusters']]
        self.assertTrue(live and all(c.get('source') == 'topic-pages' for c in live))
        self.assertTrue(self.brain.state()['items'], 'sources are never removed')

    def test_page_reply_is_validated_not_repaired(self):
        for bad in ('[]', '{"title": ""}', 'not json'):
            with self.assertRaises((ValueError, json.JSONDecodeError)): parse_page(bad)

    def test_packet_puts_newest_first_and_dates_every_source(self):
        topic = {'docs': [{'id': 'a', 'date': '2026-09-01', 'title': 'Old', 'text': 'x'},
                          {'id': 'b', 'date': '2026-11-01', 'title': 'New', 'text': 'y'}], 'lessons': []}
        text, cites = packet(topic)
        self.assertTrue(text.startswith('[D1] (2026-11-01) New'))
        self.assertEqual(cites, {'D1': 'b', 'D2': 'a'})


class FillerTests(unittest.TestCase):
    def test_filler_sections_are_dropped(self):
        page = parse_page(json.dumps({'title': 'T', 'summary': 's', 'page':
            '## Decisions and why\nNo specific owner decisions recorded in the provided source.\n'
            '## Results\nNo measured results or numerical data provided in the source.\n'
            '## Positions\nThe owner prefers X [D1].'}))['page']
        self.assertEqual(page, '## Positions\nThe owner prefers X [D1].')


class DailyAndTidyTests(TopicPagesTests):
    async def built(self):
        b = self.pages(); r = await b.build(); self.assertEqual(r['status'], 'completed', r.get('error')); return b

    def live(self):
        return [c for c in self.brain.state()['clusters'] if c.get('status') == 'active' and c.get('source') == 'topic-pages']

    async def test_daily_with_nothing_new_rewrites_no_page(self):
        b = await self.built(); before = len(self.calls); ids = {c['id'] for c in self.live()}
        r = await b.daily()
        self.assertEqual(r['status'], 'completed', r.get('error'))
        self.assertEqual([p for p in self.calls[before:] if 'Name a broad' not in p], [])
        self.assertEqual({c['id'] for c in self.live()}, ids, 'topics stay stable')

    async def test_manual_update_never_runs_weekly_merges_or_splits(self):
        builder = await self.built()
        builder._set(last_tidy='')
        before = {c['id']: c.get('parent_id') for c in self.live()}
        with patch('backend.knowledge_wiki.plan_tidy', side_effect=AssertionError('Manual update must keep the tree')):
            result = await builder.daily(allow_tidy=False)
        self.assertEqual(result['status'], 'completed', result.get('error'))
        self.assertEqual({c['id']: c.get('parent_id') for c in self.live()}, before)
        self.assertEqual(result.get('last_tidy'), '')
        self.assertFalse(result['last_report']['structure_changed'])

    async def test_manual_update_start_does_not_reuse_old_finished_progress(self):
        builder = await self.built()
        builder._set(status='completed', update_total=17, update_done=17, update_rewritten=17)
        service = TopicPagesService()
        service.builders[str(self.store.path)] = builder
        result = service.start_daily(self.store, allow_tidy=False)
        await service.close()
        self.assertEqual([result[k] for k in ('update_total', 'update_done', 'update_rewritten')], [0, 0, 0])

    async def test_daily_attaches_new_source_and_rewrites_only_that_topic(self):
        b = await self.built(); before = len(self.calls)
        self.brain.capture({'items': [{'key': 'doc:new', 'title': 'voice speech note', 'kind': 'artifact', 'text': 'voice cloning speech update'}]})
        r = await b.daily()
        self.assertEqual(r['last_report']['attached'], 1)
        new_id = next(i['id'] for i in self.brain.state()['items'] if i.get('key') == 'doc:new')
        owners = [c for c in self.live() if new_id in c['item_ids']]
        self.assertTrue(owners)
        self.assertEqual(len(self.calls) - before, len(owners), 'only the topics holding the new source are rewritten')

    async def test_unmatched_sources_wait_until_three_then_form_a_topic(self):
        b = await self.built(); count = len(self.live())
        self.brain.capture({'items': [{'key': 'doc:g1', 'title': 'garden', 'kind': 'artifact', 'text': 'garden tomatoes'}]})
        r = await b.daily(); self.assertEqual(r['last_report']['created'], 0); self.assertEqual(r['last_report']['pending'], 1)
        self.brain.capture({'items': [{'key': f'doc:g{i}', 'title': 'garden', 'kind': 'artifact', 'text': f'garden tomatoes {i}'} for i in (2, 3)]})
        r = await b.daily(); self.assertEqual(r['last_report']['created'], 1); self.assertEqual(r['last_report']['pending'], 0)
        self.assertEqual(len(self.live()), count + 1)
        self.assertTrue(self.brain.state()['domains'] and all(d['root_ids'] for d in self.brain.state()['domains']), 'the new topic joins a domain')

    async def test_tidy_flags_outdated_pages(self):
        b = await self.built()
        with self.store.db() as db:
            for (body,) in list(db.execute("SELECT body FROM records WHERE kind='brain-item'")):
                i = json.loads(body); i['origin'] = {**(i.get('origin') or {}), 'source_timestamp': '2025-01-01T00:00:00Z'}
                self.store._put(db, 'brain-item', i)
        r = await b.tidy()
        self.assertEqual(r['status'], 'completed', r.get('error'))
        self.assertGreater(r['last_report']['outdated'], 0)
        self.assertTrue(all(c.get('outdated') for c in self.live()))

    def test_plan_tidy_merges_near_duplicates_and_splits_broad_topics(self):
        from backend.knowledge_wiki import plan_tidy
        import datetime as dt
        v = lambda x, y: np.array([x, y, 0.0]) / np.linalg.norm([x, y, 0.0])
        vectors = {f'a{i}': v(1, 0.01 * i) for i in range(3)} | {f'b{i}': v(1, 0.011 * i) for i in range(3)}
        vectors |= {f'c{i}': v(0.0 + (i % 2), 1 - (i % 2) + 0.01) for i in range(18)}
        src = lambda i: {'id': i, 'role': 'document', 'fingerprint': i, 'date': '2026-11-01', 'title': i, 'text': i}
        mk = lambda ident, ids: {'id': ident, 'record': {}, 'parent': None, 'docs': [src(i) for i in ids], 'lessons': [],
                                 'centroid': np.mean([vectors[i] for i in ids], axis=0) / np.linalg.norm(np.mean([vectors[i] for i in ids], axis=0))}
        topics = {'A': mk('A', ['a0', 'a1', 'a2']), 'B': mk('B', ['b0', 'b1', 'b2']), 'C': mk('C', [f'c{i}' for i in range(18)])}
        r = plan_tidy(topics, vectors, dt.date(2026, 11, 10))
        self.assertEqual(r['merged'], [('B', 'A')]); self.assertTrue(topics['B'].get('archived'))
        self.assertEqual(len(topics['A']['docs']), 6)
        self.assertEqual(r['split'], ['C']); self.assertGreaterEqual(sum(t['parent'] == 'C' for t in topics.values()), 2)
        self.assertEqual(r['outdated'], 0)


class FreshSourcesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.store = Store(root / 'data'); self.brain = Brain(self.store); self.brain.configure({})
        self.repo = root / 'repo'; (self.repo / '.git').mkdir(parents=True); (self.repo / 'pages').mkdir()
        self.kept = self.repo / 'pages' / 'kept.md'; self.kept.write_text('kept')
        self.gone = self.repo / 'pages' / 'gone.md'; self.gone.write_text('gone')
        self.brain.capture({'items': [
            {'key': f'repository:x:{p.name}', 'title': p.name, 'kind': 'repository_excerpt', 'text': p.name,
             'origin': {'path': str(p)}} for p in (self.kept, self.gone)] + [
            {'key': 'repository:y:other.md', 'title': 'other', 'kind': 'repository_excerpt', 'text': 'other',
             'origin': {'path': str(root / 'unmounted' / 'other.md')}}]})

    def status(self):
        return {i['title']: i['status'] for i in self.brain.state()['items']}

    def test_deleted_file_in_present_repository_is_withdrawn(self):
        from backend.knowledge_wiki import withdraw_missing_repository_files
        self.gone.unlink()
        self.assertEqual(withdraw_missing_repository_files(self.store), 1)
        s = self.status()
        self.assertEqual(s['gone.md'], 'archived'); self.assertEqual(s['kept.md'], 'active')
        self.assertEqual(s['other'], 'active', 'a checkout that is not on disk is never treated as deleted')

    def test_refresh_without_registered_repositories_is_harmless(self):
        from backend.knowledge_wiki import refresh_repository_sources
        self.assertEqual(refresh_repository_sources(self.store)['withdrawn'], 0)


class LifecycleApplicationEvidenceTests(unittest.TestCase):
    def test_application_history_spans_time_and_reads_text(self):
        from backend.lifecycle_evidence import freeze
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        store = Store(Path(tmp.name)); brain = Brain(store); brain.configure({})
        items = [{'key': f'session:{d:02d}-{h}', 'title': f'Work day {d}', 'kind': 'session',
                  'text': f'Built Personal AGI feature {d} {h}', 'origin': {'source_timestamp': f'2026-10-{d:02d}T{h:02d}:00:00Z'}}
                 for d in range(1, 31) for h in (8, 10, 12)]
        items += [{'key': f'session:n{d}', 'title': f'Personal AGI redesign {d}', 'kind': 'session', 'text': 'x',
                   'origin': {'source_timestamp': f'2026-11-{d:02d}T10:00:00Z'}} for d in range(1, 21)]
        brain.capture({'items': items})
        with store.read() as db:
            packet, _ = freeze(store, db, {'type': 'application', 'id': 'Personal AGI', 'title': 'Personal AGI'}, [])
        dates = sorted(str(i['source_date'])[:10] for i in packet['items'])
        from backend.lifecycle_evidence import LIMIT
        self.assertEqual(len(dates), LIMIT)
        self.assertEqual(dates[-1], '2026-11-20', 'the newest work is included')
        self.assertLessEqual(dates[0], '2026-10-03', 'the earliest stage is included')
        self.assertGreater(sum(d.startswith('2026-10') for d in dates), 10, 'text-only mentions count')


class NeedsRefreshTests(TopicPagesTests):
    async def test_changed_source_marks_topic_and_daily_rewrites_it_in_place(self):
        b = self.pages(); await b.build()
        ids = {c['id'] for c in self.brain.state()['clusters'] if c.get('source') == 'topic-pages'}
        self.brain.capture({'items': [{'key': 'doc:3:0', 'title': 'voice cloning speech doc 0', 'kind': 'artifact',
                                       'text': 'voice cloning speech, revised with new numbers'}]})
        statuses = {c['status'] for c in self.brain.state()['clusters'] if c.get('source') == 'topic-pages'}
        self.assertIn('needs_refresh', statuses, 'capture marks the changed topic')
        stale = next(c for c in self.brain.state()['clusters'] if c['status'] == 'needs_refresh')
        lessons = {i['id'] for i in self.brain.state()['items'] if i.get('kind') == 'memory'} & set(stale['item_ids'])
        self.assertTrue(lessons, 'fixture: the changed topic holds a lesson')
        before = len(self.calls)
        r = await b.daily()
        self.assertEqual(r['status'], 'completed', r.get('error'))
        after = [c for c in self.brain.state()['clusters'] if c.get('source') == 'topic-pages']
        self.assertEqual({c['id'] for c in after}, ids, 'no topic is lost or duplicated')
        self.assertEqual({c['status'] for c in after}, {'active'})
        self.assertGreater(len(self.calls), before, 'the changed topic is rewritten')
        kept = next(c for c in after if c['id'] == stale['id'])
        self.assertTrue(lessons <= set(kept['item_ids']), 'the changed topic keeps its lessons')
        changed = next(i['id'] for i in self.brain.state()['items'] if i.get('key') == 'doc:3:0')
        self.assertEqual(sum(changed in c['item_ids'] for c in after if not c.get('parent_id')), 1, 'the source stays in one root topic')


class CleanupKeepsOpenWorkTests(TopicPagesTests):
    async def test_cleanup_keeps_unsettled_turns_and_removes_settled_ones(self):
        await self.pages().build()
        with self.store.db() as db:
            self.store._put(db, 'brain-turn', {'id': 'open', 'status': 'running'})
            self.store._put(db, 'brain-turn', {'id': 'done', 'status': 'settled'})
        removed = cleanup(self.store)
        self.assertEqual(removed['brain-turn'], 1)
        with self.store.read() as db:
            left = [r[0] for r in db.execute("SELECT id FROM records WHERE kind='brain-turn'")]
        self.assertEqual(left, ['open'])


class PreviousDataStatusTests(TopicPagesTests):
    async def test_previous_data_count_drops_to_zero_after_cleanup(self):
        with self.store.db() as db:
            self.store._put(db, 'brain-report', {'id': 'r'})
        b = self.pages(); await b.build()
        self.assertGreater(b.status()['previous_data'], 0)
        cleanup(self.store)
        self.assertEqual(b.status()['previous_data'], 0)

    async def test_update_reports_its_own_progress(self):
        b = self.pages(); await b.build()
        self.brain.capture({'items': [{'key': 'doc:upd', 'title': 'voice speech', 'kind': 'artifact', 'text': 'voice cloning speech again'}]})
        r = await b.daily()
        self.assertEqual(r['update_done'], r['update_total'])
        self.assertLess(r['update_total'], r['topics_total'], 'only changed topics are checked')
        self.assertEqual(r['update_rewritten'], r['last_report']['pages_rewritten'])
        self.assertGreater(r['update_rewritten'], 0)


class CleanupLinksTests(TopicPagesTests):
    async def test_cleanup_removes_old_active_links_but_keeps_topic_links(self):
        await self.pages().build()
        with self.store.db() as db:
            self.store._put(db, 'brain-link', {'id': 'old-link', 'status': 'active', 'from_id': 'a', 'to_id': 'b'})
        kept = {l['id'] for l in self.brain.state()['links'] if l.get('source') == 'topic-pages'}
        cleanup(self.store)
        left = {l['id'] for l in self.brain.state()['links']}
        self.assertNotIn('old-link', left); self.assertEqual(left, kept)


class ExplainedLinksTests(TopicPagesTests):
    async def generate(self, prompt):
        if 'Two topic pages' in prompt:
            self.link_calls = getattr(self, 'link_calls', 0) + 1
            if 'voice' in prompt.lower() and 'travel' in prompt.lower():
                return json.dumps({'related': False, 'type': 'related', 'reason': '', 'cite': []})
            return json.dumps({'related': True, 'type': 'depends_on', 'reason': 'A builds on B.', 'cite': ['A:D1', 'B:D1']})
        return await super().generate(prompt)

    def links(self):
        return [l for l in self.brain.state()['links'] if l.get('status') == 'active']

    async def test_links_are_explained_and_not_redone_when_unchanged(self):
        from backend.knowledge_wiki import LINK_SIMILARITY
        import backend.knowledge_wiki as kw
        kw.LINK_SIMILARITY, old = -1.0, kw.LINK_SIMILARITY  # fixture topics are orthogonal; force links
        self.addCleanup(setattr, kw, 'LINK_SIMILARITY', old)
        b = self.pages(); r = await b.build()
        self.assertEqual(r['status'], 'completed', r.get('error'))
        links = self.links()
        self.assertTrue(links)
        self.assertTrue(all(l.get('explained') and l['reason'] == 'A builds on B.' and l['type'] == 'depends_on' for l in links))
        self.assertTrue(all(len(l['evidence_ids']) == 2 for l in links), 'citations map to real sources')
        first = self.link_calls
        await b.daily()
        self.assertEqual(self.link_calls, first, 'unchanged pages are not re-explained')
        self.assertEqual(len(self.links()), len(links), 'explanations survive the update')

    def test_unrelated_reply_and_bad_reply_are_handled(self):
        from backend.knowledge_wiki import parse_link_note
        a = {'citations': {'D1': 'x'}}; c = {'citations': {'L2': 'y'}}
        n = parse_link_note(json.dumps({'related': True, 'type': 'weird', 'reason': 'R', 'cite': ['A:D1', 'B:L2', 'B:D9']}), a, c)
        self.assertEqual((n['type'], n['evidence_ids']), ('related', ['x', 'y']))
        with self.assertRaises(ValueError): parse_link_note(json.dumps({'related': 'yes'}), a, c)
        with self.assertRaises(ValueError): parse_link_note(json.dumps({'related': True, 'reason': ''}), a, c)


class LifecycleApplicationListTests(unittest.TestCase):
    def test_personal_agi_is_always_offered(self):
        from backend.lifecycle_history import LifecycleHistory
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        store = Store(Path(tmp.name)); Brain(store).configure({})
        self.assertIn('Personal AGI', LifecycleHistory(store).targets()['applications'])
