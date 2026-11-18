import React,{useEffect,useId,useRef,useState} from 'react';
import {initiativeGraph,initiativeGraphLayout} from './initiative_graph.mjs';
const h=React.createElement,PAGE_SIZE=6,API='/api/apps/personal-hub/initiatives';
const label=(a,b)=>String(a.title||a.label||'').localeCompare(String(b.title||b.label||''),'en-GB');

function titleLines(value,limit){
 const words=String(value).split(/\s+/).flatMap(w=>Array.from({length:Math.ceil(w.length/limit)},(_,i)=>w.slice(i*limit,(i+1)*limit)));
 const lines=[];for(const word of words){if(!lines.length||lines.at(-1).length+word.length+1>limit)lines.push(word);else lines[lines.length-1]+=' '+word;}
 return lines.slice(0,3).map((s,i)=>i===2&&lines.length>3?s.slice(0,-3)+'...':s);
}
function GraphNode({node,onClick,selected=false,source=false,relations=false}){
 const caption=source?'Initiative':relations?'Initiative':'Topic',action=source?'Manage initiative ':relations?'Focus initiative ':'Open topic ';
 return h('g',{className:'pim-node'+(source?' pim-source':'')+(node.state==='candidate'?' pim-candidate':''),
  role:'button',tabIndex:0,'aria-label':action+node.title,'aria-pressed':selected,
  onClick,onKeyDown:e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onClick();}}},
  h('title',{},node.title),
  h('rect',{x:node.x,y:node.y,width:node.width,height:node.height,rx:10}),
  h('text',{x:node.x+10,y:node.y+18,className:'pim-caption'},caption),
  ...titleLines(node.title,Math.max(8,Math.floor((node.width-20)/6.5))).map((line,i)=>h('text',{key:i,x:node.x+10,y:node.y+38+i*15},line)),
  h('text',{x:node.x+10,y:node.y+90,className:'pim-caption'},source?(node.status||'draft'):node.state==='saved'?'Saved':'Needs review'));
}

