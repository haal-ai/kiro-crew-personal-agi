import test from 'node:test';import assert from 'node:assert/strict';
import {artifactItem,sessionItem,captureNativeSources,selectBatch,clusterTree,visibleLinks,improvementCounts,shouldOrganise,artifactProvenance,knowledgeMap,sourceProvenance,displayAnswer,TEXT_LIMIT} from '../ui/brain_sources.mjs';
test('readable artifact capture strips active content and preserves its exact version and partial coverage',()=>{
 const item=artifactItem({slug:'lesson',name:'Training',kind:'html',version:9,content:'<script>secret runtime</script><style>.bad{}</style><h1>Model weights</h1><p>'+('e'.repeat(TEXT_LIMIT))+'</p>'});
 assert.equal(item.revision,'9');assert.equal(item.url,'/artifacts/lesson');assert.equal(item.origin.truncated,true);assert.equal(item.text.length,TEXT_LIMIT);assert.ok(!item.text.includes('secret runtime'));assert.equal(artifactItem({slug:'m',kind:'image',content:'binary'}),null);
});
test('conversation evidence includes human/assistant text only and excludes temporary scope',()=>{
 const rows=[{role:'system',content:'system instruction'},{role:'tool',content:'private tool output'},{role:'user',content:'Question'},{role:'assistant',content:'Evidence answer',ts:'2026-11-06'}];
 assert.equal(sessionItem({key:'dashboard:chat-1',memory_mode:'temporary'},rows),null);
 const item=sessionItem({key:'dashboard:chat-1',title:'Study'},rows);assert.equal(item.url,'/chat?sid=chat-1');assert.ok(item.text.includes('Evidence answer'));assert.ok(!item.text.includes('instruction'));assert.ok(!item.text.includes('private tool'));assert.equal(item.origin.native_id,'dashboard:chat-1');
});
test('rotating batches eventually inspect the catalogue and wrap without changing input order',()=>{
 const rows=['a','b','c','d','e'];let offset=0,seen=[];for(let i=0;i<3;i++){const batch=selectBatch(rows,offset,2);seen.push(...batch.rows);offset=batch.next;}assert.deepEqual(seen,rows);assert.equal(offset,0);assert.deepEqual(rows,['a','b','c','d','e']);assert.equal(selectBatch([],9,2).next,0);
});
test('a missing API grant stays unavailable rather than an empty successful capture',async()=>{
 const r=await captureNativeSources({get:async()=>{throw Object.assign(Error('forbidden'),{status:403});}},{artifacts:true,sessions:false,max_items_per_run:40});assert.deepEqual(r.items,[]);assert.equal(r.coverage[0].status,'unavailable');assert.match(r.coverage[0].detail,/Permission/);
});
test('bounded source capture carries durable offsets, filters private sessions, and never launches a model',async()=>{
 const paths=[];const api={get:async path=>{paths.push(path);if(path==='/api/artifacts')return {artifacts:[{slug:'a'},{slug:'b'},{slug:'c'}]};if(path.startsWith('/api/artifacts/'))return {slug:path.split('/').at(-1),kind:'markdown',name:'Source',content:'Actual evidence',version:2};if(path.startsWith('/api/sessions?'))return {sessions:[{key:'dashboard:one',title:'Allowed'},{key:'dashboard:secret',memory_mode:'incognito'}],total:6,has_more:true};if(path.includes('dashboard%3Aone'))return [{role:'assistant',content:'Existing answer',ts:'2026-11-06'}];throw Error('Unexpected API '+path);}};
 const r=await captureNativeSources(api,{max_items_per_run:4,native_cursor:{artifacts:1,sessions:2}});assert.equal(r.items.length,3,'two artifacts and the permitted session fit their source budgets');assert.equal(r.coverage[0].remaining,1);assert.deepEqual(r.cursor,{artifacts:0,sessions:4});assert.ok(!paths.some(p=>p.includes('secret')));assert.ok(paths.every(p=>!p.includes('/api/chat')));assert.ok(paths.find(p=>p.startsWith('/api/sessions?')).includes('exclude_incognito=1'));
});
test('a one-item limit cannot advance a session cursor whose evidence is discarded',async()=>{
 let sessionRead=false;const api={get:async p=>{if(p.startsWith('/api/sessions'))sessionRead=true;return p==='/api/artifacts'?[{slug:'a'}]:{slug:'a',name:'A',kind:'markdown',content:'text',version:1};}};const r=await captureNativeSources(api,{max_items_per_run:1,native_cursor:{sessions:9}});assert.equal(r.items.length,1);assert.equal(sessionRead,false);assert.equal(r.cursor.sessions,9);assert.equal(r.coverage.at(-1).status,'deferred');
});
test('two-level tree preserves real cluster identities and does not invent links for similar names',()=>{
 const rows=[{id:'a',title:'Inference',parent_id:null},{id:'b',title:'Memory',parent_id:'a'},{id:'c',title:'Roadmap',parent_id:null}];assert.deepEqual(clusterTree(rows).map(c=>[c.id,c.children.map(x=>x.id)]),[['a',['b']],['c',[]]]);assert.deepEqual(visibleLinks([],rows),[]);
 const links=visibleLinks([{id:'ok',from_id:'a',to_id:'c',score:.72},{id:'missing',from_id:'a',to_id:'no',score:1},{id:'self',from_id:'b',to_id:'b',score:1}],rows);assert.deepEqual(links.map(l=>l.id),['ok']);assert.equal(links[0].score,.72);
});
test('daily improvement counts come only from recorded values and preserve zero',()=>{
 const c=improvementCounts({counts:{new:3,updated:0,archived:1,clusters:2,links:4}});assert.equal(c.find(x=>x.key==='new').value,3);assert.equal(c.find(x=>x.key==='updated').value,0);assert.equal(c.find(x=>x.key==='unchanged').value,0);
});

