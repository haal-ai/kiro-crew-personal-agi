import {test} from 'node:test';
import assert from 'node:assert/strict';
import {runToReview} from '../ui/progression.mjs';

function fixture({approval=false,existing=false,uncertain=false}={}){
  const run={id:'r',workflow:{id:'briefing'},sources:[],outputs:[],status:'running',launches:uncertain?{'0':{slot:'personal-hub-r-0'}}:{}},calls=[];
  const api={get:async p=>{calls.push(p);if(p.endsWith('/state'))return {runs:[run]};if(p.includes('/slots/'))return {messages:existing||calls.filter(p=>p==='/api/chat?ws=1').length?[{role:'assistant',content:'{"text":"[S:s@1] useful brief","citations":[{"id":"s","version":1}]}'}]:[],running:false,pending_approval:approval};return {turns:[]};},post:async(p,b)=>{calls.push(p);if(p.endsWith('/prompt'))return {slot:'personal-hub-r-0',prompt:'read only',stage:{kind:'draft'}};if(p.endsWith('/complete')){run.outputs.push(b.result);run.status='human_decision_pending';}return {model:b.model};}};
  return {api,calls,run};
}
test('run to review collects actual native response and stops before human decision',async()=>{
  const f=fixture();await runToReview(f.api,'r','existing-model',{pause:async()=>{},maxPolls:2});
  assert.equal(f.run.status,'human_decision_pending');assert.equal(f.run.outputs.length,1);assert.ok(!f.calls.some(p=>p.endsWith('/decision')));
});
test('reopen resumes existing settled conversation without resending',async()=>{
  const f=fixture({existing:true});await runToReview(f.api,'r','existing-model');assert.ok(!f.calls.includes('/api/chat?ws=1'));
});
test('native approval pauses automatic advancement',async()=>{
  const f=fixture({approval:true,existing:true});await assert.rejects(runToReview(f.api,'r','existing-model'),/approval/);assert.equal(f.run.outputs.length,0);
});
test('uncertain prior launch is not blindly sent again',async()=>{
  const f=fixture({uncertain:true});await assert.rejects(runToReview(f.api,'r','existing-model'),/outcome unknown/);assert.ok(!f.calls.includes('/api/chat?ws=1'));
});
