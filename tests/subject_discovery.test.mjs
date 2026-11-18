import {test} from 'node:test';
import assert from 'node:assert/strict';
import {subjectQueries,discoverSubjectMaterial,linkDiscoveredMaterial} from '../ui/subject_discovery.mjs';
const subject={id:'s',title:'Agent tooling',purpose:'Compare the protocol boundary',sources:[]};
test('subject discovery is bounded, reports native coverage and never auto-links',async()=>{
  const calls=[];const api={get:async path=>{calls.push(path);return path.startsWith('/api/artifacts')?{artifacts:[{slug:'native-study',name:'Agent study',kind:'markdown',version:2}]}:{items:[{id:'chunk',title:'Protocol evidence',status:'active',source_id:'scoped',content:'Selected text',content_hash:'hash'}]};}};
  const result=await discoverSubjectMaterial(api,subject,{includeSharedKnowledge:true,includeNativeArtifacts:true});
  assert.equal(calls.length,3);assert.equal(result.candidates.length,2);assert.equal(result.coverage.length,3);assert.equal(result.autoLinked,false);assert.equal(result.bounded,true);
  assert.ok(result.candidates.every(x=>x.subjectId==='s'&&x.selectionState==='suggested_not_linked'));
  assert.match(subjectQueries(subject).knowledgeQuery,/Compare the protocol boundary/);assert.deepEqual(subject.sources,[]);
});
test('unavailable Knowledge stays an explicit gap instead of a successful empty search',async()=>{
  const result=await discoverSubjectMaterial({get:async path=>{if(path.startsWith('/api/knowledge'))throw Object.assign(Error('denied'),{status:403});return {artifacts:[]};}},subject,{includeSharedKnowledge:true});
  const coverage=result.coverage.find(c=>c.service.startsWith('Knowledge'));assert.equal(coverage.status,'inaccessible');assert.equal(coverage.error,'capability_denied');
});
test('only an explicitly selected exact native version is captured and linked',async()=>{
  const writes=[];const api={get:async path=>path.includes('/versions/')?{slug:'native-study',kind:'markdown',name:'Agent study',content:'Version 2 source',version:2}:{subjects:[subject]},post:async(path,data)=>{writes.push({path,data});return path.endsWith('capture')?{id:'local-source'}:data;}};
  await linkDiscoveredMaterial(api,'s',{sourceType:'artifact',nativeId:'native-study',version:2,subjectId:'s'});
  assert.equal(writes.length,2);assert.equal(writes[0].data.artifact_version,2);assert.equal(writes[0].data.text,'Version 2 source');assert.deepEqual(writes[1].data.sources,['local-source']);
});
test('cross-subject candidates and unreadable media never write a source',async()=>{
  let writes=0;const api={get:async path=>path.includes('/versions/')?{kind:'video'}:{subjects:[subject]},post:async()=>{writes++;}};
  await assert.rejects(linkDiscoveredMaterial(api,'s',{subjectId:'another'}),/another subject/);
  await assert.rejects(linkDiscoveredMaterial(api,'s',{subjectId:'s',sourceType:'artifact',nativeId:'video',version:1}),/reference only/);
  assert.equal(writes,0);
});
