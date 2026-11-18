import React,{useState,useEffect,useRef} from 'react';
import {findPriorWork,priorWorkURL} from './prior_work.mjs';
import {connectionCandidates,connectionPrompt,parseConnections,previousTopicAnswers} from './connection_review.mjs';
import {nativeLaunch} from './native.mjs';
import {beginActivity,updateActivity,activityRecords} from './activity_state.mjs';
const h=React.createElement,ROOT='/api/apps/personal-hub/';
export default function ConnectionAssistant({api,subject,library,scope,model,models=[],NativePanel,TextCapture,request,onConsumed,onLink,onRemove,report,onRefresh}){
  const [focus,setFocus]=useState(subject.purpose||''),[web,setWeb]=useState(false),[chosenModel,setChosenModel]=useState(model||''),[busy,setBusy]=useState(false),[slot,setSlot]=useState(''),[candidates,setCandidates]=useState([]),[proposal,setProposal]=useState(null),[coverage,setCoverage]=useState([]),[dismissed,setDismissed]=useState([]),[linked,setLinked]=useState([]);
  const generation=useRef(0),context=useRef(null),consumed=useRef(null),scopeKey=JSON.stringify(scope);
  const latest=(library.daily_questions||[]).filter(q=>q.subject_id===subject.id&&q.template==='connections').at(-1);
  const connectedKeys=new Set([...linked,...(subject.references||[]).map(r=>r.key)]);
  useEffect(()=>{if(!chosenModel&&model)setChosenModel(model);},[model]);
  useEffect(()=>{generation.current++;context.current=null;setSlot('');setProposal(null);setCandidates([]);setCoverage([]);setBusy(false);},[scopeKey]);
  useEffect(()=>()=>{generation.current++;},[]);
  async function collect(key=slot,packet=context.current){
    if(!key)return;
    const current=generation.current,data=await api.get('/api/chat/slots/'+encodeURIComponent(key),{signal:AbortSignal.timeout(20000)});if(current!==generation.current)return false;
    if(data.running)return false;
    const messages=data.messages||[],lastUser=messages.findLastIndex(m=>m.role==='user'),reply=messages.slice(lastUser+1).findLast(m=>m.role==='assistant');
    if(!packet){const prompt=messages[lastUser]?.content||'',raw=prompt.split('\nCONNECTION_PACKET\n')[1];if(!raw)throw Error('This saved conversation has no recoverable proposal packet.');const restored=JSON.parse(raw);if(restored.topic?.id!==subject.id||restored.scopeKey!==scopeKey)throw Error('Topic or source scope changed. Find connections again; the earlier conversation remains available.');packet={candidates:restored.candidates,web:prompt.includes('You may use available native web_search')};}
    if(!reply?.content){if(messages.slice(lastUser+1).some(m=>m.role==='error'))throw Error('Native exploration failed. Inspect its conversation; no connections were saved.');return false;}
    const value=parseConnections(reply.content,packet.candidates,{web:packet.web});setProposal(value);setBusy(false);report('Connection proposals ready. Choose what belongs; nothing linked automatically.');return true;
  }
  async function start(refresh=false){
    if(busy)return;if(!chosenModel){report('Choose an existing model for connection suggestions.');return;}
    const current=++generation.current;setBusy(true);setSlot('');setProposal(null);setDismissed([]);setLinked([]);
    const activity=beginActivity('Finding connections for '+subject.title,{detail:'Searching selected sources and earlier answers…'});
    try{
      const searches=[subject.title,...(focus.trim()&&focus.trim()!==subject.title?[focus.trim().split(/[\n;,]/)[0].slice(0,200)]:[])];
      const [results,answers]=await Promise.all([Promise.all(searches.map(q=>findPriorWork(api,q,library,scope))),previousTopicAnswers(api,subject.id,library.daily_questions||[])]);if(current!==generation.current)return;
      const result={items:[...new Map(results.flatMap(r=>r.items).map(item=>[item.id,item])).values()],coverage:results.flatMap((r,i)=>r.coverage.map(c=>({...c,name:searches[i]+' · '+c.name})))};
      const items=connectionCandidates(result,subject);setCandidates(items);setCoverage(result.coverage);context.current={candidates:items,web};
      const key='personal-hub-question-connect-'+Date.now();setSlot(key);
      await api.post(ROOT+'daily_question',{slot:key,subject_id:subject.id,subject:subject.title,question:(refresh?'Find what is new: ':'Find connections: ')+subject.title,template:'connections',sources:[],coverage:{web:web?'explicitly_requested':'not_requested',conversations:'references_only'}});
      if(current!==generation.current){setBusy(false);return;}
      await nativeLaunch(api,key,connectionPrompt(subject,focus,items,{refresh,web,questions:library.daily_questions||[],answers,scopeKey}),chosenModel,{memory_mode:'persistent',activityLabel:(refresh?'Finding what is new: ':'Finding connections: ')+subject.title});
      await onRefresh();report('Agent exploring this topic. Proposals and native controls appear below.');
    }catch(error){updateActivity(activity,{state:'error',detail:error.message});if(current===generation.current){setBusy(false);report(error.message);}}
    finally{if(activityRecords().find(r=>r.id===activity)?.state==='running')updateActivity(activity,{state:'complete',detail:'Source search finished. Follow the agent activity for its response.'});}
  }
  useEffect(()=>{if(!request?.start||request.subjectId!==subject.id||consumed.current===request.nonce)return;consumed.current=request.nonce;onConsumed();start(request.mode==='refresh');},[request]);
  useEffect(()=>{
    if(!busy||!slot||proposal)return;
    let live=true,polling=false;const started=Date.now();
    const timer=setInterval(async()=>{
      if(polling)return;
      if(!live||Date.now()-started>120000){clearInterval(timer);if(live){setBusy(false);report('Automatic collection paused. Inspect the native conversation and collect when ready; the agent was not stopped.');}return;}
      polling=true;
      try{
        const current=generation.current,data=await api.get('/api/chat/slots/'+encodeURIComponent(slot),{signal:AbortSignal.timeout(15000)});
        if(!live||current!==generation.current||data.running)return;
        const reply=(data.messages||[]).findLast(m=>m.role==='assistant');
        if(reply?.content&&context.current){setProposal(parseConnections(reply.content,context.current.candidates,{web:context.current.web}));setBusy(false);clearInterval(timer);report('Connection proposals ready. Choose what belongs; nothing linked automatically.');}
        else if((data.messages||[]).some(m=>m.role==='error')){setBusy(false);clearInterval(timer);report('Native exploration needs attention. Inspect its conversation.');}
      }catch(error){if(live){setBusy(false);clearInterval(timer);report(error.message);}}
      finally{polling=false;}
    },2000);
    return()=>{live=false;clearInterval(timer);};
  },[busy,slot,proposal]);
  async function accept(item){setBusy(true);try{await onLink({...item,subjectId:subject.id});setLinked(ids=>[...ids,item.key]);}catch(error){report(error.message);}finally{setBusy(false);}}
  return h('section',{'aria-label':'Connection assistant',className:'ph-card'},h('h2',{},request?.mode==='refresh'?'Find what’s new':'Find connections'),
    h('strong',{},subject.title),h('details',{},h('summary',{},'What matters? (optional)'),h(TextCapture,{api,label:'Aspects to explore',value:focus,onChange:setFocus,report}),h('small',{},'Leave blank to let the agent suggest useful angles.')),
    h('div',{className:'ph-row'},h('label',{},'Model ',h('select',{'aria-label':'Connection model',value:chosenModel,disabled:busy,onChange:e=>setChosenModel(e.target.value)},h('option',{value:''},'Choose model'),...models.filter(m=>m!=='auto').map(m=>h('option',{key:m,value:m},m)))),h('label',{},h('input',{type:'checkbox',checked:web,disabled:busy,onChange:e=>setWeb(e.target.checked)}),' Include web research')),
    h('div',{className:'ph-row'},h('button',{type:'button',disabled:busy||!chosenModel,onClick:()=>start(request?.mode==='refresh')},busy?'Exploring…':'Suggest connections'),latest&&!slot&&h('button',{type:'button',onClick:()=>{setSlot(latest.slot);collect(latest.slot).catch(e=>report(e.message));}},'Reopen last exploration')),
    proposal&&h('section',{},h('p',{},proposal.summary),...proposal.suggestions.filter(item=>!dismissed.includes(item.key)).map(item=>h('article',{key:item.key,className:'ph-card'},h('strong',{},item.title),h('small',{},' · '+(item.aspect||item.sourceType)),h('p',{},item.reason),h('div',{className:'ph-row'},priorWorkURL(item.url)&&h('a',{href:priorWorkURL(item.url),target:'_blank',rel:'noopener noreferrer'},'Open original'),h('button',{type:'button',disabled:busy||connectedKeys.has(item.key),onClick:()=>accept(item)},connectedKeys.has(item.key)?'Connected':'Connect'),h('button',{type:'button',onClick:()=>setDismissed(ids=>[...ids,item.key])},'Dismiss'))))),
    slot&&h('details',{},h('summary',{},'Agent conversation and controls'),h(NativePanel,{slot}),h('button',{type:'button',onClick:()=>collect().catch(e=>report(e.message))},'Collect settled proposals')),
    h('details',{},h('summary',{},'Connected references · '+(subject.references?.length||0)),...(subject.references||[]).map(ref=>h('p',{key:ref.key},h('a',{href:priorWorkURL(ref.url),target:'_blank',rel:'noopener noreferrer'},ref.title),' · reference only ',h('button',{type:'button',disabled:busy,onClick:async()=>{try{if(onRemove)await onRemove(ref);else{await api.post(ROOT+'topic_reference',{id:subject.id,reference:ref,remove:true});await onRefresh();}setLinked(ids=>ids.filter(id=>id!==ref.key));}catch(error){report(error.message);}}},'Disconnect')))),
    coverage.length>0&&h('details',{},h('summary',{},'Search coverage'),...coverage.map((c,i)=>h('p',{key:i},c.name+' · '+c.status+' · '+c.detail))));
}
