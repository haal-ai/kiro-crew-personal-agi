import React from 'react';
import {topicColumns} from './topic_activity.mjs';
import {topicKnowledgeAction} from './knowledge_context.mjs';
const h=React.createElement;
export default function TopicBoard({topics=[],questions=[],active,onSelect,onAction,onCreate}){
  const columns=topicColumns(topics,questions),selected=topics.find(t=>t.id===active);
  const actions=selected&&h('section',{'aria-label':'Selected topic actions'},h('h3',{},selected.title),h('div',{className:'ph-topic-actions'},...[
    ['Connect','Find connections'],['Ask','Ask a question'],['Consolidate',topicKnowledgeAction(selected).label+(topicKnowledgeAction(selected).needsRefresh?' ↻':'')],['Reuse','Create output'],['refresh','Find what’s new']
  ].map(([action,label])=>h('button',{key:action,type:'button',onClick:()=>onAction(selected.id,action)},label))));
  return h('section',{'aria-label':'Your topics',className:'ph-topic-board'},
    h('style',{},`.ph-topic-columns{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}.ph-topic-lane{min-width:0;background:var(--card);color:var(--text);border:1px solid var(--border);border-radius:12px;padding:10px}.ph-topic-card{display:block;width:100%;text-align:left;margin:8px 0;white-space:normal;overflow-wrap:anywhere;background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:10px;padding:18px 12px;cursor:pointer}.ph-topic-card[aria-pressed=true]{border:2px solid var(--accent);padding:17px 11px}.ph-topic-card[data-age="1"]{padding-block:13px}.ph-topic-card[data-age="2"]{padding-block:9px}.ph-topic-card[data-age="3"]{padding-block:6px;font-size:.88em}.ph-topic-marks{display:flex;gap:10px;flex-wrap:wrap;margin-top:8px;font-size:12px;color:var(--muted)}.ph-topic-actions{display:flex;gap:8px;flex-wrap:wrap;margin-block:12px}@media(max-width:1000px){.ph-topic-columns{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:540px){.ph-topic-columns{grid-template-columns:minmax(0,1fr)}}`),
    h('style',{},`.ph-topic-tile{margin:8px 0 14px}.ph-topic-tile .ph-topic-card{margin:0 0 4px;min-height:44px}.ph-topic-knowledge-action{width:100%;min-height:44px;border:1px solid var(--border);border-radius:8px;background:var(--card);color:var(--text);text-align:left;padding:8px 12px;cursor:pointer}.ph-topic-knowledge-action[data-needs-refresh=true]{border-color:var(--accent)}.ph-topic-card:focus-visible,.ph-topic-knowledge-action:focus-visible{outline:2px solid var(--accent);outline-offset:3px}`),
    h('div',{className:'ph-row'},h('h2',{},'Your topics'),h('button',{type:'button',onClick:onCreate},'+ New topic')),
    actions,
    h('div',{className:'ph-topic-columns'},...columns.map((column,index)=>h('section',{key:column.label,className:'ph-topic-lane','aria-label':column.label},
      h('strong',{},column.label+' · '+column.topics.length),
      !column.topics.length&&h('p',{className:'ph-muted'},'—'),
      ...column.topics.map(topic=>{
        const linked=(topic.sources?.length||0)+(topic.references?.length||0),answers=questions.filter(q=>q.subject_id===topic.id&&q.template!=='connections').length,outputs=topic.runs?.filter(r=>r.outputs?.length).length||0;
        const knowledgeAction=topicKnowledgeAction(topic);
        return h('article',{key:topic.id,className:'ph-topic-tile'},h('button',{type:'button',className:'ph-topic-card','data-age':index,'aria-pressed':topic.id===active,onClick:()=>onSelect(topic.id)},
          h('strong',{},topic.title),h('div',{className:'ph-topic-marks'},h('span',{'aria-label':linked+' connected items',title:'Connected items'},'↗ '+linked),h('span',{'aria-label':answers+' recorded questions',title:'Questions; answer completion not inferred'},'? '+answers),h('span',{'aria-label':outputs+' generated outputs',title:'Generated outputs'},'▤ '+outputs),Number(topic.knowledge_summary?.current_version)>0&&h('span',{title:'Reviewed knowledge','aria-label':'Reviewed knowledge'},'✓'),(topic.knowledge_summary?.needs_refresh||topic.revisit?.length>0)&&h('span',{title:'Review needed','aria-label':'Review needed'},'↻')),
          h('small',{},topic.activity?new Date(topic.activity).toLocaleDateString(undefined,{month:'short',day:'numeric'}):'Date unknown')),
          h('button',{type:'button',className:'ph-topic-knowledge-action','data-needs-refresh':knowledgeAction.needsRefresh,'aria-label':knowledgeAction.label+' · '+topic.title+(knowledgeAction.needsRefresh?' · review needed':''),onClick:()=>onAction(topic.id,knowledgeAction.action)},knowledgeAction.label,knowledgeAction.needsRefresh&&h('span',{'aria-hidden':true},' ↻')));
      })))));
}
