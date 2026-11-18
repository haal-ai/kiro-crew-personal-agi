import test from 'node:test';
import assert from 'node:assert/strict';
import {readableHTML,readTopicReference,readSourceIds} from '../ui/read_topic_evidence.mjs';
test('partial read recovery keeps new and current links without reviving withdrawn or concurrently removed links',()=>{
  const current={sources:['live','revoked','added-elsewhere'],materials:[{id:'live'},{id:'revoked',withdrawn:true},{id:'added-elsewhere'}]};
  assert.deepEqual(readSourceIds(current,new Set(['captured-ok','live'])),['live','added-elsewhere','captured-ok']);
  assert.deepEqual(current.sources,['live','revoked','added-elsewhere'],'source history remains untouched');
});
test('HTML extraction never executes or treats scripts as evidence',()=>{
  assert.equal(readableHTML('<h1>Evidence</h1><script>bad()</script><style>hidden</style><p>A &amp; B</p>'),'Evidence\nA & B');
});
test('bounded persistent conversation includes only user and assistant text',async()=>{
  const api={get:async path=>path.startsWith('/api/sessions/search')?{sessions:[{key:'dashboard_chat-1',memory_mode:'persistent'}]}:[{role:'tool',content:'private tool payload'},{role:'user',content:'Question'},{role:'assistant',content:'Evidence'}]};
  const value=await readTopicReference(api,{key:'session:chat-1',title:'Study',url:'/chat?sid=chat-1'});
  assert.equal(value.text,'[user]\nQuestion\n\n[assistant]\nEvidence');assert.equal(value.coverage.truncated,false);assert.match(value.key,/^topic-read:[a-f0-9]{64}$/);
});
test('ephemeral or unavailable conversations and external URLs are not read',async()=>{
  let slots=0;const api={get:async path=>{if(path.startsWith('/api/chat'))slots++;return {sessions:[{key:'dashboard_chat-1',memory_mode:'temporary'}]};}};
  await assert.rejects(()=>readTopicReference(api,{key:'s',title:'Study',url:'/chat?sid=chat-1'}),/unavailable/);assert.equal(slots,0);
  await assert.rejects(()=>readTopicReference(api,{key:'s',url:'https://example.com'}),/separate explicit/);
});
test('Presentation Forge reads only exposed text originals and preserves partial coverage',async()=>{
  let requested;const api={get:async()=>({jobs:[{jobId:'pf_1',outputs:[{file:'deck.html'}]}]}),raw:async(path,options)=>{requested={path,options};return new Response('<p>'+ 'x'.repeat(25000)+'</p>',{headers:{'Content-Type':'text/html'}});}};
  const value=await readTopicReference(api,{key:'presentation-forge:pf_1',title:'Deck',url:'/presentation-forge'});
  assert.equal(requested.path,'/api/apps/presentation-forge/output/pf_1/deck.html');assert.equal(requested.options.method,'GET');assert.equal(value.coverage.truncated,true);assert.equal(value.text.length,24000);assert.equal(value.url,requested.path);
});