export default function KnowledgeInitiatives({api,filter='',initialFocus='',compact=false,selectedTopic='',onSelectTopic=()=>{},onManage=()=>{}}){
 const id=useId(),viewport=useRef(null),[view,setView]=useState(null),[error,setError]=useState(''),
  [focus,setFocus]=useState(initialFocus),[candidates,setCandidates]=useState(true),[mode,setMode]=useState('topics'),
  [page,setPage]=useState(0),[width,setWidth]=useState(600);
 async function load(){try{const data=await api.get(API,{signal:AbortSignal.timeout(30000)});setView(data);setError('');}catch(e){setError(e.message||String(e));}}
 useEffect(()=>{const controller=new AbortController();api.get(API,{signal:controller.signal}).then(setView).catch(e=>{if(!controller.signal.aborted)setError(e.message||String(e));});return()=>controller.abort();},[api]);
 useEffect(()=>{const el=viewport.current;if(!el)return;const observer=new ResizeObserver(entries=>setWidth(entries[0].contentRect.width));observer.observe(el);return()=>observer.disconnect();},[!!view]);
 useEffect(()=>{setPage(0);},[focus,mode,filter,candidates]);
 const graph=initiativeGraph(view||{},{includeCandidates:candidates}),query=filter.trim().toLocaleLowerCase('en-GB');
 const topics=new Map(graph.topics.map(t=>[t.id,t])),initiatives=new Map(graph.initiatives.map(i=>[i.id,i]));
 const textMatches=value=>String(value||'').toLocaleLowerCase('en-GB').includes(query);
 const choices=graph.initiatives.filter(i=>!query||textMatches(i.title+' '+i.why)||graph.topicLinks.some(e=>e.from===i.id&&textMatches(topics.get(e.to)?.title)));
 const current=compact?initiatives.get(initialFocus):choices.find(i=>i.id===focus)||choices[0],all=mode==='topics'
  ?graph.topicLinks.filter(e=>e.from===current?.id).map(e=>({...topics.get(e.to),state:e.state,proposal:e.proposal}))
  :graph.overlaps.filter(e=>e.from===current?.id||e.to===current?.id).map(e=>({...initiatives.get(e.from===current.id?e.to:e.from),state:e.state,overlap:e}));
 const matching=all.filter(n=>!query||textMatches(current?.title+' '+current?.why)||textMatches(n.title)).sort(label);
 const offset=Math.min(page*PAGE_SIZE,Math.max(0,Math.ceil(matching.length/PAGE_SIZE)-1)*PAGE_SIZE),shown=matching.slice(offset,offset+PAGE_SIZE);
 const layout=initiativeGraphLayout(current||{},shown,width);
 function choose(value){setFocus(value);setPage(0);onSelectTopic('');}
 function open(node){if(mode==='topics')onSelectTopic(node.id);else choose(node.id);}
 if(!view)return h('section',{'aria-label':'Initiative knowledge map'},h('p',{role:error?'alert':'status'},error||'Loading initiatives and topic links...'),
  error&&h('button',{type:'button',onClick:load},'Retry initiative map'));
 if(compact)return h('section',{className:'pb-card pim','aria-label':'Selected initiative'},h('style',{},CSS),
  h('h3',{},current?.title||'Initiative unavailable'),current&&h(React.Fragment,{},h('small',{className:'pb-muted'},current.status||'draft'),h('p',{},current.why||'No purpose is saved.'),
   h('button',{type:'button',onClick:()=>onManage(current.id)},'Review links for this initiative'),
   ...[['Saved topics','saved'],['Suggested topics - need review','candidate']].map(([title,state])=>h('div',{key:state},h('h4',{},title),
    h('ul',{className:'pb-list'},...graph.topicLinks.filter(e=>e.from===current.id&&e.state===state).map(e=>h('li',{key:e.to},h('button',{type:'button',onClick:()=>onSelectTopic(e.to)},topics.get(e.to)?.title)))),
    !graph.topicLinks.some(e=>e.from===current.id&&e.state===state)&&h('p',{className:'pb-muted'},'None saved.'))),
   h('h4',{},'Shared work with other initiatives'),h('p',{className:'pb-muted'},'Shared topics or folder scopes, not a dependency.'),
   h('ul',{className:'pb-list'},...graph.overlaps.filter(e=>e.from===current.id||e.to===current.id).map(e=>h('li',{key:e.from+e.to},
    initiatives.get(e.from===current.id?e.to:e.from)?.title+' / '+(e.state==='saved'?'saved overlap':'suggested overlap'))))));
 return h('section',{className:'pim','aria-label':'Initiative knowledge map'},h('style',{},CSS),
  h('h3',{},'Initiatives and topics'),
  h('p',{className:'pb-muted'},'Initiative = why. Topic = what. Folder = where. These are separate links.'),
  h('p',{'aria-live':'polite'},graph.initiatives.length+' initiatives / '+graph.topics.length+' topics / '+graph.stats.saved+' saved topic links / '+graph.stats.candidates+' suggested topic links shown.'),
  graph.stats.saved===0&&h('p',{className:'pb-notice'},'No saved initiative-to-topic links yet. Dashed lines are suggestions, not approved links.'),
  h('div',{className:'pim-controls'},
   h('label',{htmlFor:id+'-focus'},'Focus initiative'),
   h('select',{id:id+'-focus',value:current?.id||'',onChange:e=>choose(e.target.value)},
    !choices.length&&h('option',{value:''},'No matching initiatives'),...choices.map(i=>h('option',{key:i.id,value:i.id},i.title))),
   h('label',{className:'pim-check'},h('input',{type:'checkbox',checked:candidates,onChange:e=>setCandidates(e.target.checked)}),' Show unreviewed suggestions')),
  h('div',{className:'pb-row',role:'group','aria-label':'Initiative relationship view'},
   ...[['topics','Topics'],['initiatives','Between initiatives']].map(([value,name])=>h('button',{key:value,type:'button','aria-pressed':mode===value,className:mode===value?'pb-primary':'',onClick:()=>setMode(value)},name))),
  current&&h('div',{className:'pim-purpose'},h('strong',{},current.title),h('small',{},current.status||'draft'),h('p',{},current.why||'No purpose is saved yet.'),
   h('button',{type:'button',onClick:()=>onManage(current.id)},'Review links for this initiative')),
  mode==='initiatives'&&h('p',{className:'pb-muted'},'Lines mean shared topics or folder scopes. They do not mean that one initiative depends on another.'),
  h('div',{className:'pim-legend','aria-label':'Map legend'},h('span',{},h('i',{}),'Saved link or saved overlap'),h('span',{},h('i',{className:'pim-dash'}),'Suggestion / needs review')),
  h('div',{ref:viewport,className:'pim-viewport',role:'region','aria-label':'Initiative graph','tabIndex':0},
   current&&shown.length?h('svg',{width:layout.width,height:layout.height,viewBox:`0 0 ${layout.width} ${layout.height}`,role:'group','aria-label':mode==='topics'?'Initiative to topic links':'Shared work between initiatives'},
    ...layout.targets.map(n=>h('path',{key:'edge:'+n.id,className:'pim-edge',fill:'none',strokeDasharray:n.state==='candidate'?'6 5':undefined,
     d:`M${layout.source.x+layout.source.width},${layout.source.y+50} C${layout.width/2},${layout.source.y+50} ${layout.width/2},${n.y+50} ${n.x},${n.y+50}`})),
    h(GraphNode,{node:layout.source,source:true,onClick:()=>onManage(current.id)}),
    ...layout.targets.map(n=>h(GraphNode,{key:n.id,node:n,relations:mode==='initiatives',selected:mode==='topics'&&selectedTopic===n.id,onClick:()=>open(n)})))
    :h('p',{className:'pb-muted'},!current?'Create an initiative with its purpose to see its links.':mode==='topics'?'No links in this view. Review mapping candidates or select topics in Initiatives. Nothing is approved automatically.':'No shared topics or folder scopes in this view.')),
  matching.length>0&&h('div',{className:'pb-row pb-between',style:{marginTop:10}},h('small',{},'Showing '+(offset+1)+'-'+(offset+shown.length)+' of '+matching.length),
   h('div',{className:'pb-row'},h('button',{type:'button',disabled:offset===0,onClick:()=>setPage(p=>Math.max(0,p-1))},'Previous links'),
    h('button',{type:'button',disabled:offset+shown.length>=matching.length,onClick:()=>setPage(p=>p+1)},'Next links'))),
  shown.length>0&&h('ul',{className:'pb-list pim-links','aria-label':'Visible map links'},...shown.map(n=>h('li',{key:n.id},
   h('button',{type:'button',onClick:()=>open(n)},n.title),h('small',{},n.state==='saved'?'Saved':'Suggestion / needs review'),
   n.overlap&&h(React.Fragment,{},h('p',{},n.overlap.savedTopics.length+' saved shared topics; '+n.overlap.savedFolders.length+' saved shared folder scopes.'),
    h('p',{},n.overlap.candidateTopics.length+' suggested shared topics; '+n.overlap.candidateFolders.length+' suggested shared folder scopes.'),
    h('details',{},h('summary',{},'Why these initiatives connect'),
     ...[['Saved topic',n.overlap.savedTopics],['Saved folder',n.overlap.savedFolders],['Suggested topic',n.overlap.candidateTopics],['Suggested folder',n.overlap.candidateFolders]].flatMap(([kind,rows])=>rows.map((row,index)=>h('p',{key:kind+index},kind+': '+(row.title||row.label||row.locator))))))))),
  h('details',{className:'pim-unlinked'},h('summary',{},graph.unlinkedTopics.length+' topics have no saved initiative link'),
   h('p',{className:'pb-muted'},'Suggestions do not count as saved links. All topics remain available in Tree and Network.'),
   h('ul',{className:'pb-list'},...graph.unlinkedTopics.filter(t=>!query||textMatches(t.title)).slice(0,20).map(t=>h('li',{key:t.id},h('button',{type:'button',onClick:()=>onSelectTopic(t.id)},t.title)))),
   graph.unlinkedTopics.length>20&&h('small',{},'The first 20 matching topics are shown here. Use search or Tree to find the others.')));
}
const CSS=`
.pim{min-width:0}.pim h3{margin-top:0}.pim-controls{display:grid;gap:8px;margin:14px 0}.pim-controls select{min-width:0;width:100%;max-width:100%;padding:9px;background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:6px}
.pim-check{display:flex;align-items:center;gap:9px}.pim-check input{width:auto;flex-shrink:0}.pim-purpose{border-left:3px solid var(--accent);padding:12px;margin:16px 0;background:var(--bg-hover);overflow-wrap:anywhere}.pim-purpose>small{margin-left:9px;color:var(--muted)}
.pim-legend{display:flex;flex-wrap:wrap;gap:12px;font-size:12px;margin:12px 0}.pim-legend span{display:flex;align-items:center;gap:7px}.pim-legend i{width:25px;border-top:2px solid var(--accent)}.pim-legend .pim-dash{border-top-style:dashed}
.pim-viewport{width:100%;min-width:0;max-height:650px;overflow:auto;border:1px solid var(--border);border-radius:10px;background-image:radial-gradient(var(--border) 1px,transparent 1px);background-size:16px 16px}.pim-viewport>p{padding:16px}.pim-viewport svg{display:block;max-width:100%;height:auto}
.pim-edge{stroke:var(--accent);stroke-width:1.6}.pim-node{cursor:pointer}.pim-node rect{fill:var(--bg);stroke:var(--border);stroke-width:1.5}.pim-source rect,.pim-node[aria-pressed=true] rect{fill:var(--bg-hover);stroke:var(--accent);stroke-width:2}.pim-candidate rect{stroke-dasharray:5 4}.pim-node text{font-family:inherit;font-size:12px;fill:var(--text)}.pim-node .pim-caption{font-size:10px;fill:var(--muted)}.pim-node:focus-visible rect{stroke:var(--text);stroke-width:3}
.pim-links li{overflow-wrap:anywhere;padding:10px 0;border-bottom:1px solid var(--border)}.pim-links li>button{text-align:left;max-width:100%;white-space:normal}.pim-links li>small{display:block;color:var(--muted);margin-top:5px}.pim-links p{margin:6px 0}.pim-unlinked{margin-top:18px}.pim-unlinked button{max-width:100%;white-space:normal;text-align:left}.pim .pb-row{flex-wrap:wrap}
@media(forced-colors:active){.pim-node rect,.pim-edge{stroke:CanvasText}.pim-node text{fill:CanvasText}}
`;
