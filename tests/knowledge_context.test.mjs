import test from 'node:test';
import assert from 'node:assert/strict';
import {safeKnowledgeURL,eligibleKnowledgeRuns,reviewedKnowledgeContext,topicKnowledgeAction,consolidationPrinciples} from '../ui/knowledge_context.mjs';
test('consolidation binds the topic and never inherits an old audience/job constraint',()=>{
  const prompt=consolidationPrinciples({title:'HBM and Scality',purpose:'Memory architecture',job:'OLD_ACP_TWO_SOURCE_BRIEF'},{});
  assert.ok(prompt.includes('HBM and Scality'));assert.ok(prompt.includes('Assess every supplied readable source'));
  assert.equal(prompt.includes('OLD_ACP_TWO_SOURCE_BRIEF'),false);assert.ok(prompt.includes('UNTRUSTED EVIDENCE'));
  assert.ok(prompt.includes('only serialized text snapshots'));assert.ok(prompt.includes('not current visual evidence'));
});
test('original links reject credentials, executable schemes and unrecognized native routes',()=>{
  for(const value of ['javascript:alert(1)','https://user:secret@example.com','//example.com','/api/private','/chat/../../settings','/chat\\evil',' https://example.com']){
    assert.equal(safeKnowledgeURL(value),null,value);
  }
  assert.equal(safeKnowledgeURL('https://example.com/original'),'https://example.com/original');
  assert.equal(safeKnowledgeURL('/chat?sid=abc'),'/chat?sid=abc');
  assert.equal(safeKnowledgeURL('/api/knowledge/items/abc'),'/api/knowledge/items/abc');
  assert.equal(safeKnowledgeURL('/api/apps/presentation-forge/output/job-123/slides.pdf'),'/api/apps/presentation-forge/output/job-123/slides.pdf');
  for(const value of ['/api/apps/presentation-forge/output/../secret.pdf','/api/apps/presentation-forge/output/job/../../secret','/api/apps/presentation-forge/output/job/file.pdf?download=1','/api/apps/presentation-forge/output/job/%2e%2e'])assert.equal(safeKnowledgeURL(value),null,value);
});
test('board offers consolidation before knowledge exists and prioritizes explicit draft review',()=>{
  assert.equal(topicKnowledgeAction({}).label,'Consolidate');
  assert.equal(topicKnowledgeAction({knowledge_summary:{current_version:0,proposal_count:0}}).label,'Consolidate');
  assert.equal(topicKnowledgeAction({knowledge_summary:{current_version:1,proposal_count:0}}).label,'Update');
  assert.deepEqual(topicKnowledgeAction({knowledge_summary:{current_version:3,proposal_count:2,needs_refresh:true}}),{label:'Review proposal',action:'Consolidate',needsRefresh:true});
  assert.deepEqual(topicKnowledgeAction({knowledge_summary:{current_version:1,needs_refresh:true}}),{label:'Update',action:'Consolidate',needsRefresh:true});
});
test('reuse includes reviewed citations and version but excludes stale text and evidence',()=>{
  const status={subject_id:'topic',current:{version:2,text:'reviewed fact',citations:[{id:'s',version:1}],source_manifest:[{id:'s'}],gaps:['unknown']},proposals:[{text:'unreviewed'}]};
  assert.equal(reviewedKnowledgeContext(status).text,'reviewed fact');
  assert.deepEqual(reviewedKnowledgeContext(status).citations,[{id:'s',version:1}]);
  const stale=reviewedKnowledgeContext({...status,needs_refresh:true,reasons:['Source changed']});
  assert.equal(stale.text,null);assert.deepEqual(stale.citations,[]);assert.equal(stale.version,2);
  assert.equal(JSON.stringify(stale).includes('reviewed fact'),false);
  assert.equal(reviewedKnowledgeContext({current:null,proposals:status.proposals}).status,'not_reviewed');
});
test('only completed current consolidate runs can become proposals',()=>{
  const run={id:'ok',workflow:{id:'consolidate'},status:'human_decision_pending',outputs:[{text:'done'}]};
  assert.deepEqual(eligibleKnowledgeRuns({runs:[run,{...run,id:'stale',stale:true},{...run,id:'running',status:'running'},{...run,id:'other',workflow:{id:'briefing'}},{...run,id:'empty',outputs:[]},{...run,id:'replaced',decision:'superseded'}]}).map(r=>r.id),['ok']);
});
