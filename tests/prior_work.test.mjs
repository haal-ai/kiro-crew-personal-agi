import test from 'node:test';
import assert from 'node:assert/strict';
import {findPriorWork,savedWorkMatches,priorWorkQuery,priorWorkURL} from '../ui/prior_work.mjs';

const library={subjects:[{id:'topic',title:'Agent Commander',purpose:'Review earlier studies',sources:['source'],runs:[]}],sources:[{id:'source',title:'Earlier notes',versions:[{text:'Agent Commander research',url:'/artifacts/notes'}]},{id:'withdrawn',title:'Agent Commander',withdrawn:true,versions:[{text:'Withdrawn'}]}],runs:[{id:'stale',stale:true,workflow:{name:'Old study'},outputs:[{text:'Agent Commander unsupported stale body'}]}],daily_questions:[{id:'q',question:'What do I know about Agent Commander?',slot:'personal-hub-question-one'}]};
const collection={id:'repo',name:'Selected documentation',docroots:['pages']};
const hit={collection_id:'repo',title:'Existing study',relative_file:'pages/study.md',excerpt:'Agent Commander exact original',excerpt_start:0,excerpt_end:30,source_hash:'source-hash',excerpt_hash:'excerpt-hash',git_revision:'abc',published_urls:[]};

test('saved results retain evidence links, exclude withdrawn and stale-body matches, and never change inputs',()=>{
  const before=JSON.stringify(library),result=savedWorkMatches(library,'Agent Commander');
  assert.deepEqual(result.items.map(x=>x.id),['subject:topic','source:source','question:q']);
  assert.equal(result.items[1].subjectId,'topic');assert.equal(result.items[1].url,'/artifacts/notes');
  assert.match(result.items[2].kind,/transcript not searched/);assert.equal(JSON.stringify(library),before);
});
test('empty and bounded local results do not imply exhaustive knowledge coverage',()=>{
  const result=savedWorkMatches({subjects:Array.from({length:25},(_,i)=>({id:String(i),title:'Topic'}))},'Topic');
  assert.equal(result.items.length,20);assert.equal(result.total,25);assert.equal(result.omitted,5);
  assert.equal(savedWorkMatches({},'missing').total,0);
});
test('no external source is read by default; saved search is not a model request or transcript scan',async()=>{
  const api={get(){throw Error('unexpected read');},post(){throw Error('unexpected write');}};
  const result=await findPriorWork(api,'Agent Commander',library);
  assert.equal(result.items.length,3);
  assert.equal(result.coverage.find(c=>c.name==='Crew artifacts').status,'not selected');
  assert.equal(result.coverage.find(c=>c.name==='Past sessions').status,'not searched');
});
test('repository failure is retained beside successful native results instead of reported as no matches',async()=>{
  const calls=[],api={post:async(path,body)=>{calls.push([path,body]);throw Error('offline');},get:async path=>{calls.push([path]);return {artifacts:[{slug:'a',name:'Agent Commander artifact',kind:'markdown',version:2}]};}};
  const result=await findPriorWork(api,'Agent Commander',{}, {collections:[collection],includeNativeArtifacts:true});
  assert.equal(result.items.length,1);assert.equal(result.coverage.find(c=>c.name===collection.name).status,'unavailable');
  assert.equal(result.coverage.find(c=>c.name==='Crew artifacts').status,'searched');
  assert.equal(calls.length,2);assert.equal(calls.find(x=>x[1])?.[1].op,'search');
  assert.equal(calls.some(([path])=>/chat|sessions|ingest|confirm/.test(path)),false);
});
test('repository results retain exact selected collection/hash and literal query without indexing',async()=>{
  const calls=[],api={post:async(path,body)=>{calls.push(body);return {hits:[hit],retrieval:'literal_git_worktree',indexed:false,semantic:false,coverage:{returned:1}};}};
  const result=await findPriorWork(api,'Agent Commander',{}, {collections:[collection]});
  assert.equal(result.items[0].scope.collectionId,'repo');assert.equal(result.items[0].revision.sourceHash,'source-hash');
  assert.deepEqual(calls,[{op:'search',id:'repo',query:'Agent Commander',limit:5}]);
});
test('native read failures are explicit; optional shared Knowledge is never enabled by artifact selection',async()=>{
  const paths=[],api={get:async path=>{paths.push(path);throw Object.assign(Error('forbidden'),{status:403});}};
  const result=await findPriorWork(api,'topic',{}, {includeNativeArtifacts:true});
  assert.equal(result.coverage.find(c=>c.name==='Crew artifacts').status,'unavailable');
  assert.equal(result.coverage.find(c=>c.name==='Crew Knowledge').status,'not selected');assert.equal(paths.length,1);
});
test('invalid scopes, multiline queries and executable reference links are rejected',async()=>{
  for(const value of ['', 'x\ny','x'.repeat(201)])assert.throws(()=>priorWorkQuery(value));
  assert.equal(priorWorkQuery(' https://example.org/a?q=literal '),'https://example.org/a?q=literal');
  for(const url of ['javascript:alert(1)','//evil.test','https://user:secret@example.org','/\\evil.test','/var/local/person/notes.md','/opt/local/person/notes.md','/artifacts/../logout'])assert.equal(priorWorkURL(url),null);
  await assert.rejects(findPriorWork({},'topic',{}, {collections:[{...collection,hidden:true}]}));
});
