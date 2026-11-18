import test from 'node:test';import assert from 'node:assert/strict';
import {initialCaptureStep,initializationActive,captureBatches} from '../ui/initialization.mjs';
const revision='a'.repeat(64),memory=(id,patch={})=>({kind:'fact',id:'m'+id,key:'memory '+id,text:'A saved fact '+id,revision,metadata:{status:'active'},...patch});
async function sweep(api,config,cursor=null){const items=[],steps=[];for(let i=0;i<100;i++){const step=await initialCaptureStep(api,config,cursor);items.push(...step.items);steps.push(step);cursor=JSON.parse(JSON.stringify(step.cursor));if(step.done)return {items,steps,cursor};}throw Error('Fixture sweep did not finish');}
test('one pass captures artifacts, permitted conversations and every bounded memory page using stable identities',async()=>{
 const calls=[],records=Array.from({length:53},(_,i)=>memory(i)),sessions=[{key:'dashboard:chat-one',title:'First chat'},{key:'dashboard_personal-hub-brain-worker',title:'Internal'},{key:'dashboard:private',memory_mode:'incognito'}];
 const api={get:async path=>{calls.push(path);const url=new URL(path,'http://crew.test');if(path==='/api/artifacts')return [{slug:'a'},{slug:'binary'}];if(path==='/api/artifacts/a')return {slug:'a',kind:'markdown',content:'Artifact facts',version:1};if(path==='/api/artifacts/binary')return {slug:'binary',kind:'image',content:'raw'};if(url.pathname==='/api/sessions')return {sessions,total:sessions.length,has_more:false};if(url.pathname==='/api/sessions/dashboard%3Achat-one')return [{role:'user',content:'Question'},{role:'assistant',content:'Answer'}];if(path==='/api/memory/stores')return {stores:[{name:'default'},{name:'mate',owner_member:'Architect'}]};if(url.pathname==='/api/memory/records'){const rows=url.searchParams.get('store')==='mate'?[memory(0)]:records,offset=Number(url.searchParams.get('offset')),limit=Number(url.searchParams.get('limit'));assert.ok(limit<=24);return {entries:rows.slice(offset,offset+limit),total:rows.length,has_more:offset+limit<rows.length};}throw Error('Unexpected source '+path);}};
 const result=await sweep(api,{artifacts:true,sessions:true,memories:true});assert.equal(result.items.length,56);assert.equal(new Set(result.items.map(i=>i.key)).size,56);assert.equal(result.cursor.counts.skipped,1);assert.equal(result.cursor.counts.errors,0);assert.equal(result.cursor.memory_index,2);assert.equal(result.cursor.memory_totals.default.visited,53);assert.equal(result.cursor.memory_totals.mate.visited,1);
 assert.equal(calls.some(path=>path.includes('brain-worker')||path.includes('private')),false);assert.ok(result.steps.every(step=>step.items.length<=24));assert.ok(result.steps.every(step=>step.cursor.checkpoint>0));assert.equal(result.steps.at(-1).coverage[0].status,'partial','unread binary/profile scope stays explicit');
});
test('a saved cursor resumes without repeating already captured source identities',async()=>{
 const api={get:async path=>path==='/api/artifacts'?Array.from({length:30},(_,i)=>({slug:'a'+i})):{slug:path.split('/').at(-1),kind:'text',content:'Source',version:1}};
 let first=await initialCaptureStep(api,{artifacts:true,sessions:false,memories:false});first=await initialCaptureStep(api,{},first.cursor);assert.equal(first.items.length,24);assert.equal(first.cursor.artifact_index,24);
 const resumed=await sweep(api,{},JSON.parse(JSON.stringify(first.cursor)));assert.equal(resumed.items.length,6);assert.equal(resumed.cursor.artifact_index,30);assert.equal(resumed.cursor.counts.read,30);
});
test('source failures remain partial coverage and never become successful empty knowledge',async()=>{
 const api={get:async path=>{if(path==='/api/artifacts')return [{slug:'a'}];if(path==='/api/artifacts/a')throw Error('Denied');if(path==='/api/memory/stores')throw Object.assign(Error('Owner needed'),{status:403});throw Error('Unexpected');}};
 const result=await sweep(api,{artifacts:true,sessions:false,memories:true});assert.equal(result.items.length,0);assert.equal(result.cursor.counts.errors,2);assert.equal(result.steps.at(-1).coverage[0].status,'partial');assert.ok(result.cursor.gaps.some(g=>g.includes('Saved memory catalogue')));
});
test('conversation catalog identity is frozen before reading message bodies and ephemeral sessions stay out',async()=>{
 const calls=[];const api={get:async path=>{calls.push(path);if(path.startsWith('/api/sessions?'))return {sessions:[{key:'dashboard:stable',title:'Saved title'}],total:1,has_more:false};return [{role:'assistant',content:'Retained content'}];}};
 const manifest=await initialCaptureStep(api,{artifacts:false,sessions:true,memories:false});assert.equal(manifest.cursor.phase,'sessions');assert.deepEqual(manifest.cursor.session_rows.map(r=>r.key),['dashboard:stable']);const done=await initialCaptureStep(api,{},manifest.cursor);assert.equal(done.items[0].title,'Saved title');assert.equal(calls.filter(p=>p.startsWith('/api/sessions?')).length,1);
});
test('retired memory rows are skipped and a named store cannot poison progress objects',async()=>{
 const api={get:async path=>path==='/api/memory/stores'?{stores:[{name:'__proto__'}]}:{entries:[memory('old',{metadata:{status:'expired'}}),memory('live')],total:2,has_more:false}};
 const result=await sweep(api,{artifacts:false,sessions:false,memories:true});assert.equal(result.items.length,1);assert.equal(result.cursor.counts.skipped,1);assert.ok(Object.hasOwn(result.cursor.memory_totals,'__proto__'));assert.equal(result.cursor.memory_totals.__proto__.visited,2);
});
test('aborted reads never mutate the supplied checkpoint or return a partial source transaction',async()=>{
 const controller=new AbortController(),api={get:async()=>{controller.abort();throw Object.assign(Error('Aborted'),{name:'AbortError'});}};
 const cursor={version:1,phase:'artifacts_catalog',gaps:[],counts:{visited:0,read:0,skipped:0,errors:0},artifact_slugs:[]};const before=JSON.stringify(cursor);await assert.rejects(initialCaptureStep(api,{},cursor,{signal:controller.signal}));assert.equal(JSON.stringify(cursor),before);
});
test('initialization activity distinguishes ongoing collection from a paused or complete run',()=>{for(const status of ['collecting','running','stopping'])assert.equal(initializationActive({status}),true);for(const status of ['paused','stopped','completed','exhausted','failed'])assert.equal(initializationActive({status}),false);});

test("capture transactions remain bounded by encoded bytes even for Unicode sources",()=>{const items=Array.from({length:24},(_,id)=>({key:"source-"+id,text:"🎓".repeat(12000)}));const batches=captureBatches(items);assert.ok(batches.length>1);assert.equal(batches.flat().length,24);assert.ok(batches.every(batch=>new TextEncoder().encode(JSON.stringify(batch)).length<=700000));});

test("the backend empty initial cursor starts a new resumable sweep",async()=>{const first=await initialCaptureStep({get:async()=>[]},{artifacts:true,sessions:false,memories:false},{});assert.equal(first.done,true);assert.equal(first.cursor.version,1);assert.equal(first.cursor.checkpoint,1);});
