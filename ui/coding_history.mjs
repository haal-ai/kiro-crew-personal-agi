import React,{useState} from 'react';
const h=React.createElement;
export default function CodingHistory({api,query:initialQuery='',onCaptured=()=>{}}){
 const [query,setQuery]=useState(initialQuery),[providers,setProviders]=useState([]),[result,setResult]=useState(null),[selected,setSelected]=useState([]),
  [busy,setBusy]=useState(false),[error,setError]=useState(''),[note,setNote]=useState('');
 async function search(offset=0){
  setBusy(true);setError('');setNote('');setSelected([]);
  try{setResult(await api.post('/api/apps/personal-hub/coding_history',{action:'search',providers,query,offset},{signal:AbortSignal.timeout(30000)}));}
  catch(e){setResult(null);setError(e.message||String(e));}finally{setBusy(false);}
 }
 async function capture(){
  setBusy(true);setError('');
  try{
   const value=await api.post('/api/apps/personal-hub/coding_history',{action:'capture',providers:result.providers,query:result.query,offset:result.coverage.window_start,
    selected:result.items.filter(row=>selected.includes(row.id)).map(({id,revision})=>({id,revision}))},{signal:AbortSignal.timeout(30000)});
   onCaptured(value.evidence_ids);setNote(value.evidence_ids.length+' selected excerpts saved. Prepare a new evidence preview to use them.');setSelected([]);
  }catch(e){setError(e.message||String(e));}finally{setBusy(false);}
 }
 function changeQuery(value){setQuery(value);setResult(null);setSelected([]);setNote('');}
 return h('section',{className:'pb-card','aria-label':'Coding conversation sources'},
  h('h3',{},'Include work from Codex and Devin'),
  h('p',{className:'pb-muted'},'Search local conversation exports, review the text, then save selected excerpts. This is not direct access to client memory databases. Active sessions may not have a current export.'),
  h('details',{},h('summary',{},'What this reads'),
   h('p',{},'Codex: rollout files under ~/.codex/sessions and ~/.codex/archived_sessions.'),
   h('p',{},'Devin: history_*.md under ~/.local/share/devin/cli/summaries and ATIF exports under its transcripts folder.'),
   h('p',{},'No credential files, tool outputs or reasoning records are imported. Only the signed-in Crew dashboard owner can run this search. Saving uses your existing private knowledge store; normal configured processing can use these snapshots.')),
  h('div',{className:'pb-row'},...['codex','devin'].map(provider=>h('label',{key:provider},h('input',{type:'checkbox',checked:providers.includes(provider),disabled:busy,
   style:{width:'auto'},onChange:e=>{setProviders(previous=>e.target.checked?[...previous,provider]:previous.filter(p=>p!==provider));setResult(null);setSelected([]);setNote('');}}),' '+provider))),
  h('label',{style:{display:'grid',gap:6,margin:'12px 0'}},'Search phrase',h('input',{'aria-label':'Search coding conversations',value:query,maxLength:160,disabled:busy,onChange:e=>changeQuery(e.target.value)})),
  h('button',{type:'button',disabled:busy||!providers.length||query.trim().length<2,onClick:()=>search()},busy?'Working...':'Search conversation exports'),
  error&&h('p',{role:'alert',className:'pb-error'},error),note&&h('p',{role:'status'},note),
  result&&h(React.Fragment,{},h('p',{'aria-live':'polite'},result.items.length+' matching exports / '+result.coverage.scanned_files+' files read in this window / '+result.coverage.unsearched_files+' catalog files outside the successful reads.'),
   result.coverage.unavailable_providers.length>0&&h('p',{className:'pb-notice'},'No supported export folder found for: '+result.coverage.unavailable_providers.join(', ')),
   h('details',{},h('summary',{},'Coverage and limits'),h('ul',{},...result.limits.map(line=>h('li',{key:line},line))),
    h('p',{},result.coverage.bounded_files+' files partially read. '+result.coverage.unreadable_files+' unreadable files. '+(result.coverage.catalog_capped?'The file catalogue limit is reached.':'The file catalogue limit is not reached.'))),
   ...result.items.map(row=>h('details',{key:row.id,style:{margin:'10px 0',overflowWrap:'anywhere'}},
    h('summary',{},row.title),h('p',{},row.path),h('p',{},'Source date: '+(row.source_date||'Unknown')+'. This is a bounded excerpt.'),
    h('pre',{style:{whiteSpace:'pre-wrap',maxHeight:320,overflow:'auto'}},row.text),
    h('label',{},h('input',{type:'checkbox','aria-label':'Include '+row.title,checked:selected.includes(row.id),disabled:busy||selected.length>=20&&!selected.includes(row.id),style:{width:'auto'},
     onChange:e=>setSelected(previous=>e.target.checked?[...previous,row.id]:previous.filter(id=>id!==row.id))}),' Include this reviewed excerpt'))),
   h('div',{className:'pb-row'},h('button',{type:'button',disabled:busy||!selected.length,onClick:capture},'Save '+selected.length+' selected excerpts'),
    result.coverage.next_offset!=null&&h('button',{type:'button',disabled:busy,onClick:()=>search(result.coverage.next_offset)},'Search older exports'))));
}
