const API='/api/apps/personal-hub/';
export const PROGRESS_READ_MESSAGE='Progress is temporarily unavailable. Your work may still be running; checking again shortly.';
export function transientProgressRead(error){
 const code=Number(error?.status??error?.statusCode??error?.response?.status);
 if(Number.isFinite(code)&&code>0)return [502,503,504].includes(code);
 return ['TimeoutError','AbortError'].includes(error?.name)||/\b(?:502|503|504)\b|timed?\s*out|timeout|bad gateway|service unavailable|gateway timeout/i.test(String(error?.message||''));
}
export function createProgressReader(api,{onRecovered=()=>{},onFailure=()=>{},sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms)),options=()=>({signal:AbortSignal.timeout(15000)}),stateOptions=()=>({signal:AbortSignal.timeout(90000)}),attempts=3}={}){
 const pending=new Map();let tail=Promise.resolve();const limit=Math.max(1,Math.min(3,Math.floor(attempts)||3));
 function read(key,request){
  if(pending.has(key))return pending.get(key);
  const task=tail.then(async()=>{
   for(let attempt=0;attempt<limit;attempt++){
    try{const value=await request();onRecovered();return value;}
    catch(cause){
     const transient=transientProgressRead(cause);
     if(transient&&attempt+1<limit){await sleep(attempt===0?500:1500);continue;}
     const error=Object.assign(Error(transient?PROGRESS_READ_MESSAGE:'Progress could not be refreshed. Check the connection or reopen the app.'),{progressRead:true,transient});
     onFailure(error);throw error;
    }
   }
  });
  const result=task.then(value=>{pending.delete(key);return value;},error=>{pending.delete(key);throw error;});
  pending.set(key,result);tail=result.catch(()=>{});return result;
 }
 // These are the complete retry surface. Commands and source writes never
 // enter this queue, even when they use the same initialization endpoint.
 return {state:()=>read('state',()=>api.get(API+'brain_state',stateOptions())),initializationStatus:id=>read('initialization:'+String(id||''),()=>api.post(API+'brain_initialize',{action:'status',...(id?{id}:{})},options()))};
}
