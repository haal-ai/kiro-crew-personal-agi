import React,{useEffect,useMemo,useRef,useState} from 'react';
import {buildInitiativeNetwork} from './initiative_network_layout.mjs';
import {edgeCurve,fitNetwork,networkBounds,zoomNetwork} from './network_layout.mjs';
const h=React.createElement;
function wrapped(value,max=18){const words=String(value).split(/\s+/),out=[''];for(const word of words){if((out.at(-1)+' '+word).trim().length>max)out.push(word);else out[out.length-1]+=(out.at(-1)?' ':'')+word;}return out.filter(Boolean).slice(0,2).map(s=>s.length>max?s.slice(0,max-3)+'...':s);}

export default function InitiativeNetwork({api,links=[],selected='',selectedInitiative='',onSelect=()=>{},onSelectInitiative=()=>{},filter='',threshold=0}){
 const [view,setView]=useState(null),[error,setError]=useState(''),[candidates,setCandidates]=useState(true),
  [unlinked,setUnlinked]=useState(false),[topicLinks,setTopicLinks]=useState(false),[shared,setShared]=useState(false),
  [size,setSize]=useState({width:700,height:560}),[camera,setCamera]=useState({x:0,y:0,scale:1}),[hover,setHover]=useState('');
 const frame=useRef(null),svg=useRef(null),cameraRef=useRef(camera),pointers=useRef(new Map()),gesture=useRef(null),fitMode=useRef(true),lastSelected=useRef('');
 const selectedKey=selectedInitiative?JSON.stringify(['initiative',selectedInitiative]):selected?JSON.stringify(['topic',selected]):'';
 const map=useMemo(()=>buildInitiativeNetwork(view||{},{includeCandidates:candidates,showUnlinked:unlinked,topicLinks:links,showTopicLinks:topicLinks,showShared:shared,filter,threshold,selected:selectedKey}),[view,candidates,unlinked,links,topicLinks,shared,filter,threshold,selectedKey]);
 const signature=JSON.stringify([view,candidates,unlinked,topicLinks,shared,threshold,filter,selectedKey]);
 const update=value=>{const next=typeof value==='function'?value(cameraRef.current):value;cameraRef.current=next;setCamera(next);};
 async function load(){try{setView(await api.get('/api/apps/personal-hub/initiatives',{signal:AbortSignal.timeout(30000)}));setError('');}catch(e){setError(e.message||String(e));}}
 useEffect(()=>{let alive=true;api.get('/api/apps/personal-hub/initiatives').then(v=>{if(alive)setView(v);}).catch(e=>{if(alive)setError(e.message||String(e));});return()=>{alive=false;};},[api]);
 useEffect(()=>{if(!frame.current)return;const measure=()=>setSize({width:Math.max(200,frame.current.clientWidth),height:frame.current.clientHeight});
  const observer=new ResizeObserver(measure);measure();observer.observe(frame.current);return()=>observer.disconnect();},[!!view]);
 const fit=()=>{fitMode.current=true;update(fitNetwork(map.bounds,size.width,size.height,25));};
 useEffect(()=>{if(fitMode.current)fit();},[size.width,size.height,signature]);
 function focusNode(node){
  const near=new Set([node.key]);for(const e of map.edges)if(e.from.key===node.key||e.to.key===node.key){near.add(e.from.key);near.add(e.to.key);}
  fitMode.current=false;update(fitNetwork(networkBounds(map.nodes.filter(n=>near.has(n.key)),35),size.width,size.height,30));
 }
 useEffect(()=>{const node=map.nodeMap.get(selectedKey);if(node)focusNode(node);else if(lastSelected.current)fit();lastSelected.current=selectedKey;},[selectedKey,!!view]);
 useEffect(()=>{if(!map.query)return;const matches=map.nodes.filter(n=>map.matches.has(n.key));if(matches.length){fitMode.current=false;update(fitNetwork(networkBounds(matches,40),size.width,size.height));}},[filter,!!view]);
 function choose(node){focusNode(node);if(node.entity==='initiative')onSelectInitiative(node.id);else onSelect(node.id);}
 const local=e=>{const r=svg.current.getBoundingClientRect();return {x:(e.clientX-r.left)*size.width/r.width,y:(e.clientY-r.top)*size.height/r.height};};
 function down(e){if(e.button!==0||e.target.closest('[data-initiative-node]'))return;e.preventDefault();fitMode.current=false;pointers.current.set(e.pointerId,local(e));e.currentTarget.setPointerCapture(e.pointerId);
  const points=[...pointers.current.values()];gesture.current={points,camera:{...cameraRef.current}};}
 function move(e){if(!pointers.current.has(e.pointerId)||!gesture.current)return;pointers.current.set(e.pointerId,local(e));const points=[...pointers.current.values()],base=gesture.current;
  if(points.length===2&&base.points.length===2){const mid=rows=>({x:(rows[0].x+rows[1].x)/2,y:(rows[0].y+rows[1].y)/2}),distance=rows=>Math.hypot(rows[0].x-rows[1].x,rows[0].y-rows[1].y),a=mid(base.points),b=mid(points),next=zoomNetwork(base.camera,distance(points)/Math.max(1,distance(base.points)),a);next.x+=b.x-a.x;next.y+=b.y-a.y;update(next);}
  else if(points.length===1)update({...base.camera,x:base.camera.x+points[0].x-base.points[0].x,y:base.camera.y+points[0].y-base.points[0].y});
 }
 function up(e){pointers.current.delete(e.pointerId);gesture.current=pointers.current.size?{points:[...pointers.current.values()],camera:{...cameraRef.current}}:null;}
 useEffect(()=>{const el=svg.current;if(!el)return;const wheel=e=>{e.preventDefault();fitMode.current=false;update(c=>zoomNetwork(c,Math.exp(-Math.max(-200,Math.min(200,e.deltaY))*.0025),local(e)));};el.addEventListener('wheel',wheel,{passive:false});return()=>el.removeEventListener('wheel',wheel);},[size.width,size.height,!!view]);
 const near=new Set([selectedKey]);for(const e of map.edges)if(e.from.key===selectedKey||e.to.key===selectedKey){near.add(e.from.key);near.add(e.to.key);}
 const selectedNode=map.nodeMap.get(selectedKey),dim=n=>map.query&&!map.matches.has(n.key)||selectedNode&&!near.has(n.key);
 if(!view)return h('section',{'aria-label':'Initiative and topic network'},h('p',{role:error?'alert':'status'},error||'Loading the initiative network...'),error&&h('button',{type:'button',onClick:load},'Retry network'));
 return h('section',{className:'pin','aria-label':'Initiative and topic network'},h('style',{},CSS),
  h('p',{className:'pb-muted'},'Initiatives are anchors. Shared topics appear once, with a link to each initiative. Positions do not change your topic tree.'),
  h('p',{'aria-live':'polite'},map.graph.initiatives.length+' initiatives / '+map.shownTopics+' of '+map.graph.topics.length+' topics shown / '+map.graph.stats.saved+' saved links / '+map.graph.stats.candidates+' suggestions.'),
  map.graph.stats.saved===0&&h('p',{className:'pb-notice'},'No saved initiative-to-topic links yet. Dashed lines need your review.'),
  h('details',{className:'pin-layers'},h('summary',{},'Network layers'),
   ...[[candidates,setCandidates,'Show unreviewed suggestions'],[unlinked,setUnlinked,'Show topics without initiative links'],[topicLinks,setTopicLinks,'Show topic-to-topic connections'],[shared,setShared,'Show shared work between initiatives']].map(([value,set,name])=>h('label',{key:name},h('input',{type:'checkbox',checked:value,onChange:e=>{fitMode.current=true;set(e.target.checked);}}),name))),
  h('div',{className:'pin-tools'},h('label',{},'Choose a node',h('select',{'aria-label':'Choose an initiative or topic',value:selectedKey,onChange:e=>{
   const node=map.nodeMap.get(e.target.value);if(node)choose(node);else {const topic=map.graph.topics.find(t=>JSON.stringify(['topic',t.id])===e.target.value);if(topic)onSelect(topic.id);}
  }},h('option',{value:''},'Whole network'),
  h('optgroup',{label:'Initiatives'},...map.graph.initiatives.map(i=>h('option',{key:i.id,value:map.initiativeKey(i.id)},i.title))),
  h('optgroup',{label:'Topics'},...map.graph.topics.map(t=>h('option',{key:t.id,value:map.topicKey(t.id)},t.title))))),
   h('div',{className:'pb-row'},h('button',{type:'button','aria-label':'Zoom out',onClick:()=>{fitMode.current=false;update(c=>zoomNetwork(c,1/1.4,{x:size.width/2,y:size.height/2}));}},'-'),
    h('button',{type:'button','aria-label':'Zoom in',onClick:()=>{fitMode.current=false;update(c=>zoomNetwork(c,1.4,{x:size.width/2,y:size.height/2}));}},'+'),
    h('button',{type:'button','aria-label':'Fit initiative network',onClick:()=>{onSelect('');onSelectInitiative('');fit();}},'Fit all'))),
  h('div',{className:'pin-canvas',ref:frame},h('svg',{ref:svg,viewBox:`0 0 ${size.width} ${size.height}`,role:'group','aria-label':'Interactive initiative and topic network',tabIndex:0,
   onPointerDown:down,onPointerMove:move,onPointerUp:up,onPointerCancel:up,onKeyDown:e=>{if(e.target!==e.currentTarget)return;const steps={ArrowLeft:[40,0],ArrowRight:[-40,0],ArrowUp:[0,40],ArrowDown:[0,-40]};
    if(steps[e.key]){e.preventDefault();fitMode.current=false;update(c=>({...c,x:c.x+steps[e.key][0],y:c.y+steps[e.key][1]}));}if(e.key==='Escape')fit();}},
   h('g',{transform:`translate(${camera.x} ${camera.y}) scale(${camera.scale})`},
    ...map.edges.map(e=>h('path',{key:e.id,d:edgeCurve(e).path,className:'pin-edge','data-edge-type':e.type,'data-edge-state':e.state,
     strokeDasharray:e.state==='candidate'?'7 5':e.type==='topic'?'2 5':undefined,opacity:selectedNode&&!near.has(e.from.key)&&!near.has(e.to.key)?.12:1},
     h('title',{},e.type==='overlap'?'Shared topics or folder scopes, not a dependency':e.type==='topic'?'Recorded topic connection':e.state==='candidate'?'Suggested initiative-to-topic link':'Saved initiative-to-topic link'))),
    ...map.nodes.map((n,index)=>{const initiative=n.entity==='initiative',chosen=n.key===selectedKey,wide=200*camera.scale>50,showTitle=initiative||chosen||hover===n.key;
     return h('g',{key:n.key,'data-initiative-node':n.key,'data-node-kind':n.entity,'data-source-id':n.id,role:'button',tabIndex:0,'aria-label':(initiative?'Select initiative ':'Select topic ')+n.title,'aria-pressed':chosen,className:'pin-node',opacity:dim(n)?.2:1,
      onPointerDown:e=>e.stopPropagation(),onClick:()=>choose(n),onFocus:()=>setHover(n.key),onBlur:()=>setHover(''),onPointerEnter:()=>setHover(n.key),onPointerLeave:()=>setHover(''),
      onKeyDown:e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose(n);}}},
      h('title',{},(initiative?'Initiative: ':'Topic: ')+n.title),
      initiative?h('rect',{x:n.x-100,y:n.y-45,width:200,height:90,rx:12,fill:chosen?'var(--accent)':'var(--card,var(--bg))',stroke:'var(--accent)',strokeWidth:2}):
       h('circle',{cx:n.x,cy:n.y,r:n.radius,fill:chosen?'var(--accent)':'var(--card,var(--bg))',stroke:n.unlinked?'var(--muted)':'var(--accent)',strokeWidth:2,strokeDasharray:n.unlinked?'3 4':undefined}),
      showTitle&&h('text',{x:n.x,y:initiative?n.y-6:n.y+n.radius+16/camera.scale,textAnchor:'middle',fontSize:11/camera.scale,fill:chosen&&initiative?'var(--accent-fg)':'var(--text)'},
       ...wrapped(initiative&&!wide?'I'+(index+1):n.title,initiative?Math.max(8,Math.floor(200*camera.scale/6)):28).map((line,lineIndex)=>h('tspan',{key:lineIndex,x:n.x,dy:lineIndex?'1.2em':0},line))));
    })))),
  h('p',{className:'pin-legend'},'Boxes: initiatives. Circles: topics. Solid: saved links. Dashed: suggestions. Small labels expand when you zoom or select.'),
  h('p',{className:'pb-muted'},map.unlinkedCount+' topics have no initiative link in this view. They are not assigned to an initiative by folder membership.'),
  map.query&&!map.matches.size&&h('p',{className:'pb-notice'},'No matching initiative or topic. The existing network stays visible.'),
  selectedNode&&h('p',{className:'pin-selection'},(selectedNode.entity==='initiative'?'Initiative: ':'Topic: ')+selectedNode.title),
  h('small',{className:'pb-muted'},'Drag to move. Scroll, pinch or use the zoom buttons. No link is changed by moving around the map.'));
}
const CSS=`
.pin{min-width:0}.pin-layers{margin:12px 0}.pin-layers label{display:flex;gap:9px;align-items:center;margin:9px 0}.pin-layers input{width:auto!important;flex-shrink:0}.pin-tools{display:flex;align-items:end;justify-content:space-between;gap:10px;flex-wrap:wrap;margin:14px 0}.pin-tools>label{display:grid;gap:5px;min-width:0;flex:1}.pin-tools select{width:100%;max-width:100%;min-width:0;padding:8px;color:var(--text);background:var(--bg);border:1px solid var(--border);border-radius:6px}
.pin-canvas{width:100%;min-width:0;height:560px;max-height:65vh;min-height:330px;border:1px solid var(--border);border-radius:12px;background:var(--bg);overflow:hidden}.pin-canvas>svg{width:100%;height:100%;display:block;touch-action:none;cursor:grab}.pin-edge{fill:none;stroke:var(--accent);stroke-width:1.5}.pin-edge[data-edge-type=topic]{stroke:var(--muted)}.pin-edge[data-edge-type=overlap]{stroke-width:3}.pin-node{cursor:pointer}.pin-node:focus-visible>rect,.pin-node:focus-visible>circle{stroke:var(--text);stroke-width:5}.pin-node text{font-family:inherit;pointer-events:none}.pin-legend,.pin-selection{font-size:12px;line-height:1.6;overflow-wrap:anywhere}.pin .pb-row{flex-wrap:wrap}.pin small{display:block;line-height:1.6}
@media(max-width:700px){.pin-canvas{height:440px}.pin-tools>label{flex-basis:100%}}@media(forced-colors:active){.pin-node rect,.pin-node circle,.pin-edge{stroke:CanvasText}.pin-node text{fill:CanvasText}}
`;