test('automatic refreshes avoid model calls for unchanged evidence but process new or saved unanalyzed revisions',()=>{
 const item={id:'a',status:'active',text:'Evidence',fingerprint:'v2',analyzed_fingerprint:'v2'};
 const state={items:[item],reports:[{id:'done'}]};
 assert.equal(shouldOrganise(state,{counts:{unchanged:3}}),false);
 assert.equal(shouldOrganise(state,{counts:{new:1}}),true);
 assert.equal(shouldOrganise(state,{counts:{updated:1}}),true);
 assert.equal(shouldOrganise({...state,items:[{...item,analyzed_fingerprint:'v1'}]},{}),true);
 assert.equal(shouldOrganise({...state,items:[{...item,status:'archived',analyzed_fingerprint:'v1'}]},{}),false);
 assert.equal(shouldOrganise({items:[item],reports:[]},{},{initial:true}),true);
 assert.equal(shouldOrganise({items:[],reports:[]},{},{initial:true}),true);
 assert.equal(shouldOrganise(state,{},{manual:true}),true);
});

test('withdrawn clusters and invalidated relationships remain out of the current knowledge map',()=>{
 const clusters=[{id:'a'},{id:'b'},{id:'archived',status:'archived'}];
 assert.deepEqual(clusterTree(clusters).map(c=>c.id),['a','b']);
 const links=['active','needs_refresh','archived','invalidated','inactive'].map(status=>({id:status,from_id:'a',to_id:'b',score:.8,status}));
 links.push({id:'archived-target',from_id:'a',to_id:'archived',score:.9});
 assert.deepEqual(visibleLinks(links,clusters).map(l=>l.id),['active']);
});

test('generated artifacts retain registry handles as provenance without invoking them',()=>{
 assert.deepEqual(artifactProvenance({slug:'deck',version:4,content:'<a href="/api/apps/presentation-forge/output/job-1/deck.html">Deck</a>'}),{artifact_slug:'deck',native_id:'deck',artifact_version:4,source_timestamp:null,app:'presentation-forge',registry_id:'job-1'});
 const origin=artifactProvenance({slug:'training',content:'[Video](/api/apps/traincast/jobs/abc_23/files/video.mp4)'});
 assert.equal(origin.app,'traincast');assert.equal(origin.registry_id,'abc_23');assert.equal(origin.generation_url,undefined);
});

