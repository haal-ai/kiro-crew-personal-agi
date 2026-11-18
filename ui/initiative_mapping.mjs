import React,{useEffect,useId,useState} from 'react';
const h=React.createElement,API='/api/apps/personal-hub/';

export default function MappingPanel({api,mapping={},initiatives=[],initialInitiative='',onChanged=()=>{},onOpenTopic=()=>{},onDirtyChange=()=>{}}){
 const prefix=useId(),[filter,setFilter]=useState(initialInitiative),[kind,setKind]=useState('all'),[history,setHistory]=useState(false),
  [editing,setEditing]=useState(null),[reason,setReason]=useState(''),[destination,setDestination]=useState(''),
  [busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
 useEffect(()=>{onDirtyChange(!!editing);return()=>onDirtyChange(false);},[editing?.id]);
 const rows=(mapping.proposals||[]).filter(p=>(history||p.status==='proposed')&&(!filter||p.initiative_id===filter)&&(kind==='all'||p.kind===kind)),
  available=initiatives.filter(i=>i.status!=='archived');
 async function suggest(){
  setBusy(true);setError('');setMessage('Comparing saved topic text with initiative purposes using the existing local embedding model...');
  try{
   const reply=await api.post(API+'initiative_mapping_suggest',filter?{initiative_ids:[filter]}:{},{signal:AbortSignal.timeout(100000)});
   await onChanged();setMessage(reply.added+' new candidate links saved for review. No link is applied.');
  }catch(e){setError(e.message+' Reload the list before retrying if the request timed out.');setMessage('No approval was sent.');}
  finally{setBusy(false);}
 }
 async function review(proposal,action){
  setBusy(true);setError('');
  try{
   await api.post(API+'initiative_mapping_review',{id:proposal.id,revision:proposal.revision,action,
    initiative_id:destination||proposal.initiative_id,reason:reason.trim()||proposal.reason},{signal:AbortSignal.timeout(30000)});
   setEditing(null);onDirtyChange(false);await onChanged();
   setMessage(action==='accept'?'One link accepted. All other candidate links stay separate.':'Candidate rejected. Repeating the same search does not restore it.');
  }catch(e){setError(e.message);}
  finally{setBusy(false);}
 }
 function edit(proposal){setEditing(proposal);setReason(proposal.reason);setDestination(proposal.initiative_id);setError('');}
 const button=(label,fn,props={})=>h('button',{type:'button',disabled:busy,onClick:fn,...props},label);
 return h('section',{className:'pb-card','aria-label':'Mapping review'},
  h('div',{className:'pb-row pb-between'},h('h3',{},'Map initiatives to topics and folders'),
   button('Find mapping candidates',suggest,{className:'pb-primary',disabled:busy||!!editing||!available.length})),
  h('p',{},'Compare initiative purposes with saved topic text. Then review each proposed topic link and folder link separately.'),
  h('p',{className:'pb-muted'},'This uses the topic builder\'s existing local embedding model. Similarity is a search lead, not proof. '
   +'Folders come only from captured source locations. Nothing is linked until you accept it.'),
  mapping.last_run&&h('p',{className:'pb-muted'},'Last search: '+mapping.last_run.initiatives_checked+' initiatives, '
   +mapping.last_run.topics_checked+' topics. '+mapping.last_run.limits),
  h('div',{className:'pb-row'},h('label',{htmlFor:prefix+'-initiative'},'Initiative'),
   h('select',{id:prefix+'-initiative',value:filter,disabled:busy||!!editing,onChange:e=>setFilter(e.target.value)},
    h('option',{value:''},'All initiatives'),...available.map(i=>h('option',{key:i.id,value:i.id},i.title))),
   h('label',{htmlFor:prefix+'-kind'},'Link type'),h('select',{id:prefix+'-kind',value:kind,disabled:busy||!!editing,onChange:e=>setKind(e.target.value)},
    h('option',{value:'all'},'Topics and folders'),h('option',{value:'topic'},'Topics'),h('option',{value:'folder'},'Folders')),
   h('label',{},h('input',{type:'checkbox',checked:history,disabled:!!editing,onChange:e=>setHistory(e.target.checked)}),' Show previous candidates')),
  busy&&h('p',{role:'status'},'Working. The list is saved in Personal AGI. Do not repeat the request.'),
  message&&h('p',{className:'pb-notice',role:'status'},message),error&&h('p',{className:'pb-error',role:'alert'},error),
  h('p',{},(mapping.pending||0)+' candidates await review. Showing '+Math.min(rows.length,40)+' of '+rows.length+' matching candidates.'),
  mapping.total>mapping.shown&&h('p',{className:'pb-notice'},'The saved history has '+mapping.total+' entries. This view is limited to '+mapping.shown+'.'),
  !rows.length&&h('p',{className:'pb-muted'},'No matching candidates. Create an initiative with its reason, then find candidates. You can also link any existing topic or folder manually.'),
  h('ul',{className:'pb-list'},...rows.slice(0,40).map(p=>h('li',{key:p.id},
   h('div',{className:'pb-row pb-between'},h('strong',{},p.initiative_title+' / '+p.kind),
    h('span',{className:'pb-tag'},p.status+(p.stale?' / needs a new search':''))),
   h('p',{},p.kind==='topic'?p.target.title:p.target.label),
   p.kind==='folder'&&h('p',{},h('code',{},p.target.locator)),
   h('p',{},p.reason),h('small',{className:'pb-muted'},'Local similarity: '+Math.round(p.score*100)+'%. Not confidence or approval.'),
   p.sources?.length>0&&h('details',{},h('summary',{},'Captured source references'),h('ul',{},...p.sources.map(s=>h('li',{key:s.id},s.title)))),
   p.status==='superseded'?h('p',{},'Saved history: a new search replaces this out-of-date suggestion. No review is implied.'):
    p.status!=='proposed'&&h('p',{},'Your review: '+p.review_reason),
   editing?.id===p.id?h('form',{'aria-label':'Review candidate',onSubmit:e=>{e.preventDefault();review(p,'accept');}},
    h('div',{className:'pi-field'},h('label',{htmlFor:prefix+'-destination'},'Assign to initiative'),h('select',{id:prefix+'-destination',value:destination,onChange:e=>setDestination(e.target.value),disabled:busy},
     ...available.map(i=>h('option',{key:i.id,value:i.id},i.title)))),
    h('div',{className:'pi-field'},h('label',{htmlFor:prefix+'-reason'},'Reason for this link'),h('textarea',{id:prefix+'-reason',value:reason,required:true,maxLength:6000,disabled:busy,onChange:e=>setReason(e.target.value)})),
    h('div',{className:'pb-row'},h('button',{type:'submit',className:'pb-primary',disabled:busy||p.stale||!reason.trim()},'Accept this link'),
     button('Reject candidate',()=>review(p,'reject')),button('Keep for later',()=>setEditing(null))))
   :h('div',{className:'pb-row'},p.status==='proposed'&&button('Review candidate',()=>edit(p),{disabled:busy||!!editing}),
    p.kind==='topic'&&!p.stale&&button('Open candidate topic',()=>onOpenTopic(p.target.id),{disabled:busy||!!editing}))))));
}
