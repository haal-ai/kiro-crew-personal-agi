import React,{useState} from 'react';
import {knowledgeTreeModel} from './knowledge_tree_state.mjs';
import {clusterProfile,clusterTooltip,conciseSummary} from './cluster_profile_state.mjs';
const h=React.createElement;
export default function KnowledgeTree({clusters=[],domains=[],items=[],selected='',filter='',onSelect=()=>{}}){
 const model=knowledgeTreeModel(clusters,domains,filter),[expand,setExpand]=useState(false);
 const profiles=new Map(),profile=c=>{if(!profiles.has(c.id))profiles.set(c.id,clusterProfile(c,clusters,items));return profiles.get(c.id);};
 const node=(cluster,child=false)=>h('button',{type:'button',className:'pkt-select','aria-pressed':selected===cluster.id,
  'aria-label':'Open '+cluster.title,title:clusterTooltip(cluster,profile(cluster)),onClick:()=>onSelect(cluster.id)},
  h('span',{className:'pkt-node-mark','aria-hidden':true},child?'•':'◉'),
  h('span',{className:'pkt-node-copy'},h('strong',{},cluster.title),h('small',{},conciseSummary(cluster.summary,150))),
  h('span',{className:'pkt-node-count'},profile(cluster).count,h('small',{},profile(cluster).count===1?'source':'sources')));
 const branch=root=>h('li',{key:root.id,className:'pkt-root'},node(root),root.children.length>0&&h('details',{key:expand?'open':'fold',open:expand||Boolean(model.query)||root.children.some(c=>c.id===selected)},
  h('summary',{},root.children.length+' subcluster'+(root.children.length===1?'':'s')),
  h('ul',{className:'pkt-children'},...root.children.map(child=>h('li',{key:child.id},node(child,true))))));
 const group=(domain,roots)=>h('details',{className:'pkt-domain',key:domain.key+':'+expand,open:expand||Boolean(model.query)||roots.some(r=>r.id===selected||r.children.some(c=>c.id===selected))},
  h('summary',{},h('svg',{className:'pkt-domain-mark',width:25,height:25,viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','aria-hidden':true},h('rect',{x:2,y:3,width:20,height:18,rx:4}),h('path',{d:'M7 9h10M7 15h10M12 9v6'})),h('span',{},h('strong',{},domain.title),h('small',{},domain.summary)),
   h('span',{className:'pb-tag'},roots.length+' cluster'+(roots.length===1?'':'s'))),
  domain.needs_refresh&&h('small',{className:'pkt-note'},'Some cluster descriptions changed; this grouping awaits refresh.'),
  h('ul',{className:'pkt-roots'},...roots.map(branch)));
 return h('section',{className:'pkt','aria-label':'Knowledge tree'},h('style',{},CSS),
  h('div',{className:'pb-row pb-between'},h('div',{},h('strong',{},'Domains → clusters → subclusters'),h('small',{className:'pkt-note'},'Broad knowledge areas above the two topic levels. Select a topic to see its evidence.')),
   h('button',{type:'button',onClick:()=>setExpand(v=>!v)},expand?'Collapse all':'Expand all')),
  h('div',{className:'pkt-scroll'},...model.groups.map(d=>group(d,d.roots)),
   model.unassigned.length>0&&group({key:'__unassigned',title:model.groups.length?'Topics awaiting domain grouping':'Your topic hierarchy',
    summary:model.groups.length?'These topics remain individually accessible.':'AI domain grouping appears as knowledge processing advances.'},model.unassigned)),
  !model.groups.length&&!model.unassigned.length&&h('p',{className:'pb-muted'},model.query?'No topics match this search.':'Clusters will appear after the first semantic pass.'),
  model.groups.length>0&&h('small',{className:'pkt-note'},'Domains are AI navigation proposals. Scored cross-topic relationships remain visible in Network.'));
}
const CSS=`.pkt{padding:8px 0}.pkt-note{display:block;color:var(--muted);font-size:12px;margin:5px 0 10px}.pkt-scroll{max-height:600px;overflow:auto;margin-top:15px;padding-right:4px}.pkt-domain{border-top:1px solid var(--border);padding:12px 0}.pkt-domain>summary{display:flex;align-items:center;gap:12px;cursor:pointer;list-style:none}.pkt-domain>summary:before{content:'▸';color:var(--muted)}.pkt-domain[open]>summary:before{content:'▾'}.pkt-domain>summary strong{display:block;font-size:16px}.pkt-domain>summary small{display:block;line-height:1.5;color:var(--muted);font-size:12px;margin-top:3px}.pkt-domain>summary>span:nth-last-child(2){flex:1;min-width:0}.pkt-domain-mark{color:var(--accent);font-size:23px}.pkt-roots,.pkt-children{list-style:none;margin:12px 0 0 18px;padding:0 0 0 16px;border-left:1px solid var(--border)}.pkt-root{margin:7px 0}.pkt-root details>summary{font-size:11px;color:var(--muted);cursor:pointer;margin-left:34px}.pkt .pkt-select{width:100%;display:flex;align-items:center;gap:12px;text-align:left;padding:11px;border-color:transparent;background:transparent}.pkt-select[aria-pressed=true]{background:var(--accent-subtle,var(--bg-hover));border-color:var(--accent)}.pkt-node-mark{color:var(--accent);font-size:19px;flex-shrink:0}.pkt-node-copy{flex:1;min-width:0}.pkt-node-copy strong{display:block;font-size:14px;overflow-wrap:anywhere}.pkt-node-copy small{display:block;color:var(--muted);font-size:12px;line-height:1.5;margin-top:3px}.pkt-node-count{text-align:right;min-width:40px;font-size:14px}.pkt-node-count small{display:block;color:var(--muted);font-size:10px}.pkt-children{margin-top:4px}.pkt summary:focus-visible{outline:2px solid var(--accent);outline-offset:3px}@media(max-width:650px){.pkt-roots,.pkt-children{margin-left:5px;padding-left:8px}.pkt-domain>summary{flex-wrap:wrap;gap:8px}.pkt-scroll{max-height:490px}.pkt-node-copy small{display:none}.pkt .pkt-select{padding:10px 4px}}`;
