import React,{useEffect,useRef,useState} from 'react';
import {topicConnectionsModel,combinedTopicTitle,selectedTopicLinks,activeMergeGroups} from './topic_connections_model.mjs';
const h=React.createElement,API='/api/apps/personal-hub/';
const array=value=>Array.isArray(value)?value:[];
const label=value=>typeof value==='string'?value:value?.reason||value?.message||value?.title||'Unspecified';
const statusLabel=link=>link.status==='accepted'?'Accepted':link.status==='recorded_proposal'?'Recorded proposal':'Heuristic suggestion';
export default function TopicConnections({api,subjects=[],relations=[],onOpen,onChanged,onCombined,report}){
  const [selected,setSelected]=useState([]),[title,setTitle]=useState(''),[purpose,setPurpose]=useState(''),[preview,setPreview]=useState(null),[busy,setBusy]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState(''),[showAll,setShowAll]=useState(false),[recentGroups,setRecentGroups]=useState([]);
  const generation=useRef(0),locked=useRef(false),model=topicConnectionsModel(subjects,relations),activeIds=model.topics.map(topic=>topic.id).join('\0');
  useEffect(()=>()=>{generation.current++;},[]);
  useEffect(()=>{setSelected(ids=>ids.filter(id=>model.topics.some(topic=>topic.id===id)));},[activeIds]);
  const chosen=model.topics.filter(topic=>selected.includes(topic.id)),visible=showAll?model.topics:model.topics.slice(0,12),position=new Map(visible.map((topic,i)=>[topic.id,{x:150+(i%3)*300,y:64+Math.floor(i/3)*128}]));
  const links=model.links.filter(link=>position.has(link.from)&&position.has(link.to)),why=selected.length>1?selectedTopicLinks(model,selected):links;
  const groups=new Map(activeMergeGroups(subjects).map(group=>[group.id,group]));for(const group of recentGroups)if(group.status==='undone')groups.delete(group.id);else if(group.mode==='merge'&&group.can_undo!==false)groups.set(group.id,group);
  function choose(id,checked){
    if(locked.current)return;
    const next=checked?[...selected,id]:selected.filter(value=>value!==id);if(next.length>5)return;
    setSelected(next);setTitle(combinedTopicTitle(model.topics.filter(topic=>next.includes(topic.id))));setPreview(null);setError('');setNotice('');
  }
  async function refresh(){try{await onChanged?.();}catch(e){setError('Saved, but the topic list could not refresh: '+e.message);}}
  async function makePreview(mode){
    if(locked.current||selected.length<2||selected.length>5||!title.trim())return;
    const epoch=generation.current;locked.current=true;setBusy('preview');setError('');setPreview(null);setNotice('');
    try{const response=await api.post(API+'topic_group_preview',{subject_ids:selected,title:title.trim(),purpose:purpose.trim(),mode},{signal:AbortSignal.timeout(30000)});if(generation.current===epoch)setPreview({...response.preview||response,mode});}
    catch(e){if(generation.current===epoch)setError(e.message||'Preview could not be prepared.');}
    finally{if(generation.current===epoch){locked.current=false;setBusy('');}}
  }
  async function apply(){
    if(locked.current||!preview?.can_apply||array(preview.blockers).length)return;
    const epoch=generation.current;locked.current=true;setBusy('apply');setError('');
    try{
      const result=await api.post(API+'topic_group_apply',{preview_id:preview.id||preview.preview_id,rationale:preview.mode==='merge'?'Explicit user merge after reviewing the exact chosen topics, source inventory and preservation warnings.':'Explicit user creation of a combined topic after reviewing the exact chosen topics and source inventory.'},{signal:AbortSignal.timeout(30000)});
      if(generation.current!==epoch)return;
      if(result.group)setRecentGroups(previous=>[...previous.filter(group=>group.id!==result.group.id),result.group]);
      setPreview(null);setSelected([]);setTitle('');setPurpose('');const message=preview.mode==='merge'?'Topics merged. Original topics and history are preserved; the merge can be undone.':'Combined topic created. Original topics and history are preserved.';setNotice(message);report?.(message);
      await refresh();if(generation.current===epoch&&result.topic?.id)await onCombined?.(result.topic.id);
    }catch(e){if(generation.current===epoch)setError((e.message||'Apply failed.')+' Refresh topics before trying again; no action is replayed automatically.');}
    finally{if(generation.current===epoch){locked.current=false;setBusy('');}}
  }
  async function undo(group){
    if(locked.current)return;
    const epoch=generation.current;locked.current=true;setBusy('undo:'+group.id);setError('');
    try{
      const result=await api.post(API+'topic_group_undo',{group_id:group.id,rationale:'Explicit user undo of the reviewed topic merge; keep the combined topic and its history.'},{signal:AbortSignal.timeout(30000)});
      if(generation.current!==epoch)return;
      setRecentGroups(previous=>[...previous.filter(value=>value.id!==group.id),result.group||{...group,status:'undone'}]);setNotice('Merge undone. Parent topics restored; the combined topic and its history remain.');report?.('Merge undone; combined topic retained.');await refresh();
    }catch(e){if(generation.current===epoch)setError(e.message||'Merge could not be undone.');}
    finally{if(generation.current===epoch){locked.current=false;setBusy('');}}
  }
  function whyList(items){return items.length?h('ul',{},...items.map(link=>h('li',{key:link.id},h('strong',{},subjects.find(topic=>topic.id===link.from)?.title+' ↔ '+subjects.find(topic=>topic.id===link.to)?.title),h('span',{className:'ph-chip'},' '+statusLabel(link)),h('p',{},link.reason)))):h('p',{className:'ph-muted'},'No recorded or suggested relationship between these topics. Selection alone does not establish a connection.');}
  return h('section',{className:'ph-card ph-topic-connections','aria-label':'Topic connections and groups'},
    h('style',{},`.ph-topic-connections{container-type:inline-size}.ph-connections-map{position:relative;margin:16px 0;background:var(--bg);border:1px solid var(--border);border-radius:14px}.ph-connections-wires{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}.ph-connections-wires line{stroke:var(--accent);stroke-width:2;opacity:.7}.ph-connections-wires line[data-status=recorded_proposal]{stroke-dasharray:9 6;opacity:.55}.ph-connections-wires line[data-status=suggestion]{stroke-dasharray:2 7;opacity:.4}.ph-group-node{position:absolute;width:calc(33.333% - 20px);height:104px;border:1px solid var(--border);border-radius:12px;background:var(--card);color:var(--text);padding:10px;overflow:hidden}.ph-group-node[data-selected=true]{border:2px solid var(--accent);padding:9px}.ph-group-node label{display:flex;align-items:center;gap:8px;font-size:12px}.ph-group-node input{min-width:18px;min-height:18px}.ph-group-node button{display:block;text-align:left;border:0;background:transparent;color:var(--text);padding:4px 0;max-width:100%;min-height:44px;cursor:pointer;font:inherit;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.ph-group-controls{display:grid;gap:10px}.ph-group-controls input[type=text],.ph-group-controls textarea{width:100%;box-sizing:border-box;background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:10px;font:inherit}.ph-group-preview{border:1px solid var(--accent);border-radius:12px;margin-top:16px;padding:16px}.ph-topic-connections button:focus-visible,.ph-topic-connections input:focus-visible{outline:2px solid var(--accent);outline-offset:3px}.ph-group-legend{display:flex;flex-wrap:wrap;gap:12px;font-size:12px;color:var(--muted)}@container(max-width:640px){.ph-connections-map{height:auto!important;padding:10px;display:grid;gap:10px}.ph-connections-wires{display:none}.ph-group-node{position:static;width:auto;height:auto;min-height:90px}.ph-group-preview{padding:12px}}`),
    h('h2',{},'Connected topics'),h('p',{className:'ph-muted'},'Choose 2–5 topics to work with together. Suggestions remain unreviewed.'),
    h('div',{className:'ph-group-legend'},h('span',{},'━━ Accepted'),h('span',{},'┄┄ Recorded proposal'),h('span',{},'··· Heuristic suggestion')),
    model.topics.length?h('div',{className:'ph-connections-map',style:{height:Math.ceil(visible.length/3)*128}},
      h('svg',{className:'ph-connections-wires',viewBox:'0 0 900 '+Math.ceil(visible.length/3)*128,preserveAspectRatio:'none','aria-hidden':true},...links.map(link=>h('line',{key:link.id,x1:position.get(link.from).x,y1:position.get(link.from).y,x2:position.get(link.to).x,y2:position.get(link.to).y,'data-status':link.status}))),
      ...visible.map((topic,index)=>h('article',{key:topic.id,className:'ph-group-node','data-selected':selected.includes(topic.id),style:{left:'calc('+((index%3)*100/3)+'% + 10px)',top:Math.floor(index/3)*128+12}},
        h('label',{},h('input',{type:'checkbox',checked:selected.includes(topic.id),disabled:!!busy||selected.length>=5&&!selected.includes(topic.id),onChange:e=>choose(topic.id,e.target.checked),'aria-label':'Choose topic '+topic.title}),'Choose'),
        h('button',{type:'button',title:topic.title,onClick:()=>onOpen?.(topic.id)},topic.title)))):h('p',{},'Create topics to see their connections.'),
    model.topics.length>12&&h('button',{type:'button',onClick:()=>setShowAll(value=>!value)},showAll?'Show fewer topics':'Show all '+model.topics.length+' topics'),
    h('details',{},h('summary',{},selected.length>1?'Why these chosen topics connect · '+why.length:'Why topics connect · '+why.length),whyList(why)),
    h('div',{className:'ph-group-controls'},h('strong',{},selected.length+' topics chosen'),
      h('label',{},'Combined topic title',h('input',{type:'text',value:title,disabled:!!busy,maxLength:200,onChange:e=>{setTitle(e.target.value);setPreview(null);}})),
      h('details',{},h('summary',{},'Purpose (optional)'),h('textarea',{'aria-label':'Combined topic purpose',value:purpose,disabled:!!busy,maxLength:2000,onChange:e=>{setPurpose(e.target.value);setPreview(null);}})),
      h('div',{className:'ph-row'},h('button',{type:'button',disabled:!!busy||selected.length<2||selected.length>5||!title.trim(),onClick:()=>makePreview('consolidate')},'Consolidate together'),h('button',{type:'button',disabled:!!busy||selected.length<2||selected.length>5||!title.trim(),onClick:()=>makePreview('merge')},'Merge topics'))),
    busy&&h('p',{role:'status'},busy==='preview'?'Preparing exact topic preview…':busy==='apply'?'Saving the chosen topic group…':'Restoring grouped topics…'),error&&h('p',{role:'alert'},error),notice&&h('p',{role:'status'},notice),
    preview&&h('section',{className:'ph-group-preview','aria-label':'Topic group preview'},h('h3',{},preview.mode==='merge'?'Review merge':'Review combined topic'),h('strong',{},preview.title),
      h('ul',{},...array(preview.topics).map(topic=>h('li',{key:topic.id},topic.title+' · '+(topic.source_count??'unknown')+' sources · '+(topic.reference_count??'unknown')+' references'))),
      h('p',{},(preview.counts?.topics??array(preview.topics).length)+' topics · '+(preview.counts?.sources??array(preview.sources).length)+' distinct sources · '+(preview.counts?.references??array(preview.references).length)+' references'),
      h('p',{className:'ph-muted'},preview.mode==='merge'?'Originals, topic histories and knowledge versions are preserved. Parent topics move into Grouped topics. Undo restores them and retains the combined topic.':'A new combined topic links the chosen material. Parent topics, histories and originals remain available. A knowledge proposal still requires review.'),
      array(preview.warnings).length>0&&h('ul',{'aria-label':'Preview warnings'},...preview.warnings.map((warning,i)=>h('li',{key:i},label(warning)))),
      array(preview.blockers).length>0&&h('ul',{role:'alert'},...preview.blockers.map((blocker,i)=>h('li',{key:i},label(blocker)))),
      h('details',{},h('summary',{},'Exact source and reference inventory'),h('ul',{},...array(preview.sources).map((source,i)=>h('li',{key:source.id||i},source.title+' · v'+source.version+(source.included===false?' · excluded':''))),...array(preview.references).map((item,i)=>h('li',{key:'ref:'+i},(item.reference?.title||item.title||'Reference')+' · content not read')))),
      h('div',{className:'ph-row'},h('button',{type:'button',disabled:!!busy||!preview.can_apply||!!array(preview.blockers).length,onClick:apply},preview.mode==='merge'?'Merge chosen topics':'Create combined topic'),h('button',{type:'button',disabled:!!busy,onClick:()=>setPreview(null)},'Cancel preview'))),
    [...groups.values()].map(group=>h('div',{className:'ph-row',key:group.id},h('small',{},'Merged group · '+(subjects.find(topic=>topic.id===group.topic_id)?.title||group.id)),h('button',{type:'button',disabled:!!busy,onClick:()=>undo(group)},'Undo merge'))),
    model.grouped.length>0&&h('details',{},h('summary',{},'Grouped topics · '+model.grouped.length),...model.grouped.map(topic=>h('p',{key:topic.id},h('button',{type:'button',onClick:()=>onOpen?.(topic.id)},topic.title),h('small',{},' · bundled into '+(subjects.find(parent=>parent.id===topic.merged_into)?.title||topic.merged_into))))));
}
