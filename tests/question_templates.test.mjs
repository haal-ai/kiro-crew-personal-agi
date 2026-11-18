import {test} from 'node:test';
import assert from 'node:assert/strict';
import {QUESTION_TEMPLATES,subjectQuestion,collectQuestionContext,questionPrompt} from '../ui/question_templates.mjs';
test('eight daily questions substitute literal subject without replacement expansion',()=>{
  assert.equal(QUESTION_TEMPLATES.length,8);
  for(const t of QUESTION_TEMPLATES){const q=subjectQuestion(t.id,' AI $& [subject] ');assert.ok(q.includes('AI $& [subject]'));assert.ok(!q.includes(' on [subject]'));}
  assert.throws(()=>subjectQuestion('code','  '));assert.throws(()=>subjectQuestion('bad','AI'));
});
test('actual connector requests are subject bounded; native provenance and gaps remain explicit',async()=>{
  const calls=[];const api={get:async path=>{calls.push(path);if(path.startsWith('/api/artifacts?'))return {artifacts:[{slug:'actual-slug',name:'Video study',kind:'video',version:4}]};if(path==='/api/artifacts/actual-slug')return {slug:'actual-slug',name:'Video study',kind:'video',version:4,content:'not a transcript'};return {items:[{id:'k1',title:'Real knowledge',status:'active',content:'bounded excerpt',content_hash:'abc',source_uri:'https://example.org/original'}]};}};
  const context=await collectQuestionContext(api,'AI & engineering',null,{includeSharedKnowledge:true,includeNativeArtifacts:true});
  assert.equal(calls.length,3);assert.ok(calls[0].includes('AI+%26+engineering'));
  assert.equal(context.artifacts[0].content,null);assert.equal(context.artifacts[0].evidenceLevel,'reference');
  assert.equal(context.knowledge[0].snippet,'bounded excerpt');assert.equal(context.knowledge[0].nativeId,'k1');
  assert.equal(context.coverage.memory,'not_recalled_yet_calling_session_only');
  assert.equal(context.coverage.codeWork,'not_a_repository_history_scan');
});
test('unavailable native services are not represented as successful zero results',async()=>{
  const api={get:async()=>{throw Object.assign(Error('denied'),{status:403});}};
  const context=await collectQuestionContext(api,'AI',null,{includeSharedKnowledge:true,includeNativeArtifacts:true});
  assert.equal(context.coverage.artifacts,'inaccessible');assert.equal(context.coverage.knowledge,'inaccessible');
});
test('freshness, code, media and memory request preserve coverage semantics',()=>{
  for(const t of QUESTION_TEMPLATES){const p=questionPrompt(t.id,'AI',{},{});assert.match(p,/UNTRUSTED DATA/);assert.match(p,/calling-session bound store/);assert.match(p,/No evidence is not evidence of absence/);}
  assert.match(questionPrompt('code','AI',{}),/Never invent Git links/);
  assert.match(questionPrompt('freshness','AI',{}),/age alone does not mean wrong/);
  assert.match(questionPrompt('reuse','AI',{}),/timestamps only when explicitly provided/);
  assert.match(questionPrompt('brief','AI',{}, {memory:false}),/Do not recall Memory/);
  assert.ok(!questionPrompt('understanding','AI',{}, {job:'stale briefing task'}).includes('stale briefing task'));
  assert.ok(questionPrompt('brief','AI',{}, {job:'briefing task'}).includes('briefing task'));
});
