import React,{useEffect,useRef,useState} from 'react';
import {useNavigate} from '@kirocrew/app-sdk';
import CodingHistory from './coding_history.mjs';
const h=React.createElement,API='/api/apps/personal-hub/lifecycle_history';
const active=run=>['ready','drafting','reviewing'].includes(run?.status);
const opts=()=>({signal:AbortSignal.timeout(30000)});

// Plain progress for a running history: which AI step, and how long it has run.
const STEPS={ready:['Starting',0],drafting:['Step 1 of 2: the AI writes the history',1],reviewing:['Step 2 of 2: the AI checks dates and citations',2]};
export function RunProgress({run}){
 const [,tick]=useState(0);useEffect(()=>{const t=setInterval(()=>tick(n=>n+1),1000);return()=>clearInterval(t);},[]);
 const [label,step]=STEPS[run.status]||['Working',0],start=Date.parse(run.created||''),secs=Number.isFinite(start)?Math.max(0,Math.round((Date.now()-start)/1000)):null;
 return h('div',{role:'status','aria-live':'polite',style:{marginTop:8}},h('strong',{},'Personal AGI is working · '+label),h('progress',{max:2,value:step,style:{display:'block',width:'100%',marginTop:6},'aria-label':'History progress'}),h('small',{className:'pb-muted'},(secs!=null?Math.floor(secs/60)+' min '+String(secs%60).padStart(2,'0')+' s so far. ':'')+'Each step takes up to 4 minutes. You can leave this page; the history is saved when done.'));
}
export default function LifecycleHistoryPanel({api,clusters=[],selected,disabled=false}){
 const navigate=useNavigate(),[kind,setKind]=useState('application'),[target,setTarget]=useState(''),[catalog,setCatalog]=useState({applications:[],clusters:[]}),[state,setState]=useState({histories:[],runs:[]}),[history,setHistory]=useState(''),[revision,setRevision]=useState(''),[plan,setPlan]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[note,setNote]=useState(''),[view,setView]=useState('History');
 const mounted=useRef(false),reading=useRef(0),seq=useRef(0),operation=useRef(null),current=useRef({});
 const [codingEvidence,setCodingEvidence]=useState({target:'',ids:[]});
 current.current={history,revision,state};
 const call=data=>api.post(API,data,opts());
 async function read(historyId=current.current.history,revisionId=current.current.revision,poll=false){
  if(poll&&reading.current)return;
  reading.current++;const id=++seq.current;
  try{const value=await call({action:'status',...(historyId?{history_id:historyId}:{}),...(historyId&&revisionId?{revision_id:revisionId}:{})});
   if(mounted.current&&id===seq.current)setState(value);return value;
  }catch(e){if(mounted.current&&id===seq.current)setError(e.message||String(e));}
  finally{reading.current--;}
 }
 async function action(fn){setBusy(true);setError('');try{return await fn();}catch(e){setError(e.message||String(e));}finally{if(mounted.current)setBusy(false);}}
 useEffect(()=>{mounted.current=true;Promise.all([read('',''),call({action:'targets'})]).then(([,targets])=>{if(mounted.current)setCatalog(targets);}).catch(e=>{if(mounted.current)setError(e.message||String(e));});
  const timer=setInterval(()=>{if((current.current.state.runs||[]).some(active))read(undefined,undefined,true);},2000);
  return()=>{mounted.current=false;++seq.current;clearInterval(timer);};
 },[api]);
 useEffect(()=>{if(selected){const c=clusters.find(c=>c.id===selected);if(c){setKind(c.parent_id?'subcluster':'cluster');setTarget(c.id);setPlan(null);}}},[selected]);
 useEffect(()=>{read(history,revision);},[history,revision]);
 const historyRow=state.histories.find(r=>r.id===history),saved=state.revision,report=saved?.report;
 const running=(state.runs||[]).find(active);
 const recent=(state.runs||[]).find(r=>!history||r.history_id===history);
 const targetClusters=(catalog.clusters.length?catalog.clusters:clusters.map(c=>({...c,type:c.parent_id?'subcluster':'cluster'}))).filter(c=>c.type===kind);
 const targetTitle=kind==='application'?target:targetClusters.find(c=>c.id===target)?.title||target;
 async function prepare(update=false){await action(async()=>{
  const chosen=update?historyRow?.target:{type:kind,id:target,title:targetTitle};
  if(!chosen?.id)throw Error('Choose an application, cluster or subcluster.');
  const value=await call({action:'prepare',target_type:chosen.type,target_id:chosen.id,title:chosen.title,
   ...(codingEvidence.target===chosen.type+':'+chosen.id?{evidence_ids:codingEvidence.ids}:{}),...(update?{history_id:history}:{} )});
  setPlan(value.plan);operation.current=null;setNote('Evidence prepared. Review coverage before starting AI generation.');
  if(!update){setHistory(value.plan.history_id);setRevision('');}await read(value.plan.history_id,'');
 });}
 async function generate(){if(!plan)return;await action(async()=>{
  operation.current=operation.current||crypto.randomUUID();
  await call({action:'start',plan_id:plan.id,operation_id:operation.current});
  setNote('');await read(plan.history_id,'');
 });}
 async function publish(){if(!saved)return;await action(async()=>{
  const capability=await api.get('/api/apps/canvas/bootstrap',opts());
  if(!capability?.capabilities?.managedPublications)throw Error('Canvas needs the account-scoped publication update before private lifecycle reports can be published. No shared-library fallback was used.');
  const value=await call({action:'canvas_source',history_id:history,revision_id:saved.id});
  // Exact request fields are coordinated with Canvas's managed publication API.
  const result=await api.post('/api/apps/canvas/canvas',{scope:'account',name:value.name,source:value.source,prompt:value.prompt,canvasType:value.canvasType,sources:value.sources,managed:value.managed},opts());
  setNote('Published revision '+saved.number+' in Canvas. Export HTML from Canvas.');
  navigate(result.navigationUrl||'/apps/canvas?canvas='+encodeURIComponent(result.name));
 });}
 const button=(label,fn,primary=false,off=busy)=>h('button',{type:'button',disabled:off,onClick:fn,className:primary?'pb-primary':''},label);
 const cites=ids=>h('span',{className:'pb-muted'},'Evidence: ',...ids.map(id=>h('button',{key:id,type:'button',onClick:()=>{setView('Evidence');queueMicrotask(()=>document.getElementById('lh-source-'+id)?.scrollIntoView({block:'nearest'}));}},saved?.packet.items.findIndex(i=>i.id===id)>=0?'S'+(saved.packet.items.findIndex(i=>i.id===id)+1):id)));
 const event=e=>h('article',{key:e.title+e.date,className:'pb-card',style:{marginTop:12}},h('small',{},(e.date||'Date unknown')+' · '+e.status.replaceAll('_',' ')+' · source-reported'),h('h3',{},e.title),h('p',{},e.text),cites(e.citations));
 return h('section',{'aria-label':'Lifecycle history'},h('h2',{},'Lifecycle history'),h('p',{className:'pb-muted'},'Understand intent, changes, decisions and issues over time. Histories use captured evidence; updates preserve earlier revisions.'),
  error&&h('div',{className:'pb-error',role:'alert'},error),note&&h('p',{role:'status'},note),
  !running&&recent?.error&&h('div',{className:'pb-error',role:'alert'},recent.error),
  running&&h('section',{className:'pb-card'},h(RunProgress,{run:running}),button('Stop history',()=>action(async()=>{await call({action:'stop',run_id:running.id});setNote('Stop requested; waiting for confirmed native settlement.');await read();}),false,busy)),
  h('section',{className:'pb-card'},h('h3',{},'Create a history'),h('div',{className:'pb-row'},h('label',{},'Subject type ',h('select',{'aria-label':'Lifecycle subject type',value:kind,onChange:e=>{setKind(e.target.value);setTarget('');setPlan(null);}},...['application','cluster','subcluster'].map(k=>h('option',{key:k,value:k},k)))),
   kind==='application'?h('label',{},'Application ',h('input',{'aria-label':'Application for lifecycle history',list:'lifecycle-apps',value:target,maxLength:200,onChange:e=>{setTarget(e.target.value);setPlan(null);},placeholder:'Choose or name an application'}),h('datalist',{id:'lifecycle-apps'},...catalog.applications.map(id=>h('option',{key:id,value:id})))):h('label',{},'Knowledge subject ',h('select',{'aria-label':'Knowledge subject for lifecycle history',value:target,onChange:e=>{setTarget(e.target.value);setPlan(null);}},h('option',{value:''},'Choose a subject'),...targetClusters.map(c=>h('option',{key:c.id,value:c.id},c.title)))),
   button('Prepare evidence',()=>prepare(),true,busy||!target))),
  h(CodingHistory,{key:kind+':'+target,api,query:targetTitle,onCaptured:ids=>{setCodingEvidence(previous=>({target:kind+':'+target,ids:[...new Set([...(previous.target===kind+':'+target?previous.ids:[]),...ids])].slice(-60)}));setPlan(null);}}),
  plan&&h('section',{className:'pb-card','aria-label':'Lifecycle evidence preview'},h('h3',{},plan.target.title+' · evidence preview'),h('p',{},plan.packet.coverage.selected_items+' source items · '+plan.packet.coverage.source_versions+' versions · '+plan.packet.coverage.omitted_items+' items omitted'),h('details',{},h('summary',{},'Coverage and omissions'),h('ul',{},...plan.packet.coverage.gaps.map((g,i)=>h('li',{key:i},g))),h('ul',{},...plan.packet.items.map(i=>h('li',{key:i.id},i.title+' · version '+i.version+(i.truncated?' · truncated':''))))),
   h('p',{className:'pb-muted'},'Generation and AI self-review reserve up to four minutes each from your existing daily allowance. Preparation uses no model.'),running?h(RunProgress,{run:running}):button('Generate history',generate,true,busy||disabled||!plan.packet.items.length)),
  h('section',{className:'pb-card',style:{marginTop:16}},h('h3',{},'Saved histories'),h('select',{'aria-label':'Saved lifecycle history',value:history,onChange:e=>{setHistory(e.target.value);setRevision('');setPlan(null);}},h('option',{value:''},'Choose a saved history'),...state.histories.map(row=>h('option',{key:row.id,value:row.id},row.target.title+' · '+row.revision_ids.length+' revision(s)'))),
   history&&h('div',{className:'pb-row',style:{marginTop:12}},button('Prepare update',()=>prepare(true),false,busy||!!running),button('Refresh history status',()=>read(history,revision))),
   history&&(state.revisions||[]).length>0&&h('label',{},'Revision ',h('select',{'aria-label':'Lifecycle revision',value:revision||state.revisions.at(-1)?.id||'',onChange:e=>setRevision(e.target.value)},...(state.revisions||[]).map(r=>h('option',{key:r.id,value:r.id},'Revision '+r.number+' · '+r.created))))),
  saved&&h('section',{className:'pb-card',style:{marginTop:16}},h('div',{className:'pb-row pb-between'},h('h3',{},saved.target.title+' · revision '+saved.number),button('Open in Canvas',publish,true)),h('p',{},report.summary),h('small',{},saved.assurance),state.evidence_current===false&&h('p',{className:'pb-notice'},'Supporting knowledge changed. This revision remains historical; prepare an update.'),
   h('div',{className:'pb-row',role:'group','aria-label':'Lifecycle report view',style:{marginTop:16}},...['History','Issues','Changes','Evidence'].map(name=>h('button',{key:name,type:'button','aria-pressed':view===name,onClick:()=>setView(name)},name))),
   view==='History'&&h(React.Fragment,{},...['original_intent','milestones','decisions','knowledge_changes'].filter(k=>report[k].length).map(k=>h('div',{key:k},h('h3',{style:{marginTop:20}},k.replaceAll('_',' ')),...report[k].map(event)))),
   view==='Issues'&&h(React.Fragment,{},...report.issues.map((i,n)=>h('details',{key:n,style:{marginTop:14}},h('summary',{},i.title),h('p',{},i.problem),cites(i.citations),...i.attempts.map(event),...i.outcomes.map(event),h('ul',{},...i.gaps.map((g,j)=>h('li',{key:j},g))))),...report.contradictions.map((c,i)=>h('p',{key:i},c.text,cites(c.citations))),h('ul',{},...report.gaps.map((g,i)=>h('li',{key:i},g)))),
   view==='Changes'&&h(React.Fragment,{},h('p',{},saved.previous_revision_id?'Updated from '+saved.previous_revision_id:'First saved revision.'),h('p',{},'Changed sections: '+saved.changes.changed_sections.join(', ')),...saved.changes.section_deltas.map(d=>h('details',{key:d.section},h('summary',{},d.section.replaceAll('_',' ')+' · '+d.before_count+' → '+d.after_count+' entries'),...['added','removed','changed'].filter(k=>d[k].length).map(k=>h('div',{key:k},h('strong',{},k),h('ul',{},...d[k].map(t=>h('li',{key:t},t))))))),h('p',{},saved.changes.added_citations.length+' source-version citations added; '+saved.changes.removed_citations.length+' removed.'),h('small',{},'Earlier revisions remain unchanged.')),
   view==='Evidence'&&h(React.Fragment,{},h('ul',{},...saved.packet.coverage.gaps.map((g,i)=>h('li',{key:i},g))),...saved.packet.items.map((i,n)=>h('details',{key:i.id,id:'lh-source-'+i.id,style:{marginTop:12}},h('summary',{},'S'+(n+1)+' · '+i.title+' · version '+i.version),h('p',{},'Source date: '+(i.source_date||'Unknown')+' · captured '+(i.captured_at||'Unknown')),h('small',{},'Provenance group: '+i.corroboration_group),h('pre',{style:{whiteSpace:'pre-wrap'}},i.text),h('small',{},'Original: '+(i.url||'Not recorded')))))));
}
