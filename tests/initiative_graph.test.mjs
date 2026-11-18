import test from 'node:test';
import assert from 'node:assert/strict';
import {initiativeGraph,initiativeGraphLayout} from '../ui/initiative_graph.mjs';

const fixture=()=>({
 initiatives:[{id:'a',title:'Local AI',topic_ids:['t']},{id:'b',title:'Training',topic_ids:['t']},
  {id:'c',title:'Delivery',topic_ids:[]},{id:'old',title:'Old',status:'archived',topic_ids:['t']}],
 topics:[{id:'t',title:'KV cache'},{id:'u',title:'Git'},{id:'gone',title:'Gone',status:'archived'}],
 folders:[{id:'f',label:'Studies',provider:'artifact_library',locator:'folder',recursive:true,initiative_ids:['a','c']}],
 mapping:{proposals:[
  {id:'p',kind:'topic',initiative_id:'c',status:'proposed',target:{id:'t'}},
  {id:'stale',kind:'topic',initiative_id:'a',status:'proposed',stale:true,target:{id:'u'}},
  {id:'reject',kind:'topic',initiative_id:'b',status:'rejected',target:{id:'u'}},
  {id:'missing',kind:'topic',initiative_id:'a',status:'proposed',target:{id:'gone'}}]}
});
test('graph keeps saved links, suggestions and overlap distinct without mutating data',()=>{
 const view=fixture(),before=structuredClone(view),g=initiativeGraph(view);
 assert.equal(g.topicLinks.filter(e=>e.state==='saved').length,2);
 assert.equal(g.topicLinks.filter(e=>e.state==='candidate').length,1);
 const ab=g.overlaps.find(e=>e.from==='a'&&e.to==='b'),ac=g.overlaps.find(e=>e.from==='a'&&e.to==='c');
 assert.deepEqual(ab.savedTopics.map(t=>t.id),['t']);
 assert.deepEqual(ac.savedFolders.map(f=>f.label),['Studies']);
 assert.deepEqual(ac.candidateTopics.map(t=>t.id),['t']);
 assert.deepEqual(g.unlinkedTopics.map(t=>t.id),['u']);
 assert.deepEqual(view,before);
});
test('folders never manufacture topic links and shared suggestions never become saved overlap',()=>{
 const view=fixture();view.initiatives.forEach(i=>i.topic_ids=[]);
 const g=initiativeGraph(view),savedOnly=initiativeGraph(view,{includeCandidates:false});
 assert.equal(savedOnly.topicLinks.length,0);
 assert.equal(savedOnly.overlaps.length,1);
 assert.equal(savedOnly.overlaps[0].savedFolders.length,1);
 assert.equal(g.overlaps.some(r=>r.savedTopics.length),false);
 assert.equal(g.unlinkedTopics.length,2);
});
test('current proposals may explain candidate folder overlap without applying it',()=>{
 const view=fixture();view.folders=[];
 view.mapping.proposals.push(...['a','b'].map(initiative_id=>({id:initiative_id,kind:'folder',initiative_id,status:'proposed',
  target:{provider:'artifact_library',locator:'new',recursive:true,label:'New folder'}})));
 const relation=initiativeGraph(view).overlaps.find(r=>r.from==='a'&&r.to==='b');
 assert.equal(relation.candidateFolders.length,1);
 assert.equal(initiativeGraph(view,{includeCandidates:false}).overlaps.find(r=>r.from==='a'&&r.to==='b').candidateFolders.length,0);
});
test('graph geometry fits narrow and wide containers with readable fixed-size text',()=>{
 for(const width of [220,320,600,1000]){
  const layout=initiativeGraphLayout({id:'a',title:'Local AI'},Array.from({length:6},(_,i)=>({id:String(i),title:'Topic'})),width);
  for(const node of [layout.source,...layout.targets]){
   assert.ok(node.x>=0&&node.x+node.width<=layout.width);
   assert.ok(node.y>=0&&node.y+node.height<=layout.height);
  }
  assert.ok(layout.source.y<220,'the focused initiative remains visible at the top');
 }
});
