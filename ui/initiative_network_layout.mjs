import {initiativeGraph} from './initiative_graph.mjs';
import {networkBounds} from './network_layout.mjs';
const compare=(a,b)=>String(a.id).localeCompare(String(b.id),'en-GB');
const key=(type,id)=>JSON.stringify([type,id]);

export function buildInitiativeNetwork(view={}, {includeCandidates=true,showUnlinked=false,topicLinks=[],showTopicLinks=false,showShared=false,threshold=0,filter='',selected=''}={}){
 const graph=initiativeGraph(view,{includeCandidates}),initiatives=[...graph.initiatives].sort(compare),topics=[...graph.topics].sort(compare);
 const anchors=new Map(),nodes=[],owners=new Map(topics.map(t=>[t.id,[]])),radius=Math.max(330,170*Math.sqrt(initiatives.length));
 initiatives.forEach((i,index)=>{
  const angle=-Math.PI/2+index*2*Math.PI/initiatives.length,node={...i,key:key('initiative',i.id),entity:'initiative',x:radius*Math.cos(angle),y:radius*Math.sin(angle),radius:95};
  nodes.push(node);anchors.set(i.id,node);
 });
 for(const link of graph.topicLinks)owners.get(link.to)?.push(link.from);
 const unlinked=[];
 for(const topic of topics){
  const ids=owners.get(topic.id),index=topics.indexOf(topic),angle=index*2.399963229728653;
  if(!ids.length){unlinked.push(topic);continue;}
  const group=[...ids].sort((a,b)=>a.localeCompare(b,'en-GB')).map(id=>anchors.get(id)),x=group.reduce((s,n)=>s+n.x,0)/group.length,y=group.reduce((s,n)=>s+n.y,0)/group.length;
  nodes.push({...topic,key:key('topic',topic.id),entity:'topic',x:x+Math.cos(angle)*160,y:y+Math.sin(angle)*160,radius:30,owners:ids});
 }
 // Initiatives are fixed anchors. Collision passes move topics, never change membership.
 for(let pass=0;pass<65;pass++)for(let a=0;a<nodes.length;a++)for(let b=a+1;b<nodes.length;b++){
  const left=nodes[a],right=nodes[b];if(left.entity==='initiative'&&right.entity==='initiative')continue;
  let dx=right.x-left.x,dy=right.y-left.y,d=Math.hypot(dx,dy),minimum=left.radius+right.radius+16;
  if(d>=minimum)continue;if(d<.001){dx=1;dy=.2;d=Math.hypot(dx,dy);}
  const push=(minimum-d)*.52,one=left.entity==='initiative'?0:right.entity==='initiative'?1:.5,two=right.entity==='initiative'?0:left.entity==='initiative'?1:.5;
  left.x-=dx/d*push*one;left.y-=dy/d*push*one;right.x+=dx/d*push*two;right.y+=dy/d*push*two;
 }
 const edgeBottom=nodes.length?Math.max(...nodes.map(n=>n.y+n.radius)):0;
 const query=filter.trim().toLocaleLowerCase('en-GB'),matches=new Set();
 const matchesText=n=>!query||(n.title+' '+(n.why||n.summary||'')).toLocaleLowerCase('en-GB').includes(query);
 for(const node of nodes)if(matchesText(node))matches.add(node.key);
 const columns=Math.max(1,Math.ceil(Math.sqrt(unlinked.length)));
 unlinked.forEach((topic,index)=>{
  const node={...topic,key:key('topic',topic.id),entity:'topic',unlinked:true,owners:[],x:(index%columns-(columns-1)/2)*95,y:edgeBottom+180+Math.floor(index/columns)*95,radius:30};
  if(showUnlinked||!initiatives.length||node.key===selected||query&&matchesText(node)){nodes.push(node);if(matchesText(node))matches.add(node.key);}
 });
 const nodeMap=new Map(nodes.map(n=>[n.key,n])),edges=[];
 function edge(from,to,state,type,data){if(nodeMap.has(from)&&nodeMap.has(to))edges.push({id:key(type,JSON.stringify([from,to,data.id||''])),from:nodeMap.get(from),to:nodeMap.get(to),state,type,data});}
 for(const link of graph.topicLinks)edge(key('initiative',link.from),key('topic',link.to),link.state,'membership',link);
 if(showTopicLinks)for(const link of topicLinks)if(!['archived','needs_refresh'].includes(link.status)&&Number(link.score)>=threshold)
  edge(key('topic',link.from_id),key('topic',link.to_id),'saved','topic',link);
 if(showShared)for(const overlap of graph.overlaps)edge(key('initiative',overlap.from),key('initiative',overlap.to),overlap.state,'overlap',overlap);
 return {nodes,nodeMap,edges,graph,matches,query,unlinkedCount:unlinked.length,shownTopics:nodes.filter(n=>n.entity==='topic').length,
  bounds:networkBounds(nodes,30),topicKey:id=>key('topic',id),initiativeKey:id=>key('initiative',id)};
}
