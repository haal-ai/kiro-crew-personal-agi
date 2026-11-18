import React,{useEffect,useRef,useState} from 'react';
import {priorWorkURL} from './prior_work.mjs';
import {gatherTopicEvidence} from './topic_evidence.mjs';
export {gatherTopicEvidence,topicEvidenceQueries} from './topic_evidence.mjs';
const h=React.createElement;
export default function TopicEvidenceDiscovery({api,subject,library={},scope={},onLink,report}){
  const [result,setResult]=useState(null),[selected,setSelected]=useState([]),[linked,setLinked]=useState([]),[busy,setBusy]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const generation=useRef(0),locked=useRef(false),active=useRef(subject?.id),scopeKey=JSON.stringify(scope);
  active.current=subject?.id;
  useEffect(()=>{generation.current++;locked.current=false;setResult(null);setSelected([]);setLinked([]);setBusy('');setError('');setNotice('');return()=>{generation.current++;};},[subject?.id,scopeKey]);
  async function discover(){
    if(locked.current||!subject?.id)return;
    const epoch=++generation.current,id=subject.id;locked.current=true;setBusy('search');setError('');setNotice('');setSelected([]);
    try{const value=await gatherTopicEvidence(api,subject,library,scope);if(generation.current===epoch&&active.current===id)setResult(value);}
    catch(e){if(generation.current===epoch&&active.current===id)setError(e.message||'Evidence search failed.');}
    finally{if(generation.current===epoch&&active.current===id){setBusy('');locked.current=false;}}
  }
  const known=new Set([...linked,...(subject?.references||[]).map(ref=>ref.key),...(subject?.sources||[]).map(id=>'source:'+id)]);
  const candidates=result?.subjectId===subject?.id?result.candidates:[],available=candidates.filter(candidate=>!known.has(candidate.key));
  async function connect(){
    if(locked.current||!onLink||!subject?.id)return;
    const epoch=generation.current,id=subject.id,items=available.filter(candidate=>selected.includes(candidate.key));
    if(!items.length)return;
    locked.current=true;setBusy('link');setError('');setNotice('');let count=0;
    try{
      for(const candidate of items){
        if(generation.current!==epoch||active.current!==id)return;
        if(candidate.subjectId!==id)throw Error('Topic changed. Find evidence again.');
        await onLink({...candidate,subjectId:id});
        if(generation.current!==epoch||active.current!==id)return;
        count++;setLinked(keys=>[...keys,candidate.key]);setSelected(keys=>keys.filter(key=>key!==candidate.key));
      }
      const message=count+' selected '+(count===1?'item connected.':'items connected.')+' Originals remain unchanged; unread references still need reading.';
      setNotice(message);report?.(message);
    }catch(e){if(generation.current===epoch&&active.current===id){const message=count+' connected; remaining items were not connected. '+(e.message||'Connection failed.');setError(message);report?.(message);}}
    finally{if(generation.current===epoch&&active.current===id){setBusy('');locked.current=false;}}
  }
  if(!subject)return null;
  return h('section',{className:'ph-card','aria-label':'Find more topic evidence'},
    h('div',{className:'ph-row'},h('h3',{},'More evidence'),h('button',{type:'button',disabled:!!busy,onClick:discover},busy==='search'?'Finding evidence…':'Find more evidence')),
    h('small',{className:'ph-muted'},'Presentations, documents and previous work · selected source scope only'),
    error&&h('p',{role:'alert'},error),notice&&h('p',{role:'status'},notice),
    result&&h(React.Fragment,{},h('p',{role:'status'},candidates.length+' suggestions'+(result.omitted?' · '+result.omitted+' omitted':'')+' · nothing selected automatically'),
      !candidates.length&&h('p',{},'No suggestions in these bounded searches. Check source coverage; this does not establish that no other work exists.'),
      candidates.length>0&&h(React.Fragment,{},h('div',{className:'ph-row'},h('label',{},h('input',{type:'checkbox',disabled:!!busy||!available.length,checked:!!available.length&&available.every(candidate=>selected.includes(candidate.key)),onChange:e=>setSelected(e.target.checked?available.map(candidate=>candidate.key):[])}),' Select all suggestions'),h('button',{type:'button',disabled:!!busy||!onLink||!available.some(candidate=>selected.includes(candidate.key)),onClick:connect},busy==='link'?'Connecting…':'Connect selected')),
        h('div',{style:{maxHeight:'32rem',overflowY:'auto'}},...candidates.map(candidate=>h('article',{key:candidate.key,style:{padding:'12px 0',borderBottom:'1px solid var(--border)',overflowWrap:'anywhere'}},
          h('label',{},h('input',{type:'checkbox',checked:selected.includes(candidate.key),disabled:!!busy||known.has(candidate.key),onChange:e=>setSelected(keys=>e.target.checked?[...keys,candidate.key]:keys.filter(key=>key!==candidate.key))}),h('strong',{},' '+candidate.title)),
          h('div',{className:'ph-muted'},candidate.kind||candidate.sourceType,known.has(candidate.key)?' · Connected':' · Suggested'),
          h('small',{className:'ph-muted'},candidate.sourceType==='repository_excerpt'||candidate.sourceType==='knowledge'?'Matched excerpt; full original not read.':'Reference or saved snapshot; unread original content is not established evidence.'),
          h('div',{className:'ph-row'},priorWorkURL(candidate.url)&&h('a',{href:priorWorkURL(candidate.url),target:'_blank',rel:'noopener noreferrer'},'Open original'),
            Array.isArray(candidate.outputs)&&candidate.outputs.length>0&&h('details',{},h('summary',{},'Files · '+candidate.outputs.length),...candidate.outputs.filter(output=>priorWorkURL(output.url)).map((output,i)=>h('p',{key:i},h('a',{href:priorWorkURL(output.url),target:'_blank',rel:'noopener noreferrer'},output.name),' · not read')))),
          candidate.snippet&&h('details',{},h('summary',{},'Returned excerpt'),h('p',{className:'ph-prose'},candidate.snippet)))))),
      h('details',{},h('summary',{},'Search coverage · '+result.queries.length+' queries'),...result.queries.map(query=>h('section',{key:query},h('strong',{},query),...result.coverage.filter(row=>row.query===query).map((row,i)=>h('p',{key:i},(row.name||'Source')+' · '+row.status+' · '+(row.detail||'Coverage unknown.'))))))));
}
