import {nativeLaunch,parseResult} from './native.mjs';
import {beginActivity,updateActivity,nativeActivityState,pendingQuestion} from './activity_state.mjs';
const API='/api/apps/personal-hub/';
const options=()=>({signal:AbortSignal.timeout(20000)});

// An attended bounded controller. Each collected stage is durable. Reopen uses
// the same deterministic native slot and never resends an uncertain request.
export async function runToReview(api,id,model,{signal,onProgress=()=>{},pause=ms=>new Promise(r=>setTimeout(r,ms)),maxPolls=180}={}){
  const activity=beginActivity('Preparing knowledge',{workflow:true});
  const control=(state,reason='')=>api.post(API+'run_control',{id,state,reason},options());
  try{
    await control('running');
    for(let step=0;step<12;step++){
      if(signal?.aborted)throw Error('Paused by you; native work may finish, position remains saved.');
      const state=await api.get(API+'state',options()),run=state.runs.find(r=>r.id===id);
      if(!run||run.stale)throw Error('Source scope changed; create a fresh run.');
      if(run.status!=='running'){await control('review_pending');updateActivity(activity,{state:'complete',detail:'Ready for your review.'});return run;}
      if(!['consolidate','briefing','compare','presentation'].includes(run.workflow.id))throw Error('Automatic mode only runs the read-only library methods.');
      const p=await api.post(API+'prompt',{id},options());onProgress({slot:p.slot,stage:p.stage.kind,index:run.outputs.length});
      updateActivity(activity,{slot:p.slot,label:({draft:'Drafting knowledge',review:'Reviewing evidence',reconcile:'Finalising knowledge'})[p.stage.kind]||'Working on '+p.stage.kind,detail:'Stage '+(run.outputs.length+1)+' · agent working…'});
      let chat=await api.get('/api/chat/slots/'+p.slot,options()).catch(e=>{if(e.status===404)return null;throw e;});
      if(!chat?.messages?.length&&!chat?.running){
        // A launch record without a visible conversation is uncertain (e.g. a
        // timeout). Never blindly repeat its model request after reopening.
        if(run.launches?.[String(run.outputs.length)])throw Error('Previous send outcome unknown. Inspect the native conversation before a manual retry.');
        const chosen=p.expected_model||model;
        await api.post(API+'launch',{id,model:chosen},options());
        await nativeLaunch(api,p.slot,p.prompt,chosen,{memory_mode:'temporary'});
      }
      let reply;
      for(let poll=0;poll<maxPolls;poll++){
        if(signal?.aborted)throw Error('Paused by you; native work may finish, position remains saved.');
        chat=await api.get('/api/chat/slots/'+p.slot,options());
        if(nativeActivityState(chat).state==='waiting'||chat.interrupted||chat.stop_state==='error')throw Error('Native conversation needs approval/input or stopped. Review it, then resume.');
        if(chat.running){const question=await api.get('/api/chat/slots/'+encodeURIComponent(p.slot)+'/question',options());if(pendingQuestion(question))throw Error('Native conversation is waiting for your answer. Open it, then resume progression.');}
        if(['paused','error'].includes(nativeActivityState(chat).state))throw Error(nativeActivityState(chat).detail);
        const messages=chat.messages||[],lastUser=messages.findLastIndex(m=>m.role==='user'),attempt=messages.slice(lastUser+1);
        reply=[...attempt].reverse().find(m=>m.role==='assistant'&&m.content?.trim());
        if(!chat.running&&reply)break;
        if(!chat.running&&attempt.some(m=>m.role==='error'))throw Error('Native stage failed; inspect the conversation.');
        reply=null;await pause(2000);
      }
      if(!reply)throw Error('Native stage timed out. It may still be running; inspect before resuming.');
      updateActivity(activity,{detail:'Saving completed stage…'});
      const result=parseResult(reply.content);
      const usage=await api.get('/api/usage/turns?slot='+encodeURIComponent(p.slot),options()).catch(()=>null);
      await api.post(API+'complete',{id,index:run.outputs.length,result,origin:'native_chat',slot:p.slot,model_provenance:{usage,answer_timestamp:reply.ts}},options());
    }
    throw Error('Bounded progression limit reached. Position saved.');
  }catch(e){updateActivity(activity,{state:signal?.aborted?'paused':'error',detail:e.message});await control(signal?.aborted?'paused':'error',e.message).catch(()=>{});throw e;}
}
