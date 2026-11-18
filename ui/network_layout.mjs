// All recorded clusters remain represented. Geometry is navigation, not a truth score.
const list=value=>Array.isArray(value)?value:[];
const hash=value=>{let n=2166136261;for(const c of String(value)){n^=c.charCodeAt(0);n=Math.imul(n,16777619);}return n>>>0;};
const point=(x,y)=>({x,y});
export function networkBounds(nodes,padding=0){
 if(!nodes.length)return {x:-100,y:-100,width:200,height:200};
 const minX=Math.min(...nodes.map(n=>n.x-(n.radius||0))),minY=Math.min(...nodes.map(n=>n.y-(n.radius||0)));
 const maxX=Math.max(...nodes.map(n=>n.x+(n.radius||0))),maxY=Math.max(...nodes.map(n=>n.y+(n.radius||0)));
 return {x:minX-padding,y:minY-padding,width:Math.max(1,maxX-minX+padding*2),height:Math.max(1,maxY-minY+padding*2)};
}
export function fitNetwork(bounds,width,height,padding=30){
 const scale=Math.max(.06,Math.min(2.3,(Math.max(100,width)-padding*2)/bounds.width,(Math.max(100,height)-padding*2)/bounds.height));
 return {scale,x:width/2-(bounds.x+bounds.width/2)*scale,y:height/2-(bounds.y+bounds.height/2)*scale};
}
export function zoomNetwork(camera,factor,anchor){
 const scale=Math.max(.06,Math.min(5,camera.scale*factor)),ratio=scale/camera.scale;
 return {scale,x:anchor.x-(anchor.x-camera.x)*ratio,y:anchor.y-(anchor.y-camera.y)*ratio};
}
function arrange(groups,edges){
 const columns=Math.max(1,Math.ceil(Math.sqrt(groups.length*1.6))),rows=Math.ceil(groups.length/columns);
 const spacing=148;
 for(const [index,g] of groups.entries()){const jitter=hash(g.id);g.x=(index%columns-(columns-1)/2)*spacing+((jitter%17)-8);g.y=(Math.floor(index/columns)-(rows-1)/2)*spacing+(((jitter>>>7)%17)-8);}
 const byId=new Map(groups.map(g=>[g.id,g]));
 const iterations=groups.length>400?45:groups.length>150?75:120;
 for(let step=0;step<iterations;step++){
  const force=new Map(groups.map(g=>[g.id,point(-g.x*.0008,-g.y*.0008)]));
  // Spatial buckets keep large libraries out of an O(n²) collision pass.
  const buckets=new Map(),size=200;
  for(const g of groups){const k=Math.floor(g.x/size)+','+Math.floor(g.y/size);if(!buckets.has(k))buckets.set(k,[]);buckets.get(k).push(g);}
  for(const a of groups){const bx=Math.floor(a.x/size),by=Math.floor(a.y/size);
   for(let dx=-1;dx<=1;dx++)for(let dy=-1;dy<=1;dy++)for(const b of buckets.get((bx+dx)+','+(by+dy))||[]){
    if(a.id>=b.id)continue;let x=b.x-a.x,y=b.y-a.y,d=Math.hypot(x,y);if(d<.1){x=(hash(a.id)%2?1:-1);y=.5;d=Math.hypot(x,y);}
    const minimum=a.baseRadius+b.baseRadius+22;
    if(d<minimum+64){const strength=d<minimum?(minimum-d)*.28:Math.max(0,minimum+64-d)*.005;const fx=x/d*strength,fy=y/d*strength;force.get(a.id).x-=fx;force.get(a.id).y-=fy;force.get(b.id).x+=fx;force.get(b.id).y+=fy;}
   }
  }
  for(const edge of edges){const a=byId.get(edge.from_id),b=byId.get(edge.to_id);if(!a||!b)continue;const x=b.x-a.x,y=b.y-a.y,d=Math.max(1,Math.hypot(x,y));const desired=a.baseRadius+b.baseRadius+50+(1-edge.score)*90;const strength=(d-desired)*.009*(.3+edge.score);const fx=x/d*strength,fy=y/d*strength;force.get(a.id).x+=fx;force.get(a.id).y+=fy;force.get(b.id).x-=fx;force.get(b.id).y-=fy;}
  for(const g of groups){const f=force.get(g.id);g.x+=Math.max(-12,Math.min(12,f.x));g.y+=Math.max(-12,Math.min(12,f.y));}
 }
}
export function buildKnowledgeNetwork(clusters=[],links=[],{expandedRoot='',filter='',threshold=0}={}){
 const seen=new Set(),records=list(clusters).filter(c=>c&&typeof c.id==='string'&&c.status!=='archived'&&!seen.has(c.id)&&seen.add(c.id)).map(c=>({...c,title:String(c.title||'Untitled cluster')})).sort((a,b)=>a.id.localeCompare(b.id));
 const byId=new Map(records.map(c=>[c.id,c])),rootOf=new Map(),warnings=[];
 for(const c of records){const path=[],at=new Map();let current=c;
  while(current&&current.parent_id&&byId.has(current.parent_id)&&current.parent_id!==current.id&&!rootOf.has(current.id)&&!at.has(current.id)){at.set(current.id,path.length);path.push(current.id);current=byId.get(current.parent_id);}
  let root;
  if(current&&at.has(current.id)){root=path.slice(at.get(current.id)).sort()[0];warnings.push('A recorded hierarchy contains a cycle.');}
  else root=current?(rootOf.get(current.id)||current.id):c.id;
  for(const id of [...path,c.id])rootOf.set(id,root);
 }
 const grouped=new Map();for(const c of records){const root=rootOf.get(c.id)||c.id;if(!grouped.has(root))grouped.set(root,[]);grouped.get(root).push(c);}
 const groups=[...grouped].map(([id,members])=>{const root=byId.get(id)||members[0],children=members.filter(c=>c.id!==root.id);return {id:root.id,root,children,baseRadius:55+Math.min(16,Math.sqrt(children.length)*3),radius:55+Math.min(16,Math.sqrt(children.length)*3),hue:145+(hash(root.id)%6)*29};}).sort((a,b)=>a.id.localeCompare(b.id));
 const minimum=Number.isFinite(Number(threshold))?Math.max(0,Math.min(1,Number(threshold))):0;
 const currentLinks=list(links).filter(l=>l&&(l.status===undefined||l.status==='active')&&byId.has(l.from_id)&&byId.has(l.to_id)&&l.from_id!==l.to_id&&Number.isFinite(l.score)&&l.score>=minimum&&l.score>=0&&l.score<=1).map(l=>({...l,id:l.id||'link:'+l.from_id+':'+l.to_id+':'+l.type}));
 const summaries=new Map();for(const l of currentLinks){const from=rootOf.get(l.from_id)||l.from_id,to=rootOf.get(l.to_id)||l.to_id;if(from===to)continue;const key=JSON.stringify([from,to]);const prior=summaries.get(key);if(prior){prior.score=Math.max(prior.score,l.score);prior.recorded.push(l);}else summaries.set(key,{id:'group:'+key,from_id:from,to_id:to,score:l.score,recorded:[l],summary:true});}
 arrange(groups,[...summaries.values()]);
 const rawBounds=networkBounds(groups.map(g=>({...g,radius:g.baseRadius})));
 const spread=Math.max(1,Math.min(2.2,1.8/(rawBounds.width/rawBounds.height)));
 if(groups.length>8)for(const group of groups)group.x*=spread;
 const groupMap=new Map(groups.map(g=>[g.id,g]));
 const nodes=[],hierarchy=[];for(const g of groups){g.expanded=g.id===expandedRoot;g.radius=g.expanded&&g.children.length?Math.max(116,66+Math.sqrt(g.children.length)*43):g.baseRadius;
  const rootNode={...g.root,group_id:g.id,depth:0,x:g.x,y:g.y+(g.expanded&&g.children.length?-g.radius+31:-8),radius:g.expanded?24:31,hue:g.hue};nodes.push(rootNode);
  for(const [index,c] of g.children.entries()){
   let x,y,radius;
   if(g.expanded){const angle=index*2.399963229728653,spread=Math.sqrt((index+.5)/Math.max(1,g.children.length))*(g.radius-53);x=g.x+Math.cos(angle)*spread;y=g.y+25+Math.sin(angle)*spread*.78;radius=Math.min(31,Math.max(16,(g.radius-50)/Math.sqrt(Math.max(1,g.children.length))*.39));}
   else{const angle=(index/Math.max(1,g.children.length))*Math.PI*2-Math.PI/2,ring=g.children.length<=3?17:Math.min(g.baseRadius-16,14+Math.sqrt(index)*6);x=g.x+Math.cos(angle)*ring;y=g.y+23+Math.sin(angle)*ring*.42;radius=5;}
   nodes.push({...c,group_id:g.id,depth:1,x,y,radius,hue:g.hue});
  }
 }
 const nodeMap=new Map(nodes.map(n=>[n.id,n]));for(const node of nodes){const parent=nodeMap.get(node.parent_id);if(parent&&parent.id!==node.id)hierarchy.push({id:'hierarchy:'+node.id,from:parent,to:node});}
 const drawEdges=[];for(const edge of summaries.values()){if(edge.from_id===expandedRoot||edge.to_id===expandedRoot)continue;const a=groupMap.get(edge.from_id),b=groupMap.get(edge.to_id);drawEdges.push({...edge,from:{x:a.x,y:a.y,radius:a.baseRadius+3},to:{x:b.x,y:b.y,radius:b.baseRadius+3}});}
 for(const edge of currentLinks){const a=nodeMap.get(edge.from_id),b=nodeMap.get(edge.to_id);if(a.group_id!==expandedRoot&&b.group_id!==expandedRoot)continue;const endpoint=n=>n.group_id===expandedRoot?n:{x:groupMap.get(n.group_id).x,y:groupMap.get(n.group_id).y,radius:groupMap.get(n.group_id).baseRadius+3};drawEdges.push({...edge,from:endpoint(a),to:endpoint(b),recorded:[edge],summary:false});}
 const query=String(filter||'').trim().toLocaleLowerCase(),matches=new Set(records.filter(c=>!query||[c.title,c.summary].some(v=>String(v||'').toLocaleLowerCase().includes(query))).map(c=>c.id)),matchedGroups=new Set([...matches].map(id=>rootOf.get(id)||id));
 return {groups,nodes,hierarchy,edges:drawEdges,recordedEdges:currentLinks,rootOf,nodeMap,groupMap,matches,matchedGroups,query,warnings:[...new Set(warnings)],bounds:networkBounds(groups.map(g=>({...g,radius:g.baseRadius})),15),totalClusters:records.length,totalRoots:groups.length,totalChildren:records.length-groups.length,internalLinks:currentLinks.filter(l=>rootOf.get(l.from_id)===rootOf.get(l.to_id)).length};
}
export function edgeCurve(edge){
 const a=edge.from,b=edge.to,dx=b.x-a.x,dy=b.y-a.y,d=Math.max(1,Math.hypot(dx,dy)),ax=a.x+dx/d*(a.radius||0),ay=a.y+dy/d*(a.radius||0),bx=b.x-dx/d*(b.radius||0),by=b.y-dy/d*(b.radius||0),bend=Math.min(44,d*.12),cx=(ax+bx)/2-dy/d*bend,cy=(ay+by)/2+dx/d*bend;
 return {path:`M ${ax} ${ay} Q ${cx} ${cy} ${bx} ${by}`,x:(ax+2*cx+bx)/4,y:(ay+2*cy+by)/4};
}
export function brainOutline(x,y,radius){
 const points=[];for(let i=0;i<36;i++){const angle=i/36*Math.PI*2,scale=1+.035*Math.sin(angle*7)+.025*Math.cos(angle*11);points.push([x+Math.cos(angle)*radius*scale,y+Math.sin(angle)*radius*.91*scale]);}
 return 'M '+points.map(p=>p.join(' ')).join(' L ')+' Z';
}
