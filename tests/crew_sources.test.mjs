import {test} from 'node:test';
import assert from 'node:assert/strict';
import {normalizeArtifact,normalizeKnowledge,discoverArtifacts,readArtifact,searchKnowledge,memoryRecallTask,recallMemory,requestMemoryRecall,collectMemoryRecall,refreshLinkedReferences,normalizeMeetingSources,discoverMeetingSources,readMeetingSource,meetingResearchTask} from '../ui/crew_sources.mjs';

const artifact={slug:'study',name:'AI study',kind:'markdown',version:3,session_key:'dashboard:origin',updated_at:'2026-10-28',content:'A cited study.'};
const knowledge={id:'chunk',title:'Agent study',item_type:'document',status:'active',content:'A source excerpt',source_id:'selected',namespace:'engineering',content_hash:'native-hash',updated_at:'2026-10-28'};

test('discovery preserves native provenance without promoting metadata to analysis',async()=>{
  let called;
  const result=await discoverArtifacts({get:async(path,init)=>{called={path,init};return {artifacts:[artifact]};}},'AI study');
  assert.equal(new URL(called.path,'http://host').searchParams.get('q'),'AI study');
  assert.ok(called.init.signal instanceof AbortSignal);
  assert.deepEqual(result.items[0].scope,{authority:'host-api',originSession:'dashboard:origin'});
  assert.equal(result.items[0].version,3);
  assert.equal(result.items[0].evidenceLevel,'reference');
  assert.equal(result.items[0].content,null);
});
test('read uses native slug and extracts readable content only; video remains reference',async()=>{
  const result=await readArtifact({get:async path=>{assert.equal(path,'/api/artifacts/study');return artifact;}},{nativeId:'study',subject:'AI'});
  assert.equal(result.item.evidenceLevel,'extracted');assert.equal(result.item.subject,'AI');
  const video=normalizeArtifact({...artifact,kind:'video'},{content:true});
  assert.equal(video.evidenceLevel,'reference');assert.equal(video.content,null);assert.equal(video.transcript,null);
  assert.equal(normalizeArtifact({...artifact,version:undefined}).version,null);
});
test('Knowledge filters are encoded and foreign/withdrawn rows do not leak through',async()=>{
  let path;
  const result=await searchKnowledge({get:async p=>{path=p;return {items:[knowledge,{...knowledge,id:'withdrawn',status:'deleted'}],total:2};}},'agent & harness',{sourceId:'selected',namespace:'engineering',limit:2});
  const params=new URL(path,'http://host').searchParams;
  assert.equal(params.get('q'),'agent & harness');assert.equal(params.get('source_id'),'selected');assert.equal(params.get('namespace'),'engineering');assert.equal(params.get('status'),'active');
  assert.equal(result.items.length,1);assert.equal(result.items[0].version,'native-hash');assert.equal(result.items[0].snippet,knowledge.content);
  const foreign=await searchKnowledge({get:async()=>({items:[{...knowledge,source_id:'other'}]})},'agent',{sourceId:'selected'});
  assert.equal(foreign.status,'error');assert.deepEqual(foreign.items,[]);
  assert.equal(normalizeKnowledge({...knowledge,status:'withdrawn'}).snippet,'');
  assert.equal(normalizeKnowledge({...knowledge,item_type:'video'}).evidenceLevel,'reference');
  assert.equal(normalizeKnowledge({...knowledge,item_type:'video'}).snippet,'');
});
test('empty/oversized queries never reach host, result and limit bounds hold',async()=>{
  let calls=0;const api={get:async()=>{calls++;return {artifacts:Array.from({length:23},(_,i)=>({...artifact,slug:'study-'+i}))};}};
  for(const query of ['', '   ', 'x'.repeat(501), null]) assert.equal((await discoverArtifacts(api,query)).status,'error');
  assert.equal(calls,0);const found=await discoverArtifacts(api,'AI');assert.equal(found.items.length,20);assert.equal(found.truncated,true);
  const result=await searchKnowledge({get:async path=>{assert.equal(new URL(path,'http://h').searchParams.get('limit'),'20');return {items:[]};}},'AI',{limit:10000});assert.equal(result.status,'ready');
});
test('denied capability is distinct from empty success, missing, and a service failure',async()=>{
  const sdk=await discoverArtifacts({get:async()=>{throw Object.assign(Error('denied'),{name:'AppApiPermissionError'});}},'AI');
  assert.equal(sdk.status,'inaccessible');assert.equal(sdk.capability.available,false);
  for(const [status,expected] of [[403,'inaccessible'],[404,'missing'],[410,'missing'],[503,'error']]) {
    const found=await readArtifact({get:async()=>{throw Object.assign(Error('refused'),{status});}},{nativeId:'study'});assert.equal(found.status,expected);
  }
  assert.equal((await discoverArtifacts({},'AI')).error.code,'sdk_unavailable');
  assert.equal((await discoverArtifacts({get:async()=>({error:'failure'})},'AI')).status,'error');
});
test('selected refresh detects changed, withdrawn, inaccessible and missing sources',async()=>{
  const refs=[normalizeArtifact(artifact),normalizeKnowledge(knowledge),{...normalizeArtifact(artifact),nativeId:'gone'},{...normalizeArtifact(artifact),nativeId:'denied'}];
  const result=await refreshLinkedReferences({get:async path=>{
    if(path.endsWith('/gone'))throw Object.assign(Error(),{status:404});
    if(path.endsWith('/denied'))throw Object.assign(Error(),{status:403});
    if(path.includes('/knowledge/'))return {...knowledge,status:'withdrawn'};
    return {...artifact,version:4};
  }},refs);
  assert.deepEqual(result.items.map(x=>x.change),['changed','withdrawn','missing','inaccessible']);
  assert.ok(result.items.every(x=>x.derivativeStale && !x.usable));
  assert.equal(refs[0].version,3,'original reference remains pinned');
});
test('refresh does not mistake service failure for deletion; unknown versions stay stale',async()=>{
  const ref=normalizeArtifact(artifact);
  assert.equal((await refreshLinkedReferences({get:async()=>artifact},[ref])).items[0].change,'unchanged');
  assert.equal((await refreshLinkedReferences({get:async()=>{throw Error('offline');}},[ref])).items[0].change,'error');
  const unknown={...artifact,version:null,updated_at:null};
  assert.equal((await refreshLinkedReferences({get:async()=>unknown},[normalizeArtifact(unknown)])).items[0].change,'unknown');
  assert.equal((await refreshLinkedReferences({},Array(21).fill(ref))).status,'error');
});
test('Memory uses only existing host binding; never selects store or session identity',async()=>{
  const found=await recallMemory({get:async(path,init)=>{assert.equal(new URL(path,'http://h').searchParams.has('store'),false);assert.equal(init.headers,undefined);return {store:'',retrieval:{facts:[]}};}},'AI study decisions');
  assert.equal(found.status,'ready');assert.equal(found.scope.store,null);
  const unbound=await recallMemory({get:async()=>{throw Object.assign(Error('native refusal'),{status:400,body:'{"code":"missing_session_key"}'});}},'AI studies');
  assert.equal(unbound.status,'inaccessible');assert.equal(unbound.error.code,'missing_session_key');
  const task=memoryRecallTask('AI study decisions');assert.equal(task.status,'pending');assert.equal(task.scope.store,null);assert.deepEqual(task.arguments,{query:'AI study decisions'});
});
test('Memory fallback does not create slots, change modes or reuse earlier chat replies',async()=>{
  const calls=[];
  const api={get:async()=>({running:false,messages:[]}),post:async(path,body,init)=>{calls.push({path,body,init});return {ok:true};}};
  const task=await requestMemoryRecall(api,'personal-hub-memory-proof','AI study decisions');
  assert.equal(task.status,'pending');assert.equal(calls.length,1);assert.equal(calls[0].path,'/api/chat?ws=1');
  assert.equal(calls[0].body.memory_mode,undefined);assert.equal(calls[0].body.store,undefined);assert.ok(calls[0].init.signal);
  const old={role:'assistant',content:JSON.stringify({requestId:'old',tool:'memory_recall',status:'completed',text:'old',citations:[]})};
  assert.equal((await collectMemoryRecall({get:async()=>({running:false,messages:[old]})},task)).status,'pending');
  assert.equal((await collectMemoryRecall({get:async()=>({running:true})},task)).status,'running');
  const reply={requestId:task.requestId,tool:'memory_recall',status:'completed',text:'Narrow recall',citations:[{id:'native:fact',source:'bound store'}]};
  const result=await collectMemoryRecall({get:async()=>({running:false,messages:[old,{role:'user',content:task.prompt},{role:'assistant',content:JSON.stringify(reply)}]})},task);
  assert.equal(result.status,'needs_review');assert.equal(result.toolExecutionVerified,false);assert.equal(result.evidenceLevel,'reference');
});
test('busy or foreign slots cannot send a recall task; malformed replies cannot become memory',async()=>{
  let sent=0;const api={get:async()=>({running:true}),post:async()=>{sent++;}};
  assert.equal((await requestMemoryRecall(api,'personal-hub-busy','AI studies')).error.code,'native_slot_busy');
  assert.equal((await requestMemoryRecall(api,'other-app-slot','AI studies')).status,'error');assert.equal(sent,0);
  const task={...memoryRecallTask('AI studies'),slot:'personal-hub-test'};
  const result=await collectMemoryRecall({get:async()=>({messages:[{role:'user',content:task.prompt},{role:'assistant',content:task.requestId+' plausible prose'}]})},task);
  assert.equal(result.status,'error');
});
test('non-cooperative requests have a real deadline and cannot leave discovery pending',async t=>{
  t.mock.timers.enable({apis:['setTimeout']});
  const pending=discoverArtifacts({get:()=>new Promise(()=>{})},'AI studies');
  t.mock.timers.tick(20000);
  const result=await pending;
  assert.equal(result.status,'error');assert.equal(result.error.code,'timeout');
  t.mock.timers.reset();
});
test('native detail cannot replace a selected identity',async()=>{
  const wrong=await readArtifact({get:async()=>({...artifact,slug:'other'})},{nativeId:'study'});
  assert.equal(wrong.status,'error');
  const refreshed=await refreshLinkedReferences({get:async()=>({...knowledge,id:'other'})},[normalizeKnowledge(knowledge)]);
  assert.equal(refreshed.items[0].change,'error');assert.equal(refreshed.items[0].derivativeStale,true);
});

