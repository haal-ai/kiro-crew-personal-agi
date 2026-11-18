import test from 'node:test';
import assert from 'node:assert/strict';
import {topicEvidenceQueries,gatherTopicEvidence} from '../ui/topic_evidence.mjs';
test('topic title and separate meaningful terms avoid conjunctive title misses within four queries',()=>{
  assert.deepEqual(topicEvidenceQueries({title:'HBM on Scality',purpose:'Documents; presentations; other work'}),['HBM on Scality','HBM','Scality','Documents']);
  assert.deepEqual(topicEvidenceQueries({title:'HBM',purpose:'Scality; architecture'}),['HBM','Scality','architecture']);
  assert.deepEqual(topicEvidenceQueries({title:'HBM Scality',purpose:'HBM; Scality; AI inference memory'}),['HBM Scality','HBM','Scality','AI inference memory']);
  assert.equal(topicEvidenceQueries({title:'HBM HBM Scality extra',purpose:'more terms'}).length,4);
});
test('current-topic generated runs and questions cannot feed back as original evidence',async()=>{
  const result=await gatherTopicEvidence({}, {id:'t',title:'HBM'}, {}, {}, {find:async()=>({items:[{id:'run:own',subjectId:'t',title:'Own synthesis'},{id:'question:own',subjectId:'t',title:'Own question'},{id:'run:other',subjectId:'other',title:'Other prior output'},{id:'source:own',subjectId:'t',title:'Already connected original'}],coverage:[]})});
  assert.deepEqual(result.candidates.map(candidate=>candidate.key),['run:other','source:own']);
});
test('loaded saved question ownership excludes own generated questions even when search omits subjectId',async()=>{
  const result=await gatherTopicEvidence({}, {id:'t',title:'HBM'}, {daily_questions:[{id:'own',subject_id:'t'}]}, {}, {find:async()=>({items:[{id:'question:own',title:'Own saved question'},{id:'source:original',title:'Original'}],coverage:[]})});
  assert.deepEqual(result.candidates.map(candidate=>candidate.key),['source:original']);
});
test('deduplicates across queries, preserves exact topic identity, coverage errors and scope',async()=>{
  const scope={collections:[{id:'selected'}],includePresentationForge:true},subject={id:'topic',title:'HBM Scality'},calls=[];
  const result=await gatherTopicEvidence({},subject,{},scope,{find:async(api,query,library,actualScope)=>{
    calls.push(query);assert.equal(actualScope,scope);
    if(query==='Scality')throw Error('Fixture provider failure');
    return {items:[{id:'presentation:one',title:'Fixture deck',sourceType:'app_output_reference',url:'/presentation-forge'},{id:'subject:topic',title:'Self'}],coverage:[{name:'Presentations',status:'limited',detail:'File names only'}]};
  }});
  assert.deepEqual(calls,['HBM Scality','HBM','Scality']);assert.equal(result.candidates.length,1);
  assert.equal(result.candidates[0].subjectId,'topic');assert.equal(result.candidates[0].selectionState,'suggested_not_linked');
  assert.deepEqual(result.candidates[0].matchedQueries,['HBM Scality','HBM']);
  assert.ok(result.coverage.some(row=>row.query==='Scality'&&row.status==='unavailable'&&row.detail==='Fixture provider failure'));
  assert.equal(result.autoLinked,false);
});
test('candidate output is bounded to forty and discloses omissions',async()=>{
  const result=await gatherTopicEvidence({}, {id:'t',title:'HBM Scality'}, {}, {}, {find:async(api,query)=>({items:Array.from({length:30},(_,i)=>({id:query+':'+i,title:'Item '+i})),coverage:[]})});
  assert.equal(result.candidates.length,40);assert.equal(result.total,90);assert.equal(result.omitted,50);
});
test('later presentation providers remain visible when documents fill earlier provider results',async()=>{
  const result=await gatherTopicEvidence({}, {id:'t',title:'HBM'}, {}, {}, {find:async()=>({items:[...Array.from({length:60},(_,i)=>({id:'source:'+i,title:'Document '+i,kind:'Saved snapshot'})),{id:'deck',title:'Earlier presentation',sourceType:'app_output_reference',kind:'Presentation'}],coverage:[]})});
  assert.equal(result.candidates.length,40);assert.ok(result.candidates.some(candidate=>candidate.key==='deck'));assert.equal(result.omitted,21);
});
test('actual provider reads preserve flags and find presentation from individual title term',async()=>{
  const calls=[],api={get:async url=>{
    calls.push(url);
    if(url==='/api/apps/presentation-forge/state')return {jobs:[{jobId:'fixture-job',title:'Scality architecture',outputs:[{file:'slides.pptx'}]}]};
    if(url.startsWith('/api/sessions/search?'))return {sessions:[{key:'dashboard_fixture-session',title:'HBM previous study'}]};
    throw Error('Unexpected unselected provider: '+url);
  }};
  const result=await gatherTopicEvidence(api,{id:'t',title:'HBM Scality'}, {subjects:[],sources:[],runs:[]},{collections:[],includeAppSessions:true,includePresentationForge:true,includeNativeArtifacts:false,includeSharedKnowledge:false});
  const deck=result.candidates.find(candidate=>candidate.sourceType==='app_output_reference');
  assert.ok(deck);assert.deepEqual(deck.matchedQueries,['Scality']);assert.equal(deck.outputs[0].name,'slides.pptx');
  assert.ok(result.candidates.some(candidate=>candidate.sourceType==='session_reference'));
  assert.equal(calls.length,6);assert.equal(calls.some(url=>url.startsWith('/api/artifacts')||url.startsWith('/api/knowledge')),false);
  assert.ok(result.coverage.some(row=>row.name==='Crew artifacts'&&row.status==='not selected'));
  assert.ok(result.coverage.some(row=>row.name==='Presentation Forge outputs'&&row.status==='limited'));
});
