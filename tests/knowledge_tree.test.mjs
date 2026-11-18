import test from 'node:test';import assert from 'node:assert/strict';
import {knowledgeTreeModel} from '../ui/knowledge_tree_state.mjs';
const clusters=[{id:'inference',title:'LLM inference',summary:'Serving models'},{id:'cache',parent_id:'inference',title:'KV cache',summary:'Memory reuse'},
 {id:'paint',title:'Watercolour',summary:'Painting practice'},{id:'new',title:'A new subject'},{id:'old',title:'Archived',status:'archived'}];
const domains=[{key:'ai',title:'Artificial intelligence',summary:'Model systems',root_ids:['inference','old','foreign']},
 {key:'creative',title:'Creative practice',root_ids:['paint','inference']}];
test('tree adds recorded domains above real roots without duplicating or inventing clusters',()=>{
 const m=knowledgeTreeModel(clusters,domains);assert.equal(m.groups.length,2);assert.equal(m.totalClusters,4);
 assert.equal(m.groups[0].roots[0].children[0].id,'cache');assert.equal(m.groups[1].roots.length,1);
 assert.deepEqual(m.unassigned.map(c=>c.id),['new']);
});
test('searching a subcluster retains its domain and parent path',()=>{
 const m=knowledgeTreeModel(clusters,domains,'KV cache');assert.equal(m.groups.length,1);
 assert.equal(m.groups[0].key,'ai');assert.equal(m.groups[0].roots[0].id,'inference');
 assert.deepEqual(m.groups[0].roots[0].children.map(c=>c.id),['cache']);assert.equal(m.unassigned.length,0);
});
test('searching a domain exposes its member topics; unrelated domains are omitted',()=>{
 const m=knowledgeTreeModel(clusters,domains,'creative');assert.equal(m.groups.length,1);assert.equal(m.groups[0].roots[0].id,'paint');
});
test('unassigned topics stay accessible before AI domain grouping',()=>{
 const m=knowledgeTreeModel(clusters,[]);assert.equal(m.groups.length,0);assert.equal(m.unassigned.length,3);
 assert.equal(m.totalClusters,4);
});
