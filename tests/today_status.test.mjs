// Plain-language Today status: one state, one action, for every situation.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import path from 'node:path';

const host = process.env.KIROCREW_SOURCE;
const load = async () => {
  const require = createRequire(path.join(host, 'website', 'package.json'));
  const esbuild = require('esbuild');
  const out = await esbuild.build({entryPoints: [path.resolve(import.meta.dirname, '../ui/today_status.mjs')],
    bundle: true, write: false, format: 'esm', platform: 'node', nodePaths: [path.join(host, 'website', 'node_modules')]});
  return import('data:text/javascript;base64,' + Buffer.from(out.outputFiles[0].text).toString('base64'));
};
const run = (status, extra = {}) => ({id: 'i1', status, analyzed: 1324, total: 6905, capture_complete: true, ...extra});

test('Today status names one state and one action', {skip: !host}, async () => {
  const {todayStatus} = await load();
  const cfg = {enabled: true, daily_enabled: false};
  const cases = [
    [{runtime: {status: 'interrupted'}, initialization: run('paused'), config: cfg}, 'Stopped unexpectedly', 'recover'],
    [{runtime: {status: 'running'}, initialization: run('running', {worker_active: true}), config: cfg}, 'Building your knowledge', 'pause'],
    [{runtime: {status: 'idle'}, initialization: run('running', {worker_active: false}), config: cfg}, 'Building is paused', 'resume'],
    [{runtime: {status: 'partial'}, initialization: run('paused'), config: cfg}, 'Building is paused', 'resume'],
    [{runtime: {status: 'partial'}, initialization: run('interrupted'), config: cfg}, 'Building is paused', 'resume'],
    [{runtime: {status: 'running'}, initialization: run('completed'), config: cfg}, 'Daily care is running', 'stop'],
    [{runtime: {status: 'idle'}, initialization: null, config: cfg}, 'Not built yet', 'start'],
    [{runtime: {status: 'idle'}, initialization: run('completed'), config: cfg}, 'Ready', null],
  ];
  for (const [state, title, action] of cases) {
    const s = todayStatus(state);
    assert.equal(s.title, title, JSON.stringify(state));
    assert.equal(s.action, action, JSON.stringify(state));
  }
  const paused = todayStatus(cases[3][0]);
  assert.equal(paused.percent, 19);
  assert.match(paused.text, /1,324 of 6,905 items organised \(19%\)/);
  assert.equal(paused.dailyOn, false);
  assert.equal(todayStatus({runtime: {}, initialization: run('paused'), config: {enabled: true}}).dailyOn, true);
});