test('knowledge maps use only recorded hierarchy and active scored links, fit the available width, and disclose bounded views',()=>{
 const clusters=Array.from({length:8},(_,n)=>({id:'r'+n,title:'Topic '+n,parent_id:null,item_ids:[]}));
 clusters.push({id:'child',title:'Subtopic',parent_id:'r7',status:'needs_refresh',item_ids:['i']});
 const links=[{id:'known',from_id:'r7',to_id:'child',status:'active',score:.84},{id:'missing',from_id:'r7',to_id:'no',score:1},{id:'old',from_id:'r7',to_id:'child',status:'needs_refresh',score:1}];
 const map=knowledgeMap(clusters,links,{width:320,selected:'child'});
 assert.equal(map.shownRoots,4);assert.equal(map.total,8);assert.ok(map.nodes.some(node=>node.id==='child'));assert.equal(map.nodes.find(node=>node.id==='child').status,'needs_refresh');assert.deepEqual(map.edges.map(edge=>edge.id),['known']);
 for(const node of map.nodes){assert.ok(node.x-node.width/2>=0);assert.ok(node.x+node.width/2<=320);assert.ok(node.y+node.height/2<map.height);}
 const focused=knowledgeMap(clusters,links,{width:900,filter:'Subtopic'});assert.equal(focused.shownRoots,1);assert.deepEqual(focused.hierarchy.map(edge=>[edge.from.id,edge.to.id]),[['r7','child']]);
 assert.equal(knowledgeMap(clusters,links,{threshold:.9,selected:'child'}).edges.length,0);
});

test('source provenance exposes actual generator handles and snapshot counts without inventing an owning app',()=>{
 assert.deepEqual(sourceProvenance({origin:{registry:{app_id:'traincast',job_id:'job1'}},revision:'6',version_count:3}),{app:'traincast',registry_id:'job1',version:'6',snapshots:3});
 assert.equal(sourceProvenance({title:'Presentation Forge training'}).app,null);assert.equal(sourceProvenance({origin:{app:'javascript:bad'}}).app,null);
});

test('automatic knowledge and maintenance chats never become evidence, while other application conversations remain eligible',()=>{
 const transcript=[{role:'user',content:'Real user work',ts:'2026-11-06'}];
 for(const key of ['personal-hub-brain-123','dashboard:personal-hub-brain-123','dashboard_personal-hub-maint-456'])assert.equal(sessionItem({key},transcript),null);
 assert.ok(sessionItem({key:'dashboard:vwe-user-session'},transcript));assert.ok(sessionItem({key:'dashboard:personal-hub-user-work'},transcript));
});

test("answer source numbers follow the validated citation order",()=>{const a="bi_"+"a".repeat(24),b="bi_"+"b".repeat(24);assert.equal(displayAnswer("Claim ["+a+"; "+b+"]",[{id:b},{id:a}]),"Claim [2; 1]");});
test('artifacts deleted or archived in Kiro Crew are withdrawn, others are kept',async()=>{
 const api={get:async path=>path==='/api/artifacts'?{artifacts:[{slug:'live',name:'Live'},{slug:'old',name:'Old',archived:true}]}:{slug:'live',name:'Live',kind:'markdown',version:1,content:'Live text'}};
 const known=[{key:'artifact:live',kind:'artifact',status:'active'},{key:'artifact:old',kind:'artifact',status:'active',title:'Old'},{key:'artifact:deleted',kind:'artifact',status:'active'},{key:'artifact:done',kind:'artifact',status:'archived'}];
 const r=await captureNativeSources(api,{artifacts:true,sessions:false,max_items_per_run:10},{knownItems:known});
 const withdrawn=r.items.filter(i=>i.status==='withdrawn').map(i=>i.key).sort();
 assert.deepEqual(withdrawn,['artifact:deleted','artifact:old']);
 assert.equal(r.coverage.find(c=>c.source==='Artifacts').withdrawn,2);
});
test('only new or changed artifacts are read, newest first, up to 40',async()=>{
 const catalog=Array.from({length:60},(_,i)=>({slug:'a'+i,name:'A'+i,kind:'markdown',version:1,updated_at:'2026-01-'+String(10+(i%20)).padStart(2,'0')}));
 catalog.push({slug:'brand-new',name:'New',kind:'html',version:1,updated_at:'2026-11-10'},{slug:'a3',name:'Changed',kind:'markdown',version:2,updated_at:'2026-11-09'},{slug:'pic',name:'Image',kind:'image',version:1,updated_at:'2026-11-11'});
 const read=[];const api={get:async path=>{if(path==='/api/artifacts')return {artifacts:catalog};const slug=decodeURIComponent(path.split('/').pop());read.push(slug);return {slug,name:slug,kind:'markdown',version:1,content:'Text '+slug};}};
 const known=catalog.filter(a=>!['brand-new','pic'].includes(a.slug)&&Number(a.slug.slice(1))<50).map(a=>({key:'artifact:'+a.slug,kind:'artifact',status:'active',revision:'1'}));
 const r=await captureNativeSources(api,{artifacts:true,sessions:false,max_items_per_run:6},{knownItems:known});
 assert.deepEqual(read.slice(0,2),['brand-new','a3']);assert.ok(!read.includes('pic'),'binary kinds are not opened');
 assert.equal(read.length,6,'the source limit also bounds actual artifact reads');assert.ok(!read.includes('a4'));
 const c=r.coverage.find(x=>x.source==='Artifacts');assert.equal(c.remaining,6);
 const many=Array.from({length:50},(_,i)=>({slug:'n'+i,kind:'text',version:1}));read.length=0;
 const r2=await captureNativeSources({get:async p=>p==='/api/artifacts'?many:(read.push(p),{slug:p.split('/').pop(),kind:'text',version:1,content:'x'})},{artifacts:true,sessions:false},{knownItems:[]});
 assert.equal(read.length,40);assert.equal(r2.coverage[0].remaining,10);
});

