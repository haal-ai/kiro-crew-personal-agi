import test from 'node:test';import assert from 'node:assert/strict';
import {captureMemories,memoryItem,sourceSession} from '../ui/memory_sources.mjs';
import {captureNativeSources} from '../ui/brain_sources.mjs';
const revision='a'.repeat(64),store={name:'mate-architect',owner_member:'Architect'};
const row=(id='one',patch={})=>({kind:'fact',id,key:'Inference memory',text:'KV cache uses GPU memory.',revision,metadata:{status:'active',subject:'Inference memory',source_ref:'dashboard:chat-123#message:4: Saved statement',pending_conflicts:1},...patch});
const catalog=(stores=[store])=>({stores,active:'default'});
const page=(entries,total=entries.length,has_more=false)=>({entries,total,has_more});
const known=async record=>({...await memoryItem(store,record),id:'saved',version_count:1});
test('memory identity binds store, kind and long exact ID while origin retains revision and lineage',async()=>{
 const record=row('x'.repeat(512)),a=await memoryItem(store,record),b=await memoryItem({...store,name:'another'},record),c=await memoryItem(store,{...record,kind:'episode'});
 assert.notEqual(a.key,b.key);assert.notEqual(a.key,c.key);assert.equal(a.key.length,71);assert.equal(a.origin.memory_record_id.length,512);
 assert.equal(a.origin.owner_member,'Architect');assert.equal(a.origin.source_session,'chat-123');assert.equal(a.origin.memory_conflicts,1);assert.equal(a.revision,revision);assert.ok(a.url.includes('view=memory'));
 assert.equal(sourceSession({metadata:{source_ref:'unverified claim without a session'}}),'');assert.equal(sourceSession({source:'conversation:dashboard:dashboard_chat-123#message:1'}),'chat-123');
});
test('retirement, validity and unreadable source handling never fabricate active evidence',async()=>{
 assert.equal((await memoryItem(store,row('x',{metadata:{status:'superseded'}}))).status,'archived');
 assert.equal((await memoryItem(store,row('x',{metadata:{status:'active',valid_until:'2020-01-01'}}))).text,'');
 await assert.rejects(memoryItem(store,row('x',{content_redacted:true})));await assert.rejects(memoryItem(store,row('x',{revision:'invented'})));
});
test('owner grant refusal leaves known memories intact and cursors unchanged',async()=>{
 const cfg={memory_cursor:{store_name:store.name,offset:3,refresh_offset:0,pages:{}}},old=await known(row());
 const api={get:async()=>{throw Object.assign(Error('Denied'),{status:403});}};
 const result=await captureMemories(api,cfg,{limit:4,knownItems:[old]});assert.deepEqual(result.items,[]);assert.deepEqual(result.cursor,cfg.memory_cursor);assert.equal(result.coverage[0].status,'unavailable');
});
test('stores rotate fairly while retaining independent page offsets and safe opaque names',async()=>{
 const stores=[store,{name:'__proto__',owner_member:'Other'}],calls=[];
 const api={get:async path=>{calls.push(path);if(path==='/api/memory/stores')return catalog(stores);return page([row()],3,true);}};
 let cfg={memory_cursor:{store_name:store.name,offset:0,refresh_offset:0,pages:{}}};
 const first=await captureMemories(api,cfg,{limit:1});assert.equal(first.cursor.store_name,'__proto__');assert.equal(first.cursor.pages[store.name].offset,1);
 cfg={memory_cursor:first.cursor};const second=await captureMemories(api,cfg,{limit:1});assert.equal(second.cursor.store_name,store.name);assert.equal(second.cursor.pages['__proto__'].offset,1);assert.ok(Object.hasOwn(second.cursor.pages,'__proto__'));
 const third=await captureMemories(api,{memory_cursor:second.cursor},{limit:1});assert.ok(calls.at(-1).includes('offset=1'));assert.equal(third.cursor.pages[store.name].offset,2);
});
test('an inaccessible store does not starve another store or discard proven removed-store tombstones',async()=>{
 const removed=await known(row());removed.origin.memory_store='retired-mate';
 const stores=[store,{name:'second'}];const api={get:async path=>{if(path==='/api/memory/stores')return catalog(stores);throw Error('Unavailable');}};
 const result=await captureMemories(api,{memory_cursor:{store_name:store.name,pages:{}}},{limit:4,knownItems:[removed]});assert.equal(result.cursor.store_name,'second');assert.equal(result.items.length,1);assert.equal(result.items[0].status,'archived');assert.equal(result.coverage[0].status,'partial');
});
test('exact read refresh archives only authoritative missing identities and keeps original revision',async()=>{
 const one=await known(row('one')),two=await known(row('two'));let body;
 const api={get:async path=>path==='/api/memory/stores'?catalog():page([]),post:async(path,data)=>{assert.ok(path.startsWith('/api/memory/records/refresh?'));body=data;return {entries:[row('one',{revision:'b'.repeat(64)})],missing:[{kind:'fact',id:'two'}]};}};
 const result=await captureMemories(api,{}, {limit:4,knownItems:[one,two]});assert.equal(body.items.length,2);assert.equal(result.items.find(x=>x.key===two.key).status,'archived');assert.equal(result.items.find(x=>x.key===one.key).revision,'b'.repeat(64));assert.equal(two.status,'active');
});
test('foreign refresh rows, denied reads and empty pages cannot imply withdrawal',async()=>{
 const old=await known(row());let foreign=true;
 const api={get:async path=>path==='/api/memory/stores'?catalog():page([]),post:async()=>{if(foreign)return {entries:[],missing:[{kind:'fact',id:'foreign'}]};throw Error('Unavailable');}};
 for(const mode of [true,false]){foreign=mode;const result=await captureMemories(api,{}, {limit:2,knownItems:[old]});assert.equal(result.items.length,0);assert.equal(result.coverage[0].errors,1);}
});
test('single-slot maintenance limitation and empty catalogues are explicit',async()=>{
 const old=await known(row());const api={get:async path=>path==='/api/memory/stores'?catalog():page([row()])};
 const result=await captureMemories(api,{}, {limit:1,knownItems:[old]});assert.equal(result.coverage[0].status,'partial');assert.ok(result.coverage[0].detail.includes('deferred'));
 const empty=await captureMemories({get:async()=>catalog([])}, {},{limit:3,knownItems:[old]});assert.equal(empty.coverage[0].status,'unavailable');assert.equal(empty.items.length,0);
});
test('combined native capture shares a bounded budget and returns the separate durable memory cursor',async()=>{
 const api={get:async path=>{if(path==='/api/artifacts')return [];if(path.startsWith('/api/sessions?'))return {sessions:[],total:0,has_more:false};if(path==='/api/memory/stores')return catalog();if(path.startsWith('/api/memory/records?'))return page([row()]);throw Error('Unexpected path');}};
 const result=await captureNativeSources(api,{memories:true,max_items_per_run:3});assert.equal(result.items.length,1);assert.equal(result.items[0].kind,'memory');assert.ok(result.memory_cursor);assert.equal(result.coverage.length,4);assert.ok(result.coverage.some(c=>c.source==='Artifact folders'));
});
test('abort does not publish a partial source transaction',async()=>{
 const controller=new AbortController();const api={get:async()=>{controller.abort();throw Object.assign(Error('Abort'),{name:'AbortError'});}};
 await assert.rejects(captureMemories(api,{}, {limit:3,signal:controller.signal}));
});
