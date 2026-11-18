import React,{useEffect,useState,useRef} from 'react';
import {useAppApi} from '@kirocrew/app-sdk';
import AgentActivity from './agent_activity.mjs';
import {activityRecords,subscribeActivity,beginActivity,updateActivity,dismissActivity,nativeActivityState,observeMaintenance,pendingQuestion} from './activity_state.mjs';
const h=React.createElement;
export default function WorkActivity({NativePanel}){
  const api=useAppApi(),[records,setRecords]=useState(activityRecords),[opened,setOpened]=useState('');
  const apiRef=useRef(api);apiRef.current=api;
  useEffect(()=>subscribeActivity(()=>setRecords(activityRecords())),[]);
  useEffect(()=>{
    let live=true;
    // Recover only this app's explicit saved conversations. Never resend a task.
    (async()=>{
      try{
        const library=await apiRef.current.get('/api/apps/personal-hub/library',{signal:AbortSignal.timeout(15000)});
        const candidates=[...(library.daily_questions||[]).slice(0,8).map(q=>({slot:q.slot,label:q.question||'Topic exploration'})),...(library.runs||[]).filter(r=>r.status==='running').slice(-4).map(r=>({slot:r.launches?.[String((r.outputs||[]).length)]?.slot,label:'Knowledge workflow'}))];
        await Promise.all(candidates.filter(c=>c.slot).map(async candidate=>{
          try{
            const chat=await apiRef.current.get('/api/chat/slots/'+encodeURIComponent(candidate.slot),{signal:AbortSignal.timeout(15000)}),state=nativeActivityState(chat);
            if(live&&['running','waiting'].includes(state.state)&&!activityRecords().some(r=>r.slot===candidate.slot))beginActivity(candidate.label,{...candidate,...state,monitor:true});
          }catch{/* An unavailable old record is not proof of active work. */}
        }));
      }catch{/* The library displays its own read error; no invented activity. */}
    })();
    return()=>{live=false;};
  },[]);
  useEffect(()=>{
    let live=true,busy=false,first=true;const failures=new Map();
    async function poll(){
      if(busy)return;busy=true;
      try{
        if(first||activityRecords().some(r=>r.maintenance&&['running','unknown'].includes(r.state))){
          first=false;
          try{const status=await apiRef.current.get('/api/apps/personal-hub/maintenance_status',{signal:AbortSignal.timeout(15000)});if(live)observeMaintenance(status);}
          catch{if(live)for(const r of activityRecords().filter(r=>r.maintenance&&r.state==='running'))updateActivity(r.id,{state:'unknown',detail:'Maintenance status unavailable. Inspect its controls.'});}
        }
        // Retained settled conversations can resume through their native controls.
        await Promise.all(activityRecords().filter(r=>r.monitor&&r.slot).map(async r=>{
        try{
          const chat=await apiRef.current.get('/api/chat/slots/'+encodeURIComponent(r.slot),{signal:AbortSignal.timeout(15000)});
          if(!live)return;
          const next=nativeActivityState(chat);
          if(next.state==='running'){
            const question=await apiRef.current.get('/api/chat/slots/'+encodeURIComponent(r.slot)+'/question',{signal:AbortSignal.timeout(15000)});
            if(!live)return;if(pendingQuestion(question)){next.state='waiting';next.detail='Waiting for your answer. Open activity.';}
          }
          // Dispatch acknowledgement can precede visible history. Never call it done.
          if(next.state==='unknown'&&Date.now()-r.started<15000)return;
          failures.delete(r.id);
          updateActivity(r.id,next);
        }catch{
          if(!live)return;const count=(failures.get(r.id)||0)+1;failures.set(r.id,count);
          if(count>=2)updateActivity(r.id,{state:'unknown',detail:'Cannot confirm agent status. Open its conversation; do not resend blindly.'});
        }
      }));}finally{busy=false;}
    }
    poll();const timer=setInterval(poll,2000);return()=>{live=false;clearInterval(timer);};
  },[]);
  const active=records.filter(r=>r.state!=='complete'&&r.state!=='error');
  const selected=(active.length?active:records.slice(-4)).filter(r=>!r.slot||!active.some(other=>other.id!==r.id&&other.slot===r.slot&&(r.workflow?other.state==='waiting':other.workflow&&other.state==='running'&&r.state==='running')));
  if(!selected.length)return null;
  return h('aside',{'aria-label':'Work in progress',style:{flexShrink:0,maxHeight:'40vh',overflow:'auto',background:'var(--bg)',color:'var(--text)',padding:'0 12px'}},...selected.map(r=>h(React.Fragment,{key:r.id},h(AgentActivity,{...r,onOpen:r.slot?()=>{setOpened(opened===r.id?'':r.id);if(r.monitor&&r.state==='complete')updateActivity(r.id,{state:'unknown',detail:'Checking this conversation for resumed work…'});}:undefined}),opened===r.id&&r.slot&&h(NativePanel,{slot:r.slot}),!['running','waiting'].includes(r.state)&&h('button',{type:'button',onClick:()=>dismissActivity(r.id)},'Dismiss '+r.label))));
}
