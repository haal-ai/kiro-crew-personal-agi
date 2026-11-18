// Bounded retrieval over existing sources; no model calls or second index.
import {discoverArtifacts,searchKnowledge} from './crew_sources.mjs';
import {searchRepositoryMaterials,repositoryCollectionKey} from './repository_sources.mjs';
import {repositoryPreview} from './repository_search.mjs';
import {searchAppSessions,searchPresentationOutputs} from './app_discovery.mjs';

export function priorWorkQuery(value){
  if(typeof value!=='string'||!value.trim()||value.trim().length>200||/[\r\n\0]/.test(value))throw Error('Enter a topic or exact phrase of 1–200 characters on one line.');
  return value.trim();
}
export function priorWorkURL(value){
  if(typeof value!=='string'||!value||value.includes('\\'))return null;
  if(value.startsWith('/')&&!value.startsWith('//')){
    const pathname=new URL(value,'https://local.invalid').pathname;
    return /^\/(?:artifacts(?:\/|$)|chat(?:\/|$)|presentation-forge$|api\/knowledge\/items(?:\/|$)|api\/apps\/presentation-forge\/output\/[A-Za-z0-9_-]+\/[A-Za-z0-9][A-Za-z0-9._-]*$)/.test(pathname)&&!value.split(/[?#]/)[0].includes('..')?value:null;
  }
  try{const u=new URL(value);return ['https:','http:'].includes(u.protocol)&&!u.username&&!u.password?u.href:null;}catch{return null;}
}
export function savedWorkMatches(library,query){
  const q=priorWorkQuery(query),matches=value=>typeof value==='string'&&value.toLowerCase().includes(q.toLowerCase());
  const subjects=library.subjects||[],items=[];
  for(const s of subjects){
    if(s.archived)continue;
    if(matches(s.title)||matches(s.purpose))items.push({id:'subject:'+s.id,subjectId:s.id,title:s.title,kind:'Saved subject',snippet:repositoryPreview(s.purpose,q),date:s.updated||s.created||null});
  }
  for(const s of library.sources||[]){
    if(s.withdrawn||s.archived)continue;
    const v=s.versions?.at(-1);if(!v)continue;
    if(![s.title,s.subject,v.text].some(matches))continue;
    const owner=subjects.find(x=>!x.archived&&x.sources?.includes(s.id));
    items.push({id:'source:'+s.id,subjectId:owner?.id||null,title:s.title,kind:'Saved source snapshot',snippet:repositoryPreview(v.text,q),url:priorWorkURL(v.url),reference:v.url||null,date:v.source_timestamp||v.captured||null,version:s.versions.length});
  }
  for(const r of library.runs||[]){
    if(r.archived)continue;
    const output=r.outputs?.at(-1),owner=subjects.find(x=>!x.archived&&(x.id===r.subject_id||x.runs?.some(run=>run.id===r.id)));
    if(![r.workflow?.name,owner?.title,...(!r.stale?[output?.text]:[])].some(matches))continue;
    items.push({id:'run:'+r.id,subjectId:owner?.id||null,title:r.workflow?.name||'Previous output',kind:r.stale?'Previous output · needs refresh':'Previous output · '+(r.decision||'review status unknown'),snippet:r.stale?'Evidence changed. Open the original output and review its sources.':repositoryPreview(output?.text,q),url:output?.slot?'/chat?sid='+encodeURIComponent(output.slot):null,date:r.updated||null});
  }
  for(const question of library.daily_questions||[]){
    if(!matches(question.question))continue;
    items.push({id:'question:'+question.id,title:question.question,kind:'Earlier question · transcript not searched',snippet:'Open the native conversation to inspect its answer.',url:question.slot?'/chat?sid='+encodeURIComponent(question.slot):null,date:question.created||null});
  }
  return {items:items.slice(0,20),total:items.length,omitted:Math.max(0,items.length-20)};
}
export async function findPriorWork(api,query,library,{collections=[],includeNativeArtifacts=false,includeSharedKnowledge=false,includeAppSessions=false,includePresentationForge=false}={}){
  const q=priorWorkQuery(query);
  if(!Array.isArray(collections)||collections.length>5||collections.some(c=>c.hidden))throw Error('Choose at most five visible repositories.');
  const local=savedWorkMatches(library,q),coverage=[{name:'Saved Personal AGI material',status:'searched',detail:local.total+' matches; '+local.omitted+' omitted. Text matching in loaded subjects, current snapshots, outputs and question titles; not transcript search.'}];
  const items=[...local.items];
  const tasks=[
    ['Repositories',()=>collections.length?searchRepositoryMaterials(api,q,collections):[]],
    ['Crew artifacts',()=>includeNativeArtifacts?discoverArtifacts(api,q):null],
    ['Crew Knowledge',()=>includeSharedKnowledge?searchKnowledge(api,q,{limit:5}):null],
    ['Crew conversations',()=>includeAppSessions?searchAppSessions(api,q):null],
    ['Presentation Forge outputs',()=>includePresentationForge?searchPresentationOutputs(api,q):null]
  ];
  const results=await Promise.allSettled(tasks.map(([,run])=>run()));
  results.forEach((result,index)=>{
    const name=tasks[index][0];
    if(result.status==='rejected'){coverage.push({name,status:'unavailable',detail:result.reason?.message||'Read failed; coverage unknown.'});return;}
    const value=result.value;
    if(index===0){
      if(!collections.length)coverage.push({name,status:'not selected',detail:'Choose repositories in search scope.'});
      for(const row of value){
        coverage.push({name:row.collection.name,status:row.status==='ready'?'searched':'unavailable',detail:row.status==='ready'?row.items.length+' returned excerpts; literal matching in selected tracked documentation. Result limits apply.':'Repository read failed; this is not an empty search.',details:row.coverage});
        for(const item of row.items||[])items.push({...item,id:'repository:'+repositoryCollectionKey(row.collection)+':'+item.id,kind:'Repository excerpt',snippet:repositoryPreview(item.snippet,q)});
      }
      return;
    }
    if(value===null){coverage.push({name,status:'not selected',detail:'Enable this source explicitly in search scope.'});return;}
    if(index>=3){coverage.push(value.coverage);items.push(...value.items);return;}
    coverage.push({name,status:value.status==='ready'?'searched':'unavailable',detail:value.status==='ready'?value.items.length+' returned; '+(index===1?'titles and references only; artifact bodies not read.':'bounded excerpts only.')+(value.truncated?' More results omitted.':''):'Native source unavailable; coverage unknown.'});
    for(const item of value.items||[])items.push({...item,id:name+':'+item.id,kind:index===1?'Artifact reference · content not read':'Knowledge excerpt',snippet:repositoryPreview(item.snippet,q),url:priorWorkURL(item.url)});
  });
  const sessionStatus=coverage.find(c=>c.name==='Crew conversations')?.status;
  coverage.push({name:'Past sessions',status:includeAppSessions?sessionStatus||'unavailable':'not searched',detail:includeAppSessions?'See Crew conversations for actual read status. Native content search returns conversation references in the current authenticated scope. Full transcripts, hidden results beyond the limit and remote instances are not read.':'Only saved question titles and explicit conversation links are included; native session search is not selected.'},{name:'Other files and media',status:'not searched',detail:'Unselected folders and unread media are not covered. No whole-disk scan, transcription or indexing was started.'});
  return {query:q,checkedAt:new Date().toISOString(),items,coverage};
}
