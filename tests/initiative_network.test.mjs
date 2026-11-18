import test from 'node:test';
import assert from 'node:assert/strict';
import {buildInitiativeNetwork} from '../ui/initiative_network_layout.mjs';
const fixture=()=>({initiatives:[{id:'a',title:'Local AI',topic_ids:['shared']},{id:'b',title:'Training',topic_ids:['shared']}],
 topics:[{id:'shared',title:'KV cache'},{id:'orphan',title:'Other work'},{id:'suggested',title:'Routing'}],folders:[],
 mapping:{proposals:[{status:'proposed',kind:'topic',initiative_id:'a',target:{id:'suggested'}}]}});
test('network uses typed initiative anchors and one node for each shared topic',()=>{
 const data=fixture(),before=structuredClone(data),map=buildInitiativeNetwork(data);
 assert.equal(map.nodes.filter(n=>n.entity==='initiative').length,2);
 assert.equal(map.nodes.filter(n=>n.id==='shared').length,1);
 assert.equal(map.edges.filter(e=>e.type==='membership'&&e.to.id==='shared').length,2);
 assert.equal(map.edges.filter(e=>e.state==='candidate').length,1);
 assert.equal(map.unlinkedCount,1);assert.deepEqual(data,before);
});
test('unlinked topics stay explicit and remain searchable without forced membership',()=>{
 const data=fixture(),saved=buildInitiativeNetwork(data,{includeCandidates:false}),all=buildInitiativeNetwork(data,{showUnlinked:true}),search=buildInitiativeNetwork(data,{filter:'Other work'});
 assert.equal(saved.shownTopics,1);assert.equal(saved.unlinkedCount,2);assert.equal(all.shownTopics,3);
 assert.equal(search.nodes.filter(n=>n.id==='orphan').length,1);
 assert.equal(search.edges.some(e=>e.to.id==='orphan'),false);
 assert.equal(buildInitiativeNetwork({...data,initiatives:[]}).shownTopics,3);
});
test('topic scores never filter initiative membership and optional layers preserve their basis',()=>{
 const data=fixture(),map=buildInitiativeNetwork(data,{threshold:.99,showTopicLinks:true,showShared:true,
  topicLinks:[{id:'low',from_id:'shared',to_id:'suggested',score:.5},{id:'high',from_id:'shared',to_id:'suggested',score:1}]});
 assert.equal(map.edges.filter(e=>e.type==='membership').length,3);
 assert.deepEqual(map.edges.filter(e=>e.type==='topic').map(e=>e.data.id),['high']);
 assert.equal(map.edges.filter(e=>e.type==='overlap').length,1);
 assert.equal(new Set(map.edges.map(e=>e.id)).size,map.edges.length);
});
