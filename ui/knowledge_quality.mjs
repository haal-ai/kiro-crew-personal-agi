import React,{useState} from 'react';
const h=React.createElement;
export default function KnowledgeQuality({state,api,refresh,disabled=false}){
 const [error,setError]=useState(''),[busy,setBusy]=useState(false),[role,setRole]=useState('repair');
 const q=state.quality||{},roles=q.roles||{},items=(state.items||[]).filter(i=>i.quality?.role===role);
 async function apply(){setBusy(true);setError('');try{await api.post('/api/apps/personal-hub/brain_quality',{action:'apply'},{signal:AbortSignal.timeout(30000)});await refresh();}catch(e){setError(e.message);}finally{setBusy(false);}}
 return h('section',{className:'pb-card','aria-label':'Knowledge content review'},
  h('h3',{},'Semantic knowledge, less clutter'),
  h('p',{},'AI identifies domains and clusters, then reviews one cluster at a time. Memories with findings, decisions and history stay available. Local checks only identify obvious empty captures and greetings.'),
  h('p',{className:'pb-muted'},q.captured+' captured items · '+q.semantic_candidates+' candidates for AI · '+(roles.preference||0)+' preferences · '+(roles.history||0)+' history records · '+(roles.repair||0)+' captures needing repair'),
  !state.config.economical&&h('button',{type:'button',className:'pb-primary',onClick:apply,disabled:disabled||busy},busy?'Preparing content review…':'Apply economical AI organization'),
  state.config.economical&&h('small',{},'Economical semantic organization is on. Source versions, previous topics and lifecycle histories are retained. AI calls still use your chosen model.'),
  error&&h('p',{className:'pb-error'},error),
  state.config.economical&&h('details',{},h('summary',{},'Review content routing and omissions'),
   h('label',{},'Content role',h('select',{'aria-label':'Content role',value:role,onChange:e=>setRole(e.target.value)},...['repair','preference','history','knowledge_and_history','uncertain','incidental','knowledge'].map(r=>h('option',{key:r,value:r},r.replaceAll('_',' '))))),
   h('p',{},items.length+' records. Showing up to 30. Routing is not factual verification.'),
   h('ul',{},...items.slice(0,30).map(i=>h('li',{key:i.id},h('strong',{},i.title),h('p',{},i.quality.reason),h('small',{},i.status==='archived'?'Recoverably archived snapshot; original retained':i.quality.ai_reviewed?'AI-reviewed content role':'Local content check'))))));
}
