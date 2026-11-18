// Topic pages: Today build panel and the page reader for the Knowledge pane.
import React, {useEffect, useState} from 'react';

const h = React.createElement;
const API = '/api/apps/personal-hub/', opts = () => ({signal: AbortSignal.timeout(30000)});

// Pure: one plain status line and one main action.
export function topicsView(s = {}, {refreshing = false, refreshPhase = '', interrupted = false} = {}) {
  if (interrupted)
    return {tone: 'warn', title: 'Knowledge work needs a check',
      text: 'An earlier task has no confirmed stop. Saved pages remain available. Check interrupted work before starting another task.',
      action: null, label: null, percent: null};
  const updating = s.mode === 'daily' || s.mode === 'tidy';
  if (s.status === 'running' && updating) {
    const t = Number(s.update_total || 0), d = Number(s.update_done || 0);
    const pct = t ? Math.round(100 * d / t) : 0;
    return {tone: 'busy', title: 'Updating your topic pages', text: (s.phase || 'Checking for new sources') + (t ? '. Unchanged topics are kept as they are.' : ''), action: 'stop', label: 'Pause', percent: pct};
  }
  if (refreshing && s.status !== 'running')
    return {tone: 'busy', title: 'Refreshing sources', text: (refreshPhase ? refreshPhase.replace(/…$/, '') + '. ' : '') + 'Topic pages are updated afterwards with Update now, or by the daily update.', action: null, label: null, percent: null};
  const done = Number(s.topics_done || 0), total = Number(s.topics_total || 0);
  const percent = total ? Math.round(100 * done / total) : 0;
  const counts = total ? `${done} of ${total} topic pages written (${percent}%).` : '';
  switch (s.status) {
    case 'running': return {tone: 'busy', title: 'Building your topic pages', text: (s.phase || '') + (counts && !/Writing/.test(s.phase || '') ? ' · ' + counts : ''), action: 'stop', label: 'Pause', percent};
    case 'paused': case 'interrupted': return {tone: 'idle', title: updating ? 'Topic update is paused' : 'Building is paused', text: (updating ? '' : counts) + ' Written pages are kept.', action: updating ? 'update' : 'build', label: 'Continue', percent: updating ? null : percent};
    case 'failed': return {tone: 'warn', title: updating ? 'Topic update stopped' : 'Building stopped', text: (s.error || 'An error stopped the build.') + ' Written pages are kept.', action: updating ? 'update' : 'build', label: 'Try again', percent: updating ? null : percent};
    case 'completed': {
      const r = s.last_report, when = String(s.last_daily || s.finished || '').slice(0, 10);
      const current = Number(s.current_topics ?? s.pages_saved ?? s.topics_total ?? 0);
      const stale = Number(s.topics_needing_refresh || 0);
      const what = r ? ` Last update${when ? ' ' + when : ''}: ${r.attached || 0} new sources added, ${r.created || 0} new topics, ${r.pages_rewritten || 0} pages rewritten${r.removed ? `, ${r.removed} removed sources dropped` : ''}${r.merged !== undefined ? `, ${r.merged} merged, ${r.split || 0} split, ${r.outdated || 0} possibly outdated` : ''}.` : (when ? ` Built ${when}.` : '');
      return {tone: stale ? 'warn' : current ? 'ok' : 'idle', title: stale ? 'Topic pages need an update' : current ? 'Topic pages are ready' : 'No current topic pages',
        text: `${current} current topics.` + (stale ? ` ${stale} topic pages need a refresh.` : '') + what, action: current ? 'update' : 'build',
        label: current ? 'Update now' : 'Build topic pages', percent: null};
    }
    default: return {tone: 'idle', title: 'Not built yet', text: 'Groups your documents and lessons into topics, then writes one short page per topic with your decisions, results and lessons.', action: 'build', label: 'Build topic pages', percent: 0};
  }
}

