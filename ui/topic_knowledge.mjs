import React,{useEffect,useRef,useState} from 'react';
import {safeKnowledgeURL,eligibleKnowledgeRuns} from './knowledge_context.mjs';
const h=React.createElement,API='/api/apps/personal-hub/';
const list=value=>Array.isArray(value)?value:[];
const label=value=>typeof value==='string'?value: value?.title||value?.name||value?.text||value?.description||value?.question||value?.reason||value?.id||'Unspecified';
const date=value=>{const d=new Date(value);return value&&!Number.isNaN(d.valueOf())?d.toLocaleDateString(): 'Date not recorded';};
const button=(text,onClick,disabled=false)=>h('button',{type:'button',onClick,disabled},text);

export default function TopicKnowledge({api,subject,Markdown,onBuild,onChanged,onStatus,report}){
  const [loadedRecord,setRecord]=useState(null),[loading,setLoading]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[rationale,setRationale]=useState('');
  const generation=useRef(0),request=useRef(0),locked=useRef(false),active=useRef(subject?.id),statusCallback=useRef(onStatus);
  statusCallback.current=onStatus;
  active.current=subject?.id;
  async function load(id,epoch){
    const serial=++request.current;
    setLoading(true);
    try{
      const status=await api.post(API+'knowledge_status',{subject_id:id},{signal:AbortSignal.timeout(30000)});
      if(active.current!==id||generation.current!==epoch||serial!==request.current)return null;
      setRecord(status);setError('');statusCallback.current?.(status);return status;
    }catch(e){if(active.current===id&&generation.current===epoch&&serial===request.current)setError(e.message||'Knowledge could not be loaded.');return null;}
    finally{if(active.current===id&&generation.current===epoch&&serial===request.current)setLoading(false);}
  }
  // Only read status on restore. Drafts and reviews require a direct button action.
  useEffect(()=>{const epoch=++generation.current;setRecord(null);setError('');setNotice('');setRationale('');setBusy(false);locked.current=false;if(subject?.id)load(subject.id,epoch);else setLoading(false);return()=>{generation.current++;};},[subject?.id]);
  const previousInputs=useRef(subject);
  useEffect(()=>{const before=previousInputs.current;previousInputs.current=subject;if(before?.id===subject?.id&&subject?.id&&(before?.runs!==subject.runs||before?.materials!==subject.materials||before?.references!==subject.references))load(subject.id,generation.current);},[subject?.id,subject?.runs,subject?.materials,subject?.references]);
  async function mutate(path,payload,success){
    if(locked.current||!subject?.id)return;
    const id=subject.id,epoch=generation.current;locked.current=true;setBusy(true);setError('');setNotice('');
    try{
      await api.post(API+path,{subject_id:id,...payload},{signal:AbortSignal.timeout(30000)});
      if(active.current!==id||generation.current!==epoch)return;
      setNotice(success);report?.(success);
      await load(id,epoch);
      try{await onChanged?.();}catch(e){if(active.current===id&&generation.current===epoch)setError('Saved. The topic list could not refresh: '+e.message);}
    }catch(e){
      if(active.current===id&&generation.current===epoch){await load(id,epoch);setError((e.message||'Request failed.')+' Check the saved status before trying again.');}
    }finally{if(active.current===id&&generation.current===epoch){locked.current=false;setBusy(false);}}
  }
  async function build(){
    if(locked.current||!onBuild)return;
    const id=subject.id,epoch=generation.current;locked.current=true;setBusy(true);setError('');
    try{await onBuild();if(active.current===id&&generation.current===epoch)await load(id,epoch);}
    catch(e){if(active.current===id&&generation.current===epoch)setError(e.message||'The overview could not finish.');}
    finally{if(active.current===id&&generation.current===epoch){locked.current=false;setBusy(false);}}
  }
  if(!subject)return null;
  const record=loadedRecord?.subject_id===subject.id?loadedRecord:null;
  const current=record?.current,proposals=list(record?.proposals),pending=proposals.filter(p=>['proposed','pending','draft'].includes(p.status||p.state||'proposed'));
  const references=[...list(subject.materials),...list(subject.references)];
  function citation(item,index){
    const source=references.find(s=>s.id===(item?.id||item?.source_id)),snapshot=item?.version?list(source?.versions).find((_,i)=>i+1===Number(item.version)):list(source?.versions).at(-1);
    const title=source?.title||item?.title||item?.id||item?.source_id||label(item),version=item?.version;
    const url=safeKnowledgeURL(item?.url||snapshot?.url||source?.url);
    return h('li',{key:index},url?h('a',{href:url,target:'_blank',rel:'noopener noreferrer'},title):h('span',{},title),version?' · snapshot v'+version:'',h('small',{className:'ph-muted'},' · '+(snapshot?.evidence_level||item?.evidence_level||'Cited reference; read coverage not established')));
  }
  function evidence(version){return h(React.Fragment,{},
    h('details',{},h('summary',{},'Citations · '+list(version.citations).length),h('ul',{},...list(version.citations).map(citation))),
    h('details',{},h('summary',{},'Originals & document proposals · '+list(version.documents).length),
      h('p',{className:'ph-muted'},'Keep / update / combine are recommendations. Originals stay in place.'),
      ...list(version.documents).map((doc,i)=>h('article',{key:i,className:'ph-card'},h('strong',{},label(doc)),h('span',{className:'ph-chip'},' '+(doc.action||doc.recommendation||'Keep original')),doc.reason||doc.rationale?h('p',{},doc.reason||doc.rationale):null,
        safeKnowledgeURL(doc.url||doc.original?.url)&&h('a',{href:safeKnowledgeURL(doc.url||doc.original?.url),target:'_blank',rel:'noopener noreferrer'},'Open original'))),
      !list(version.documents).length&&h('p',{},'No document recommendations recorded.')),
    list(version.gaps).length>0&&h('details',{},h('summary',{},'Open gaps · '+list(version.gaps).length),h('ul',{},...list(version.gaps).map((gap,i)=>h('li',{key:i},label(gap))))));}
  function text(version){return Markdown?h(Markdown,{content:version.text||''}):h('p',{className:'ph-prose',style:{whiteSpace:'pre-wrap'}},version.text||'No summary recorded.');}
  const available=eligibleKnowledgeRuns(subject).filter(run=>!proposals.some(p=>p.run_id===run.id));
  return h('section',{className:'ph-card ph-topic-knowledge','aria-label':'Saved topic knowledge'},
    h('style',{},`.ph-topic-knowledge{border-radius:16px}.ph-knowledge-flow{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:14px 0}.ph-knowledge-node{background:var(--bg);border:1px solid var(--border);border-radius:12px;padding:12px 16px;min-width:90px}.ph-knowledge-node strong{display:block;font-size:1.3em}.ph-knowledge-summary{max-height:16rem;overflow:auto;border-left:3px solid var(--accent);padding-left:16px;margin:16px 0}.ph-knowledge-proposal{border:1px solid var(--accent);border-radius:12px;padding:16px;margin-top:16px}.ph-topic-knowledge textarea{display:block;width:100%;box-sizing:border-box;min-height:64px}.ph-topic-knowledge a{overflow-wrap:anywhere}`),
    h('div',{className:'ph-row'},h('h2',{},'Knowledge'),h('span',{className:'ph-chip'},current?'✓ Reviewed v'+current.version:'Not reviewed'),record?.needs_refresh&&h('span',{className:'ph-chip'},'↻ Review needed')),
    h('div',{className:'ph-knowledge-flow','aria-label':'Knowledge evidence flow'},
      h('div',{className:'ph-knowledge-node'},h('strong',{},list(subject.materials).filter(s=>!s.withdrawn).length),'Linked inputs'),h('span',{'aria-hidden':true},'→'),
      h('div',{className:'ph-knowledge-node'},h('strong',{},current?'v'+current.version:'—'),'Reviewed knowledge'),h('span',{'aria-hidden':true},'→'),
      h('div',{className:'ph-knowledge-node'},h('strong',{},pending.length),'Awaiting review')),
    loading&&h('p',{role:'status'},'Checking saved knowledge…'),error&&h('p',{role:'alert'},error),notice&&h('p',{role:'status'},notice),
    current?h(React.Fragment,{},h('div',{className:'ph-knowledge-summary'},text(current)),h('small',{className:'ph-muted'},'Reviewed '+date(current.reviewed||current.created)+' · synthesis of cited evidence'),evidence(current)):!loading&&h('p',{},'Turn linked evidence into a saved understanding you can review and evolve.'),
    record?.needs_refresh&&h('details',{},h('summary',{},'Why review is needed'),h('ul',{},...list(record.reasons).map((reason,i)=>h('li',{key:i},label(reason)))),h('p',{},'This version stays visible and is excluded from factual reuse until refreshed and reviewed.')),
    h('div',{className:'ph-row'},onBuild&&button(current?'Propose update':'Create knowledge',build,busy||loading||!record),button('Refresh status',()=>load(subject.id,generation.current),busy||loading)),
    available.length>0&&h('details',{},h('summary',{},'Use a completed overview'),...available.map(run=>h('div',{className:'ph-row',key:run.id},h('small',{},(run.workflow?.name||'Overview')+' · '+date(run.updated||run.created)),button('Use completed overview',()=>mutate('knowledge_propose',{run_id:run.id,base_version:record.current_version},'Draft saved for your review.'),busy||loading||!record)))),
    ...pending.map(proposal=>h('article',{key:proposal.id,className:'ph-knowledge-proposal','aria-label':'Proposed knowledge update'},
      h('h3',{},'Proposed '+(current?'update':'understanding')),h('small',{},'Based on v'+proposal.base_version+' · '+date(proposal.created)+' · captured text only'),h('div',{className:'ph-knowledge-summary',tabIndex:0,'aria-label':'Proposed knowledge text'},text(proposal)),evidence(proposal),
      proposal.base_version!==record.current_version&&h('p',{role:'status'},'A newer version exists. Create a fresh proposal before approving.'),
      proposal.needs_refresh&&h('div',{role:'status'},h('p',{},'Evidence changed. Create a fresh proposal before approving.'),h('ul',{},...list(proposal.reasons).map((reason,i)=>h('li',{key:i},label(reason))))),
      h('label',{},'Review note (optional)',h('textarea',{value:rationale,onChange:e=>setRationale(e.target.value),'aria-label':'Knowledge review note'})),
      h('div',{className:'ph-row'},button('Approve',()=>mutate('knowledge_review',{proposal_id:proposal.id,action:'approve',base_version:proposal.base_version,rationale:rationale.trim()||'Explicit user approval after reviewing this knowledge proposal.'},'Knowledge version approved and saved.'),busy||loading||!!proposal.needs_refresh||proposal.base_version!==record.current_version),button('Reject',()=>mutate('knowledge_review',{proposal_id:proposal.id,action:'reject',base_version:proposal.base_version,rationale:rationale.trim()||'Explicit user rejection after reviewing this knowledge proposal.'},'Proposal rejected. Reviewed knowledge kept.'),busy||loading)))),
    list(record?.history).length>0&&h('details',{},h('summary',{},'Version history · '+record.history.length),h('p',{className:'ph-muted'},'Saved review snapshots. These do not establish that full original documents were read.'),...record.history.map((version,i)=>h('details',{key:version.version||i},h('summary',{},'v'+version.version+' · '+date(version.reviewed||version.created)),text(version),version.rationale&&h('p',{},'Review note: '+version.rationale),evidence(version)))));
}
