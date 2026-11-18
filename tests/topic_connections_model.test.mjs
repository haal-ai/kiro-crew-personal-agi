import test from 'node:test';
import assert from 'node:assert/strict';
import {topicConnectionsModel,combinedTopicTitle,selectedTopicLinks,activeMergeGroups} from '../ui/topic_connections_model.mjs';
test('recorded accepted links outrank duplicate proposals; heuristic overlap never becomes accepted',()=>{
  const subjects=[{id:'a',title:'HBM memory',sources:['s']},{id:'b',title:'Scality HBM',sources:['s']},{id:'c',title:'Scality architecture',sources:[]}];
  const model=topicConnectionsModel(subjects,[{id:'p',from:'a',to:'b',state:'proposed',reason:'Earlier hypothesis'},{id:'r',from:'b',to:'a',state:'approved',reason:'Reviewed relation'}]);
  assert.equal(model.links.find(link=>link.id==='r').status,'accepted');assert.equal(model.links.some(link=>link.id==='p'),false);
  const suggestion=model.links.find(link=>link.from==='b'&&link.to==='c');assert.equal(suggestion.status,'suggestion');assert.equal(suggestion.heuristic,true);assert.match(suggestion.reason,/not been reviewed/);
});
test('shared withdrawn sources and generic words do not propose links; merged parents remain grouped',()=>{
  const model=topicConnectionsModel([{id:'a',title:'Research overview',materials:[{id:'s',withdrawn:true}]},{id:'b',title:'Study overview',materials:[{id:'s'}]},{id:'old',title:'Research overview',merged_into:'a'}]);
  assert.equal(model.links.length,0);assert.deepEqual(model.grouped.map(topic=>topic.id),['old']);assert.equal(model.topics.length,2);
});
test('selected why links require both chosen topics and title reflects exactly chosen topics',()=>{
  const model=topicConnectionsModel([{id:'a',title:'HBM'},{id:'b',title:'HBM Scality'},{id:'c',title:'Scality'}]);
  assert.equal(selectedTopicLinks(model,['a','b']).length,1);assert.equal(combinedTopicTitle(model.topics.slice(0,2)),'HBM + HBM Scality');
});
test('reload undo groups require known merge metadata and exclude undone groups',()=>{
  const groups=activeMergeGroups([{topic_group:{id:'g',mode:'merge',status:'active'}},{topic_group:{id:'g',mode:'merge',status:'active'}},{group:{id:'old',mode:'merge',status:'undone'}},{group_id:'unknown'},{group:{id:'combined',mode:'consolidate',status:'active'}}]);
  assert.deepEqual(groups.map(group=>group.id),['g']);
});