const meeting={event_id:'adhoc-2026-09-25',title:'AI engineering',started_at:'2026-09-25T07:00:00Z',status:'ended'};
const meetingTranscript={segments:[{id:'native-segment',timestamp:'2026-09-25T07:01:00Z',source:'speech',text:'Review the API contract.'}],next_cursor:142};
const meetingOutputs={outputs:{minutes:'# Minutes\n\nReview the API contract.',sketch:'<script>untrusted()</script>'},edits:{minutes:{stale:true}},tasks:[{id:'native-action',description:'Check API evidence',assignee:'Sam',review_status:'pending',status:'open'}]};
const meetingAgents=[{id:'minutes',widget_type:'markdown'},{id:'sketch',widget_type:'html'}];
function meetingApi({deniedTranscript=false,changed=false,missingAction=false}={}) {
  return {get:async path=>{
    if(path.endsWith('/agents'))return {agents:meetingAgents};
    if(path.endsWith('/transcript?cursor=0')){
      if(deniedTranscript)throw Object.assign(Error('denied'),{status:403});
      return meetingTranscript;
    }
    if(path.endsWith('/outputs'))return {...meetingOutputs,outputs:{...meetingOutputs.outputs,minutes:changed?'Changed minutes':meetingOutputs.outputs.minutes},tasks:missingAction?[]:meetingOutputs.tasks};
    if(path==='/api/apps/meetings/meetings')return {meetings:[meeting,{...meeting,event_id:'unrelated',title:'Other subject'}]};
    return {meta:meeting,live:null};
  }};
}
test('meeting discovery is metadata only and narrows the native list locally',async()=>{
  const result=await discoverMeetingSources(meetingApi(),'AI engineering');
  assert.equal(result.status,'ready');assert.equal(result.items.length,1);
  const ref=result.items[0];assert.equal(ref.nativeId,meeting.event_id);assert.equal(ref.evidenceLevel,'reference');
  assert.equal(ref.originSession,null);assert.equal(ref.version,null);assert.equal(ref.date,meeting.started_at);
});
test('meeting normalization preserves transcript ids, effective minutes, review state and separate sketch references',async()=>{
  const items=await normalizeMeetingSources(meeting,meetingTranscript,meetingOutputs,meetingAgents);
  const transcript=items.find(x=>x.sourceType==='meeting-transcript');
  assert.equal(transcript.nativeId,'native-segment');assert.equal(transcript.date,meetingTranscript.segments[0].timestamp);assert.equal(transcript.evidenceLevel,'extracted');
  const minutes=items.find(x=>x.nativeId==='minutes');assert.equal(minutes.content,meetingOutputs.outputs.minutes);assert.equal(minutes.editStale,true);assert.equal(minutes.independentlyVerified,false);
  const sketch=items.find(x=>x.nativeId==='sketch');assert.equal(sketch.content,null);assert.equal(sketch.evidenceLevel,'reference');
  const action=items.find(x=>x.sourceType==='meeting-action');assert.equal(action.reviewStatus,'pending');assert.equal(action.assignee,'Sam');assert.equal(action.version,null);
  assert.equal((await normalizeMeetingSources(meeting,{segments:[],next_cursor:0},null))[0].transcriptAvailability,'empty');
  assert.equal(normalizeArtifact({...artifact,kind:'video'}).transcriptionRequired,true);
});
test('selected meeting read and refresh handle partial access, edits and disappeared actions',async()=>{
  const result=await readMeetingSource(meetingApi(),{nativeId:meeting.event_id,subject:'Selected engineering meeting'});
  assert.equal(result.status,'ready');assert.ok(result.items.every(x=>x.subject==='Selected engineering meeting'));
  const minutes=result.items.find(x=>x.nativeId==='minutes');
  assert.equal((await refreshLinkedReferences(meetingApi({changed:true}),[minutes])).items[0].change,'changed');
  assert.equal((await refreshLinkedReferences(meetingApi(),[minutes])).items[0].change,'unchanged');
  const partial=await readMeetingSource(meetingApi({deniedTranscript:true}),result.items[0]);assert.equal(partial.status,'partial');assert.equal(partial.items[0].transcriptAvailability,'unavailable');
  const partialRefresh=await refreshLinkedReferences(meetingApi({deniedTranscript:true}),[minutes]);assert.equal(partialRefresh.items[0].change,'unknown');assert.equal(partialRefresh.items[0].derivativeStale,true);
  const action=result.items.find(x=>x.sourceType==='meeting-action');assert.equal((await refreshLinkedReferences(meetingApi({missingAction:true}),[action])).items[0].change,'missing');
  let reads=0;const real=meetingApi();
  await refreshLinkedReferences({get:async path=>{reads++;return real.get(path);}},[minutes,action]);
  assert.equal(reads,4,'one metadata/transcript/output/agent read for a selected meeting shared by two links');
});
test('meeting research is an unlaunched internal-first review task with opt-in existing web tools',()=>{
  const task=meetingResearchTask('What API change should we study?',[normalizeArtifact(artifact)]);
  assert.equal(task.status,'pending');assert.equal(task.allowWeb,false);assert.match(task.prompt,/First search the authorized personal library/);assert.match(task.prompt,/Web research is not authorized/);assert.match(task.prompt,/reviewStatus/);
  const web=meetingResearchTask('What evidence is missing?',[],{allowWeb:true});assert.match(web.prompt,/After reporting internal findings and gaps/);assert.match(web.prompt,/publication dates and retrieval dates separately/);
  assert.throws(()=>meetingResearchTask('Question',Array(21).fill({})),/20/);
});
