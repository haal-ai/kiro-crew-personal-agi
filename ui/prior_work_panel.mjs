import React,{useEffect,useRef,useState} from 'react';
import {findPriorWork,priorWorkURL} from './prior_work.mjs';
import {readRepositoryExcerpt} from './repository_sources.mjs';
const h=React.createElement;

export default function PriorWorkPanel({api,library,collections=[],includeNativeArtifacts=false,includeSharedKnowledge=false,includeAppSessions=false,includePresentationForge=false,ready=true,scopeControls,onOpenSubject,onPrepareQuestion}){
  const [query,setQuery]=useState(''),[result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[reading,setReading]=useState(null);
  const generation=useRef(0),scope=JSON.stringify([collections.map(c=>c.id||c.native_source_id),includeNativeArtifacts,includeSharedKnowledge,includeAppSessions,includePresentationForge]);
  useEffect(()=>{generation.current++;setResult(null);setReading(null);setError('');setBusy(false);},[scope,library]);
  useEffect(()=>()=>{generation.current++;},[]);
  function changeQuery(value){generation.current++;setQuery(value);setResult(null);setReading(null);setError('');setBusy(false);}
  async function search(event){
    event.preventDefault();const current=++generation.current;setBusy(true);setError('');setResult(null);setReading(null);
    try{const value=await findPriorWork(api,query,library,{collections,includeNativeArtifacts,includeSharedKnowledge,includeAppSessions,includePresentationForge});if(current===generation.current)setResult(value);}
    catch(e){if(current===generation.current)setError(e.message||'Search failed. Your sources were not changed.');}
    finally{if(current===generation.current)setBusy(false);}
  }
  async function read(item){
    const current=generation.current;setError('');
    try{const value=await readRepositoryExcerpt(api,item);if(current===generation.current)setReading(value);}
    catch(e){if(current===generation.current)setError(e.message||'Original unavailable. Search again to check its revision.');}
  }
  return h('section',{className:'ph-card','aria-label':'Find previous work',style:{minWidth:0}},
    h('h2',{},'Have I worked on this before?'),
    h('p',{},'Find earlier notes, documents and results.'),
    h('form',{'aria-label':'Find previous work',onSubmit:search},
      h('label',{htmlFor:'prior-work-topic',style:{display:'block',fontWeight:600}},'Topic or exact phrase'),
      h('div',{style:{display:'flex',flexWrap:'wrap',gap:8,marginBlock:8}},
        h('input',{id:'prior-work-topic',value:query,maxLength:200,placeholder:'For example: Agent Commander',onChange:e=>changeQuery(e.target.value),style:{flex:'1 1 200px',minWidth:0}}),
        h('button',{type:'submit',disabled:!ready||busy||!query.trim()},busy?'Finding previous work…':'Find previous work'))),
    h('small',{className:'ph-muted'},'Selected material only · exact phrase search'),
    h('details',{},h('summary',{},'What can I search?'),
      h('p',{},'Saved Personal AGI material'+(collections.length?' and '+collections.map(c=>c.name).join(', '):'')+(includeNativeArtifacts?', Crew artifact references':'')+(includeSharedKnowledge?', Crew Knowledge':'')+(includeAppSessions?', native Crew conversation search':'')+(includePresentationForge?', Presentation Forge output catalog':'')+'.'),
      h('p',{},'Conversation matches open in Crew; full transcripts are not copied. Unselected files and unread media remain outside coverage. Search does not generate an answer.'),
      h('details',{},h('summary',{},'Choose sources to search'),scopeControls)),
    busy&&h('p',{role:'status'},'Searching the selected sources. Results will show what was covered.'),
    error&&h('p',{role:'alert'},error),
    result&&h(React.Fragment,{},
      h('p',{role:'status'},result.items.length?result.items.length+' matching items.':result.coverage.some(c=>c.status==='unavailable')?'Some sources could not be searched. No matching items were returned from the sources checked; the result is incomplete.':'No matches in the searched sources. This does not mean you have never worked on this.'),
      h('small',{className:'ph-muted'},'Conversation and app-output references are not yet read evidence for an answer.'),
      h('button',{type:'button','aria-label':'Prepare a question about this topic',onClick:()=>onPrepareQuestion?.(result.query)},'Ask about this topic'),
      h('details',{},h('summary',{},'Search coverage and gaps'),h('p',{},'Checked: '+result.checkedAt),
        h('p',{},'Matches do not by themselves establish authorship or accepted conclusions.'),
        ...result.coverage.map((c,i)=>h('section',{key:i},h('strong',{},c.name+' — '+c.status),h('p',{},c.detail),c.details&&h('details',{},h('summary',{},'Exact coverage details'),h('pre',{style:{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}},JSON.stringify(c.details,null,2)))))),
      ...result.items.slice(0,5).map(renderItem),
      result.items.length>5&&h('details',{},h('summary',{},'Show '+(result.items.length-5)+' more results'),...result.items.slice(5).map(renderItem))),
    reading&&h('section',{'aria-label':'Prior work original excerpt',className:'ph-card'},h('h3',{},reading.title),h('p',{},'Exact original excerpt; source hash checked against the search result.'),h('pre',{style:{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}},reading.content),h('button',{type:'button',onClick:()=>setReading(null)},'Close original excerpt')));

  function renderItem(item){return h('article',{key:item.id,className:'ph-card',style:{overflowWrap:'anywhere'}},
        h('h3',{},item.title||'Untitled material'),h('small',{className:'ph-muted'},item.kind+(item.date?' · '+item.date.slice(0,10):'')),
        item.snippet&&h('details',{},h('summary',{},'Preview'),h('p',{style:{whiteSpace:'pre-wrap',lineHeight:1.65}},item.snippet)),
        h('div',{className:'ph-row'},
        item.subjectId&&h('button',{type:'button','aria-label':'Continue with this subject',onClick:()=>{setResult(null);setReading(null);onOpenSubject?.(item.subjectId);}},'Continue'),
        item.sourceType==='repository_excerpt'&&h('button',{type:'button','aria-label':'Read original excerpt: '+item.title,onClick:()=>read(item)},'Read original'),
        priorWorkURL(item.url)&&h('a',{href:priorWorkURL(item.url),target:'_blank',rel:'noopener noreferrer',style:{display:'inline-block',marginBlock:8}},item.sourceType==='app_output_reference'?'Open source app':'Open original')),
        item.outputs?.length>0&&h('details',{},h('summary',{},'Files ('+item.outputs.length+')'),...item.outputs.filter(output=>priorWorkURL(output.url)).map(output=>h('div',{key:output.url},h('a',{href:priorWorkURL(output.url),target:'_blank',rel:'noopener noreferrer'},output.name)))),
        !priorWorkURL(item.url)&&item.reference&&h('details',{},h('summary',{},'Original reference — no supported open action'),h('p',{},item.reference),h('p',{},'This reference is retained as evidence metadata. A local file path is not a web link.')),
        item.revision&&h('details',{},h('summary',{},'Source and revision'),h('p',{},item.repository?.relativePath||item.sourceType),h('p',{},'Source hash: '+(item.revision.sourceHash||item.revision.contentHash||'not supplied')),h('p',{},'Original and published copy are one evidence chain.')));
  }
}
