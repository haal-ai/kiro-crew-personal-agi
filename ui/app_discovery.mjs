// Permission-scoped native reads only. No private stores, ingestion or model calls.
const LIMIT=20;
const string=value=>typeof value==='string'?value:'';
const identifier=value=>typeof value==='string'&&/^[A-Za-z0-9_-]{1,200}$/.test(value);
// Match the host's normalizeRunSessionKey (workflows/runModel.ts).
export function conversationLink(value){
  if(typeof value!=='string')return null;
  const key=value.replace(/^dashboard[:_]/,'');
  return identifier(key)?'/chat?sid='+encodeURIComponent(key):null;
}
async function read(api,path){
  const controller=new AbortController();let timer;
  try{return await Promise.race([Promise.resolve().then(()=>api.get(path,{signal:controller.signal})),new Promise((_,reject)=>{timer=setTimeout(()=>{controller.abort();reject(Error('Source timed out.'));},20000);})]);}
  finally{clearTimeout(timer);}
}
function unavailable(name,error){return {items:[],coverage:{name,status:'unavailable',detail:error?.status===403||error?.name==='AppApiPermissionError'?'Read permission is not active. No results from this source can be inferred.':'Source could not be read. This is not an empty search.'}};}

export async function searchAppSessions(api,query){
  const name='Crew conversations';
  if(query.length<2)return {items:[],coverage:{name,status:'not searched',detail:'Native session search requires at least two characters.'}};
  try{
    const data=await read(api,'/api/sessions/search?'+new URLSearchParams({q:query,limit:String(LIMIT)}));
    if(!Array.isArray(data?.sessions))throw Error('Invalid session response.');
    const allowed=data.sessions.filter(s=>conversationLink(s.key)&&!['temporary','incognito'].includes(s.memory_mode));
    return {items:allowed.slice(0,LIMIT).map(s=>({id:'session:'+s.key,title:string(s.title)||'Earlier conversation',kind:'Crew conversation · transcript not read',url:conversationLink(s.key),date:string(s.created)||null,evidenceLevel:'reference',sourceType:'session_reference'})),coverage:{name,status:'limited',detail:allowed.length+' returned references from native content search in the current authenticated scope; at most '+LIMIT+' returned. Full-page dashboard access uses the signed-in owner’s scope; app-token callers remain app-owned only. Full transcripts were not read or copied.'}};
  }catch(error){return unavailable(name,error);}
}

export async function searchPresentationOutputs(api,query){
  const name='Presentation Forge outputs';
  try{
    const data=await read(api,'/api/apps/presentation-forge/state');
    if(!Array.isArray(data?.jobs))throw Error('Invalid Presentation Forge catalog.');
    const q=query.toLowerCase(),jobs=data.jobs.slice(0,2000),items=[];
    for(const job of jobs){
      if(!identifier(job.jobId)||job.deleted||job.archived)continue;
      // Only titles/topics are searched. Paths, briefs, scripts and binaries are not evidence.
      const title=string(job.title),topic=string(job.brief?.sources?.topic)||string(job.brief?.research?.subject);
      if(![title,topic].some(text=>text.toLowerCase().includes(q)))continue;
      const outputs=Array.isArray(job.outputs)?job.outputs:[];
      const files=[...new Set(outputs.map(o=>o?.file).filter(file=>typeof file==='string'&&/^[A-Za-z0-9][A-Za-z0-9._-]{0,180}$/.test(file)&&!file.includes('..')))];
      if(!files.length)continue;
      items.push({id:'presentation-forge:'+job.jobId,title:title||'Presentation Forge output',kind:'Presentation Forge · '+(string(job.status)||'status unknown')+' · files not read',sourceType:'app_output_reference',evidenceLevel:'reference',date:string(job.updatedAt)||string(job.createdAt)||null,url:'/presentation-forge',snippet:topic?topic.slice(0,600):null,outputs:files.map(file=>({name:file,url:'/api/apps/presentation-forge/output/'+encodeURIComponent(job.jobId)+'/'+encodeURIComponent(file)})),originSession:identifier(job.slotKey)?job.slotKey:null});
    }
    return {items:items.slice(0,LIMIT),coverage:{name,status:'limited',detail:items.length+' matching jobs; '+Math.max(0,items.length-LIMIT)+' omitted. Titles/topics and output names only; file contents were not searched. This legacy catalog covers this Crew installation and supplies no per-account ownership proof.'+(data.jobs.length>jobs.length?' Only the first 2,000 catalog jobs were checked.':'')}};
  }catch(error){return unavailable(name,error);}
}
