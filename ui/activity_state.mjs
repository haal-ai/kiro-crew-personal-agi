// In-memory, app-scoped activity. No prompts, sources or account data persisted.
let sequence=0;
const records=new Map(),listeners=new Set();
const notify=()=>listeners.forEach(fn=>fn());
export const subscribeActivity=fn=>{listeners.add(fn);return()=>listeners.delete(fn);};
export const activityRecords=()=>[...records.values()];
export function beginActivity(label,extra={}){
  // Bound terminal history; active work is never silently evicted.
  for(const r of activityRecords().filter(r=>['complete','error'].includes(r.state)).slice(0,-3))records.delete(r.id);
  const id='activity-'+(++sequence);
  records.set(id,{id,label,state:'running',detail:'Preparing…',started:Date.now(),...extra});
  notify();return id;
}
export function observeMaintenance(status){
  for(const run of status.runs||[]){
    const key='maintenance-'+run.id,old=records.get(key);
    const active=['starting','running','stopping','fenced'].includes(run.status);
    if(!old&&!active)continue;
    const state=run.status==='fenced'?'unknown':['starting','running','stopping'].includes(run.status)?'running':run.status==='failed'?'error':['paused','stopped'].includes(run.status)?'paused':'complete';
    records.set(key,{id:key,label:(run.mode==='cleaning'?'Cleaning':'Dreaming'),state,maintenance:true,detail:run.status==='fenced'?'Termination unconfirmed. Inspect maintenance controls.':run.status==='stopping'?'Stopping — waiting for confirmed settlement.':run.reason||run.error||run.status,started:old?.started||Date.now()});
  }
  notify();
}
export function updateActivity(id,patch){const old=records.get(id);if(old&&Object.entries(patch).some(([key,value])=>!Object.is(old[key],value))){records.set(id,{...old,...patch});notify();}}
export function dismissActivity(id){records.delete(id);notify();}
export function nativeActivityState(chat){
  if(chat.pending_approval||chat.waiting_for_input||chat.needs_input||(chat.messages||[]).some(m=>m.role==='permission'&&!m.meta?.resolved))return {state:'waiting',detail:'Waiting for your approval or answer.'};
  if(chat.stop_state==='error')return {state:'error',detail:'Agent needs attention. Open its conversation.'};
  if(chat.stopping||['soft_pending','killing'].includes(chat.stop_state))return {state:'running',detail:'Stopping — waiting for confirmed settlement.'};
  if(chat.running)return {state:'running',detail:'Agent is working…'};
  if(chat.interrupted)return {state:'paused',detail:'Agent interrupted. Open its conversation.'};
  const messages=chat.messages||[],lastUser=messages.findLastIndex(m=>m.role==='user');
  const attempt=messages.slice(lastUser+1);
  const stopped=attempt.findLast(m=>m.role==='system'&&m.meta?.kind==='stop_event');
  if(stopped?.meta?.state==='stopped')return {state:'paused',detail:'Agent stopped. Open its conversation to resume.'};
  if(stopped?.meta?.state==='stop_failed_reset')return {state:'error',detail:'Stop required a reset. Inspect its conversation.'};
  if(attempt.some(m=>m.role==='error'))return {state:'error',detail:'Agent failed. Open its conversation.'};
  if(lastUser>=0&&attempt.some(m=>m.role==='assistant'&&m.content?.trim()))return {state:'complete',detail:'Agent response ready.'};
  return {state:'unknown',detail:'No running agent or settled response confirmed. Open its conversation.'};
}
export function pendingQuestion(data){return (data.pending||[]).some(c=>Array.isArray(c.questions)&&c.questions.length>0&&(typeof c.ask_id==='string'&&c.ask_id||typeof c.card_id==='string'&&c.card_id&&c.native===true));}
