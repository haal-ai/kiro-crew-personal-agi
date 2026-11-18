import test from 'node:test';
import assert from 'node:assert/strict';
import {clusterProfile,clusterTooltip,subjectLabel} from '../ui/cluster_profile_state.mjs';
const instant=new Date('2026-11-06T12:00:00Z');
test('profile includes subcluster evidence once and uses source dates rather than collection dates',()=>{
 const root={id:'r',title:'Inference',summary:'Serving models and managing memory.',subject_type:'technical',item_ids:['a']};
 const child={id:'c',parent_id:'r',title:'KV cache',item_ids:['a','b','c','d']};
 const items=[{id:'a',origin:{source_timestamp:'2026-11-01T10:00:00Z'}},{id:'b',origin:{source_timestamp:'2026-08-01T10:00:00Z'}},{id:'c',origin:{source_timestamp:'2024-01-01T10:00:00Z'}},{id:'d',created:'2026-11-06T12:00:00Z',updated:'2026-11-06T12:00:00Z',origin:{},analyzed_at:'2026-11-05T10:00:00Z'}];
 const p=clusterProfile(root,[root,child],items,instant);
 assert.equal(p.count,4);assert.equal(p.children.length,1);assert.deepEqual(p.bands,[1,1,1,1]);assert.equal(p.dated,3);assert.equal(p.unknown,1);assert.equal(p.lastAnalyzed.toISOString(),'2026-11-05T10:00:00.000Z');
 assert.ok(clusterTooltip(root,p).includes('Technical'));assert.ok(clusterTooltip(root,p).includes(root.summary));assert.equal(clusterProfile(child,[root,child],items,instant).parent.id,'r');
});
test('invalid, future and absent source dates stay undated; archived evidence is excluded',()=>{
 const c={id:'r',title:'Method',item_ids:['a','b','c','d']};
 const p=clusterProfile(c,[c],[{id:'a',origin:{source_timestamp:'not a date'}},{id:'b',origin:{source_timestamp:'2099-01-01'}},{id:'c',status:'archived',origin:{source_timestamp:'2025-01-01'}},{id:'d',created:'2026-11-06'}],instant);
 assert.equal(p.count,3);assert.equal(p.dated,0);assert.equal(p.unknown,3);assert.equal(p.dateLabel,'Source dates unavailable');assert.equal(subjectLabel(c),'Type awaiting analysis');
});