export function TopicsPanel({api, state, interrupted = false, refreshing = false, refreshPhase = '', onChange = () => {}}) {
  const [s, setS] = useState({}), [error, setError] = useState(''), [readError, setReadError] = useState(''),
    [busy, setBusy] = useState(false), [loaded, setLoaded] = useState(false), [reading, setReading] = useState(true);
  const [daily, setDailyState] = useState(null);
  useEffect(() => {
    if (state) { setDailyState(state.config?.daily_enabled !== false && state.config?.enabled !== false); return; }
    let live = true;
    api.get(API + 'brain_state', opts()).then(st => { if (live) setDailyState(st?.config?.daily_enabled !== false && st?.config?.enabled !== false); }).catch(() => {});
    return () => { live = false; };
  }, [state?.config?.enabled, state?.config?.daily_enabled]);
  async function setDaily(on) { setBusy(true); setError(''); try { await api.post(API + 'brain_config', {daily_enabled: on}, opts()); setDailyState(on); await onChange(); } catch (e) { setError(e.message || String(e)); } finally { setBusy(false); } }
  async function load() { setReading(true); try { setS(await api.get(API + 'topics_status', opts())); setLoaded(true); setReadError(''); } catch (e) { setReadError(e.message || String(e)); } finally { setReading(false); } }
  useEffect(() => { load(); }, []);
  useEffect(() => {
    if (s.status !== 'running') return;
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, [s.status]);
  useEffect(() => { if (s.status === 'completed') onChange(); }, [s.status, s.finished]);
  async function act(path, body = {}) {
    setBusy(true); setError('');
    try { setS(await api.post(API + path, body, opts())); setLoaded(true); } catch (e) { setError(e.message || String(e)); } finally { setBusy(false); }
  }
  async function cleanup() {
    if (!window.confirm('Remove the previous clusters, reports and AI turns? Your sources, topic pages and lifecycle histories are kept. A backup is recommended first.')) return;
    setBusy(true); setError('');
    try { const r = await api.post(API + 'topics_cleanup', {confirm: true}, opts()); setError(''); setS({...s, cleaned: r.removed}); onChange(); }
    catch (e) { setError(e.message || String(e)); } finally { setBusy(false); }
  }
  async function recover() {
    setBusy(true); setError('');
    try { const r = await api.post(API + 'brain_recover', {}, opts()); onChange(); if (r && r.recovered === false) setError(r.message || 'Work has not stopped yet. Try again in a minute.'); }
    catch (e) { setError(e.message || String(e)); } finally { setBusy(false); }
  }
  const v = readError ? {tone: 'warn', title: 'Unable to read topic status',
    text: 'The last request failed. Saved knowledge is retained. Retry the status read before starting more work.',
    action: s.status === 'running' ? 'stop' : null, label: 'Pause', percent: null}
    : !loaded ? {tone: 'idle', title: 'Checking topic status', text: 'Reading saved progress. No completion state is assumed.',
      action: null, label: null, percent: null}
    : topicsView(s, {refreshing, refreshPhase, interrupted});
  const color = {warn: 'var(--warning, #b7791f)', busy: 'var(--accent)', ok: 'var(--success, #2f855a)', idle: 'var(--muted, #888)'}[v.tone];
  return h('section', {className: 'pb-card', 'aria-label': 'What is happening now', style: {borderLeft: '4px solid ' + color}},
    h('small', {className: 'pb-muted'}, 'Now'),
    h('h3', {style: {margin: '2px 0 6px'}, 'aria-live': 'polite'}, v.title),
    h('p', {style: {margin: '0 0 10px'}}, v.text),
    v.percent !== null && s.status && s.status !== 'not_built' && h('div', {className: 'pb-initial-bar', role: 'progressbar', 'aria-label': 'Topic pages progress',
      'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': v.percent}, h('i', {style: {width: v.percent + '%'}})),
    h('div', {className: 'pb-row', style: {marginTop: 12, gap: 8, flexWrap: 'wrap'}},
      v.action && h('button', {type: 'button', className: v.action === 'stop' ? '' : 'pb-primary', disabled: busy,
        onClick: () => act(v.action === 'stop' ? 'topics_stop' : v.action === 'update' ? 'topics_update' : 'topics_build')}, v.label),
      readError && h('button', {type: 'button', disabled: reading || busy, onClick: load}, 'Retry topic status'),

      daily !== null && h('button', {type: 'button', disabled: busy, 'aria-pressed': daily, title: 'Daily: add new sources to their topic and rewrite only changed pages. Weekly: merge, split, flag outdated pages.', onClick: () => setDaily(!daily)}, daily ? 'Daily update: on · turn off' : 'Daily update: off · turn on'),
      s.status === 'completed' && !refreshing && !s.cleaned && Number(s.previous_data || 0) > 0 && h('button', {type: 'button', disabled: busy, onClick: cleanup, title: 'Deletes clusters, links and reports from the earlier version of Personal AGI. Sources and topic pages are kept.'}, 'Remove previous data')),
    s.cleaned && h('small', {className: 'pb-muted', style: {display: 'block', marginTop: 8}}, 'Previous clusters and reports removed.'),
    s.status === 'completed' && !refreshing && !readError && !interrupted && h('details', {style: {marginTop: 10}},
      h('summary', {className: 'pb-muted', style: {fontSize: 13, cursor: 'pointer'}}, 'More options'),
      h('p', {className: 'pb-muted', style: {fontSize: 13, margin: '8px 0'}}, 'Rarely needed. Regroup everything rebuilds the whole tree from scratch: topics may be reshuffled and many pages rewritten (up to about an hour). Update now and the daily update keep the tree stable.'),
      h('button', {type: 'button', disabled: busy, onClick: () => { if (window.confirm('Regroup everything from scratch? Unchanged pages are reused, but topics may be reshuffled.')) act('topics_build'); }}, 'Regroup everything')),
    interrupted && h('div', {className: 'pb-notice', role: 'status', style: {marginTop: 12}},
      'A previous run was cut off (for example by a reload). Check it before refreshing again. ',
      h('button', {type: 'button', disabled: busy, onClick: recover}, 'Check interrupted work')),
    (error || readError) && h('small', {role: 'alert', style: {display: 'block', marginTop: 8, color: 'var(--danger, #c53030)'}}, readError || error));
}

// Minimal, safe markdown: headings, bullets, bold, citation tags. Text only, no HTML.
function inline(text, cite) {
  const parts = []; let rest = String(text), key = 0;
  const re = /\*\*([^*]+)\*\*|\[((?:[DL]\d+)(?:\s*,\s*[DL]\d+)*)\]/;
  while (rest) {
    const m = rest.match(re);
    if (!m) { parts.push(rest); break; }
    if (m.index) parts.push(rest.slice(0, m.index));
    if (m[1]) parts.push(h('strong', {key: key++}, m[1]));
    else m[2].split(/\s*,\s*/).forEach(tag => parts.push(cite(tag, key++)));
    rest = rest.slice(m.index + m[0].length);
  }
  return parts;
}

export function TopicPage({cluster, items = []}) {
  if (!cluster?.page) return null;
  const byId = new Map(items.map(i => [i.id, i])), citations = cluster.citations || {};
  const anchor = tag => 'tp-' + cluster.id + '-' + tag;
  const cite = (tag, key) => citations[tag]
    ? h('a', {key, href: '#' + anchor(tag), className: 'pb-tag', style: {margin: '0 2px', textDecoration: 'none'},
        title: byId.get(citations[tag])?.title || tag,
        onClick: e => { e.preventDefault(); document.getElementById(anchor(tag))?.scrollIntoView({block: 'nearest'}); }}, tag)
    : h('span', {key}, '[' + tag + ']');
  const blocks = []; let list = null;
  cluster.page.split('\n').forEach((line, n) => {
    const t = line.trim();
    if (/^[-*] /.test(t)) { (list ||= []).push(h('li', {key: n}, inline(t.slice(2), cite))); return; }
    if (list) { blocks.push(h('ul', {key: 'u' + n, className: 'pb-list'}, list)); list = null; }
    if (!t || /^# /.test(t)) return;
    if (/^#{2,3} /.test(t)) blocks.push(h('h4', {key: n, style: {margin: '14px 0 4px'}}, t.replace(/^#+ /, '')));
    else blocks.push(h('p', {key: n}, inline(t, cite)));
  });
  if (list) blocks.push(h('ul', {key: 'end', className: 'pb-list'}, list));
  const sources = Object.entries(citations).map(([tag, id]) => ({tag, item: byId.get(id)})).filter(x => x.item);
  return h('section', {className: 'pb-card', 'aria-label': 'Topic page'},
    cluster.outdated && h('div', {className: 'pb-notice', role: 'note'}, cluster.outdated),
    h('div', {className: 'pb-row pb-between'}, h('h3', {style: {margin: 0}}, 'Topic page'),
      cluster.page_written && h('small', {className: 'pb-muted'}, 'Written ' + String(cluster.page_written).slice(0, 10))),
    ...blocks,
    sources.length > 0 && h('details', {}, h('summary', {}, 'Sources cited (' + sources.length + ')'),
      h('ul', {className: 'pb-list'}, ...sources.map(({tag, item}) => h('li', {key: tag, id: anchor(tag)},
        h('span', {className: 'pb-tag', style: {marginRight: 6}}, tag),
        item.url ? h('a', {href: item.url}, item.title || tag) : item.title || tag,
        h('small', {className: 'pb-muted', style: {marginLeft: 6}}, String(item.updated || '').slice(0, 10)))))),
    h('small', {className: 'pb-muted', style: {display: 'block', marginTop: 8}}, 'Written by a local model from the cited sources; dates show how current each point is.'));
}