test('folder moves and renames are captured without reading unchanged document content',async()=>{
 const calls=[],catalog=[{slug:'a',name:'Study',kind:'html',version:1,folder_id:'child'}];
 let folders=[{id:'root',name:'Local AI',parent_id:''},{id:'child',name:'Benchmarks',parent_id:'root'}];
 const api={get:async p=>{calls.push(p);if(p==='/api/artifacts')return {artifacts:catalog};
  if(p==='/api/artifact-folders')return {folders};throw Error('Unchanged content must not be fetched');}};
 const known=[{key:'artifact:a',title:'Study',kind:'artifact',revision:'1',status:'active'}];
 const first=await captureNativeSources(api,{artifacts:true,sessions:false},{knownItems:known});
 assert.deepEqual(first.locations,[{key:'artifact:a',revision:'1',location:{folder_id:'child',lineage:[
  {id:'root',name:'Local AI'},{id:'child',name:'Benchmarks'}]}}]);
 known[0].location=first.locations[0].location;
 assert.equal((await captureNativeSources(api,{artifacts:true,sessions:false},{knownItems:known})).locations.length,0);
 folders=[{id:'child',name:'Published benchmarks',parent_id:''}];
 const moved=await captureNativeSources(api,{artifacts:true,sessions:false},{knownItems:known});
 assert.deepEqual(moved.locations[0].location,{folder_id:'child',lineage:[{id:'child',name:'Published benchmarks'}]});
 assert.ok(calls.every(p=>['/api/artifacts','/api/artifact-folders'].includes(p)));
});

test('new content and metadata-only updates share the backend library-position bound',async()=>{
 const catalog=Array.from({length:505},(_,n)=>({slug:'a'+n,name:'A'+n,kind:'text',version:n<14?2:1,folder_id:'f'}));
 const api={get:async p=>p==='/api/artifacts'?catalog:p==='/api/artifact-folders'?{folders:[{id:'f',name:'Studies',parent_id:''}]}:catalog.find(a=>p.endsWith('/'+a.slug))};
 const reader={get:async p=>{const row=await api.get(p);return p.startsWith('/api/artifacts/')?{...row,content:'Evidence'}:row;}};
 const known=catalog.map(a=>({key:'artifact:'+a.slug,title:a.name,kind:'artifact',status:'active',revision:'1'}));
 const result=await captureNativeSources(reader,{artifacts:true,sessions:false,max_items_per_run:40},{knownItems:known});
 assert.equal(result.items.filter(i=>i.location).length+result.locations.length,500);
 assert.equal(result.coverage.find(c=>c.source==='Artifact folders').remaining,5);
});
