import test from 'node:test';
import assert from 'node:assert/strict';
import {searchAppSessions,searchPresentationOutputs,conversationLink} from '../ui/app_discovery.mjs';
import {findPriorWork,priorWorkURL} from '../ui/prior_work.mjs';
const job={jobId:'pf_20261022_120000_abcd',title:'Scality memory study',status:'done',createdAt:'2026-10-22',brief:{sources:{topic:'HBM and inference'}},outputs:[{file:'deck.html'},{file:'deck.pptx'},{file:'../secret'},{file:'deck.html'}]};
test('native stored history prefixes normalize to resolvable chat slot links',()=>{
  for(const key of ['dashboard_chat-fixture','dashboard:chat-fixture','chat-fixture'])assert.equal(conversationLink(key),'/chat?sid=chat-fixture');
  for(const key of ['../secret','dashboard:','//evil.test',null])assert.equal(conversationLink(key),null);
});
test('unpublished app output variants are grouped and linked without reading or publishing files',async()=>{
  const calls=[],api={get:async path=>{calls.push(path);return {jobs:[job]};}};
  const result=await searchPresentationOutputs(api,'hbm');
  assert.equal(result.items.length,1);assert.equal(result.items[0].outputs.length,2);
  assert.match(result.items[0].outputs[0].url,/\/output\/pf_20261022_120000_abcd\/deck.html$/);
  assert.equal(result.items[0].evidenceLevel,'reference');assert.equal(result.coverage.status,'limited');
  assert.match(result.coverage.detail,/no per-account ownership proof/);
  assert.deepEqual(calls,['/api/apps/presentation-forge/state']);
  assert.equal(priorWorkURL(result.items[0].outputs[0].url),result.items[0].outputs[0].url);
});
test('catalog search excludes absent files, deleted jobs, invalid identities and content-only claims',async()=>{
  const api={get:async()=>({jobs:[{...job,deleted:true},{...job,jobId:'../escape'},{...job,outputs:[]},{...job,title:'Unrelated',brief:{sources:{topic:'Other'},script:'HBM'}}]})};
  assert.equal((await searchPresentationOutputs(api,'HBM')).items.length,0);
  assert.equal(priorWorkURL('/api/apps/presentation-forge/output/job/../secrets'),null);
});
test('session search is read-only, encodes the exact query and excludes ephemeral records',async()=>{
  const calls=[],api={get:async path=>{calls.push(path);return {sessions:[{key:'owned',title:'Earlier study'},{key:'temp',memory_mode:'temporary'},{key:'incog',memory_mode:'incognito'},{key:'../foreign'}]};}};
  const result=await searchAppSessions(api,'HBM & memory');
  assert.equal(result.items.length,1);assert.equal(result.items[0].url,'/chat?sid=owned');
  assert.match(result.coverage.detail,/current authenticated scope/);
  assert.deepEqual(calls,['/api/sessions/search?q=HBM+%26+memory&limit=20']);
});
test('denied and malformed sources stay unavailable, and one failure preserves other results',async()=>{
  const api={get:async path=>{if(path.startsWith('/api/sessions/'))throw Object.assign(Error('forbidden'),{status:403});return {jobs:[job]};}};
  const result=await findPriorWork(api,'HBM',{}, {includeAppSessions:true,includePresentationForge:true});
  assert.equal(result.items.length,1);assert.equal(result.coverage.find(c=>c.name==='Crew conversations').status,'unavailable');
  assert.equal(result.coverage.find(c=>c.name==='Past sessions').status,'unavailable');
  assert.equal((await searchPresentationOutputs({get:async()=>({error:'denied'})},'HBM')).coverage.status,'unavailable');
});
