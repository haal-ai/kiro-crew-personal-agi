// Plain-language "what is happening now" panel for the Today tab.
// One sentence, one progress bar, one main action, and the daily-care switch.
import React from 'react';
import {initializationActive} from './initialization.mjs';

const h = React.createElement;
const BUSY = ['starting', 'running', 'capturing', 'analysing', 'analyzing', 'stopping'];
const n = value => Number(value || 0).toLocaleString();

// Pure: derives the single status the user needs from the app state.
export function todayStatus(state = {}) {
  const runtime = state.runtime || {}, config = state.config || {};
  const init = state.initialization ? {...state.initialization, ...(state.stats || {})} : null;
  const analyzed = Number(init?.analyzed || 0), total = Number(init?.total || 0);
  const percent = total ? Math.max(0, Math.min(100, Math.round(100 * analyzed / total))) : 0;
  const initDone = ['completed', 'complete'].includes(init?.status);
  const initOpen = !!init && !initDone && init.status !== 'cancelled';
  const dailyOn = config.daily_enabled !== false && config.enabled !== false;
  const base = {percent, analyzed, total, initOpen, dailyOn, progress: initOpen || initDone};
  const counts = total ? n(analyzed) + ' of ' + n(total) + ' items organised (' + percent + '%).' : '';

  if (runtime.status === 'interrupted')
    return {...base, tone: 'warn', title: 'Stopped unexpectedly',
      text: 'Work was cut off, for example by a Crew restart. ' + (initOpen ? counts + ' Nothing is lost.' : 'Nothing is lost.'),
      action: 'recover', label: initOpen ? 'Check and continue building' : 'Check and clear'};
  if (initializationActive(init) && init.worker_active !== false)
    return {...base, tone: 'busy', title: init.status === 'stopping' ? 'Pausing the build…' : 'Building your knowledge',
      text: (init.capture_complete ? 'AI is sorting your saved items into subjects. ' : 'Reading your sources. Keep this page open. ') + counts,
      action: init.status === 'stopping' ? null : 'pause', label: 'Pause building'};
  if (initOpen)
    return {...base, tone: 'idle', title: 'Building is paused',
      text: counts + ' Progress is saved. Continue whenever you like.', action: 'resume', label: 'Continue building'};
  if (BUSY.includes(runtime.status))
    return {...base, tone: 'busy', title: 'Daily care is running',
      text: 'AI is linking and tidying your knowledge (Dreaming and Cleaning).', action: 'stop', label: 'Stop daily care'};
  if (!init)
    return {...base, tone: 'idle', title: 'Not built yet',
      text: 'One longer pass reads your saved work and sorts it into subjects.', action: 'start', label: 'Build my knowledge'};
  return {...base, tone: 'ok', title: 'Ready',
    text: 'Your knowledge is built. Use Ask to question it.', action: null, label: null};
}

export default function TodayStatus({state, busy, onAction, onDaily}) {
  const s = todayStatus(state);
  const color = {warn: 'var(--warning, #b7791f)', busy: 'var(--accent)', ok: 'var(--success, #2f855a)', idle: 'var(--muted, #888)'}[s.tone];
  return h('section', {className: 'pb-card', 'aria-label': 'What is happening now', style: {borderLeft: '4px solid ' + color}},
    h('small', {className: 'pb-muted'}, 'Now'),
    h('h3', {style: {margin: '2px 0 6px'}, role: 'status'}, s.title),
    h('p', {style: {margin: '0 0 10px'}}, s.text),
    s.progress && h('div', {className: 'pb-initial-bar', role: 'progressbar', 'aria-label': 'Knowledge build progress',
      'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': s.percent}, h('i', {style: {width: s.percent + '%'}})),
    h('div', {className: 'pb-row pb-between', style: {marginTop: 12, flexWrap: 'wrap', gap: 8}},
      s.action ? h('button', {type: 'button', className: s.action === 'pause' || s.action === 'stop' ? '' : 'pb-primary',
        disabled: busy && s.action !== 'pause' && s.action !== 'stop', onClick: () => onAction(s.action)}, s.label) : h('span'),
      h('button', {type: 'button', disabled: busy, onClick: () => onDaily(!s.dailyOn),
        'aria-pressed': s.dailyOn, title: 'Daily care runs Dreaming (links) and Cleaning (tidying) once a day. Building is not affected.'},
        s.dailyOn ? 'Daily care: on · turn off' : 'Daily care: off · turn on')),
    s.initOpen && s.dailyOn && h('small', {className: 'pb-muted', style: {display: 'block', marginTop: 8}},
      'Tip: turn daily care off until the build finishes, so they do not compete for the AI.'));
}
