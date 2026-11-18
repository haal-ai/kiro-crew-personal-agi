import {discoverArtifacts,searchKnowledge} from './crew_sources.mjs';
import {searchRepositoryMaterials,readRepositoryExcerpt} from './repository_sources.mjs';
const ROOT='/api/apps/personal-hub/';
const opts=()=>({signal:AbortSignal.timeout(20000)});
export const questionTemplates=[
  ['What did I do?','What have I already studied or produced about this subject? Cite dated material.'],
  ['What do I know?','What does my linked evidence establish, and what remains uncertain?'],
  ['Is it current?','Which dated claims need checking against newer evidence? Do not infer currency from age alone.'],
  ['What changed?','Compare recorded source revisions and explain what changed; identify missing revision evidence.'],
  ['Connected material','Which selected documents, code references, decks and videos connect to this question, and why? Do not infer code changes.'],
  ['My current job','How can I reuse this subject for my current job or audience? Separate evidence, assumptions and proposed recommendations.']
];
export function subjectQueries(subject){
  const title=String(subject?.title||'').trim().slice(0,200);
  if(!title)throw Error('Choose a named subject.');
  const token=title.split(/[^\p{L}\p{N}-]+/u).find(w=>w.length>=4&&!/^(what|does|this|that|with|from|about|study|understand)$/i.test(w));
  return {artifactQueries:[...new Set([title,token].filter(Boolean))].slice(0,2),knowledgeQuery:(title+' '+String(subject.purpose||'').trim().slice(0,280)).trim().slice(0,500)};
}
export async function discoverSubjectMaterial(api,subject,{collections=[],includeSharedKnowledge=false,includeNativeArtifacts=false}={}){
  if(!Array.isArray(collections)||collections.length>5)throw Error('Select at most five repository collections.');
  const queries=subjectQueries(subject),coverage=[],candidates=[],seen=new Set();
  const requests=includeNativeArtifacts?queries.artifactQueries.map(q=>({service:'Artifacts (explicit external selection)',query:q,run:()=>discoverArtifacts(api,q)})):[];
  if(!includeSharedKnowledge)coverage.push({service:'Shared Crew Knowledge',status:'excluded_from_collection_retrieval',count:0});
  if(!includeNativeArtifacts)coverage.push({service:'Artifacts',status:'not_selected_external_source',count:0});
  if(collections.length){for(const collection of collections){requests.push({service:'Repository: '+collection.name,query:subject.title,run:async()=>{const [r]=await searchRepositoryMaterials(api,subject.title,[collection],{includeSharedKnowledge});return r;}});}}
  else if(includeSharedKnowledge)requests.push({service:'Knowledge (explicit external selection)',query:queries.knowledgeQuery,run:()=>searchKnowledge(api,queries.knowledgeQuery,{limit:5,subject:subject.title})});
  const results=await Promise.allSettled(requests.map(r=>r.run()));
  results.map((result,i)=>({result,i})).sort((a,b)=>Number(requests[b.i].service.startsWith('Repository:'))-Number(requests[a.i].service.startsWith('Repository:'))).forEach(({result,i})=>{
    const request=requests[i],value=result.status==='fulfilled'?result.value:{status:'error',items:[],error:{code:'request_failed'}};
    coverage.push({service:request.service,query:request.query,status:value.status,count:value.items?.length||0,error:value.error?.code||null,details:value.coverage||null});
    for(const item of value.items||[]){
      const key=item.sourceType+':'+item.nativeId;if(seen.has(key)||candidates.length>=12)continue;seen.add(key);
      candidates.push({...item,key,subjectId:subject.id,selectionState:'suggested_not_linked',why:item.sourceType==='repository_excerpt'?'Direct literal keyword match in the selected repository original; not a semantic relationship or Crew Knowledge indexing claim.':'Returned by native '+request.service+' for “'+request.query+'”. Relevance still needs your review.'});
    }
  });
  return {subjectId:subject.id,candidates,coverage,bounded:true,autoLinked:false,collectionRetrieval:!includeSharedKnowledge,semanticSearch:'isolated_semantic_search_unavailable'};
}
export async function linkDiscoveredMaterial(api,subjectId,candidate){
  if(candidate.subjectId!==subjectId)throw Error('This suggestion belongs to another subject. Find material for the current subject.');
  const library=await api.get(ROOT+'library',opts()),subject=library.subjects.find(s=>s.id===subjectId);
  if(!subject)throw Error('Selected subject is no longer available.');
  let payload;
  if(candidate.sourceType==='artifact'){
    if(!Number.isInteger(candidate.version)||candidate.version<1)throw Error('A native artifact version is required.');
    const item=await api.get('/api/artifacts/'+encodeURIComponent(candidate.nativeId)+'/versions/'+candidate.version,opts());
    if(!['markdown','text','json','svg'].includes(item.kind)||!item.content?.trim())throw Error('This is a reference only. Supply readable slides, notes or a transcript before linking it as evidence.');
    payload={key:'artifact:'+candidate.nativeId,title:item.name||candidate.title,kind:'artifact',text:item.content,url:'/artifacts/'+candidate.nativeId,slug:candidate.nativeId,artifact_version:candidate.version,native_id:candidate.nativeId,origin_session:item.session_key||null,source_timestamp:item.updated_at||null,evidence_level:'text_extracted',media_type:item.kind};
  }else if(candidate.sourceType==='knowledge'){
    const item=await api.get('/api/knowledge/items/'+encodeURIComponent(candidate.nativeId),opts());
    if(item.status!=='active'||!item.content?.trim())throw Error('Selected Knowledge evidence is unavailable or has no readable text.');
    if(candidate.revision?.contentHash&&item.content_hash!==candidate.revision.contentHash)throw Error('Knowledge evidence changed. Discover again before connecting.');
    if(candidate.scope?.sourceId&&item.source_id!==candidate.scope.sourceId)throw Error('Knowledge source scope changed. Discover again.');
    payload={key:'knowledge:'+item.id,title:item.title||candidate.title,kind:'knowledge_excerpt',text:item.content,url:'/api/knowledge/items/'+encodeURIComponent(item.id),native_id:item.id,native_source_uri:item.source_uri||null,source_timestamp:item.updated_at||null,evidence_level:'text_extracted_excerpt'};
  }else if(candidate.sourceType==='repository_excerpt'){
    const item=await readRepositoryExcerpt(api,candidate);
    payload={key:'repository:'+candidate.scope.collectionId+':'+candidate.locator.relativeFile,title:item.title,kind:'repository_excerpt',text:item.content,url:item.url,native_id:candidate.scope.collectionId+':'+candidate.locator.relativeFile,native_source_uri:candidate.locator.relativeFile,evidence_level:'explicitly_selected_repository_excerpt_not_indexed'};
  }else throw Error('Unsupported native suggestion type.');
  const source=await api.post(ROOT+'capture',{...payload,subject:subject.title},opts());
  await api.post(ROOT+'subject',{...subject,sources:[...new Set([...subject.sources,source.id])]},opts());
  return source;
}
