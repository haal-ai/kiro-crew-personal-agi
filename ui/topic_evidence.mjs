import {findPriorWork} from './prior_work.mjs';
import {connectionCandidates} from './connection_review.mjs';
const STOP=new Set('a an and are as at be by de des du en et for from in is la le les of on or pour sur the to un une with about my topic subject study studies understand understanding knowledge'.split(' '));
export function topicEvidenceQueries(subject){
  const title=typeof subject?.title==='string'?subject.title.trim().slice(0,200):'';
  if(!title||/[\r\n\0]/.test(title))throw Error('Choose a named topic before finding evidence.');
  const tokens=value=>(typeof value==='string'?value:'').match(/[\p{L}\p{N}][\p{L}\p{N}-]+/gu)||[];
  const words=tokens(title).filter(word=>!STOP.has(word.toLowerCase()));
  const aspects=[subject.purpose,...(Array.isArray(subject.aspects)?subject.aspects:[subject.aspects])].filter(value=>typeof value==='string').flatMap(value=>value.split(/[;\n\r]+/)).map(value=>value.trim().slice(0,200)).filter(value=>value&&!value.includes('\0')&&tokens(value).some(word=>!STOP.has(word.toLowerCase())));
  const seen=new Set(),queries=[];
  for(const query of [title,...words,...aspects]){
    const key=query.toLocaleLowerCase();if(seen.has(key))continue;seen.add(key);queries.push(query.slice(0,200));if(queries.length===4)break;
  }
  return queries;
}
export async function gatherTopicEvidence(api,subject,library={},scope={}, {find=findPriorWork}={}){
  if(!subject?.id)throw Error('Choose an existing topic before finding evidence.');
  const queries=topicEvidenceQueries(subject),results=await Promise.allSettled(queries.map(query=>find(api,query,library,scope))),coverage=[],byKey=new Map();
  results.forEach((result,index)=>{
    const query=queries[index];
    if(result.status==='rejected'){coverage.push({query,name:'Query',status:'unavailable',detail:result.reason?.message||'Search failed; coverage unknown.'});return;}
    coverage.push(...(result.value.coverage||[]).map(row=>({...row,query})));
    // Convert individually: the connection-assistant's 24-item display limit must
    // not discard later providers (notably presentations) before this merge.
    const originals=(result.value.items||[]).filter(item=>{
      if(!/^(?:run|question):/.test(item.id))return true;
      // Earlier question matches omit subjectId; recover only their known owner
      // from the already loaded library, without fetching conversation content.
      const question=item.id.startsWith('question:')?(library.daily_questions||[]).find(row=>'question:'+row.id===item.id):null;
      return (item.subjectId||question?.subject_id)!==subject.id;
    });
    for(const candidate of originals.flatMap(item=>connectionCandidates({items:[item]},subject))){
      const known=byKey.get(candidate.key);
      if(known){if(!known.matchedQueries.includes(query))known.matchedQueries.push(query);continue;}
      byKey.set(candidate.key,{...candidate,subjectId:subject.id,matchedQueries:[query],selectionState:'suggested_not_linked'});
    }
  });
  const all=[...byKey.values()],groups=new Map(),candidates=[];
  for(const candidate of all){const kind=candidate.sourceType+':'+(candidate.kind||'');if(!groups.has(kind))groups.set(kind,[]);groups.get(kind).push(candidate);}
  // Round robin keeps bounded presentation/reference results visible alongside
  // document excerpts, even when an earlier provider fills its own result limit.
  while(candidates.length<40&&[...groups.values()].some(rows=>rows.length))for(const rows of groups.values())if(rows.length&&candidates.length<40)candidates.push(rows.shift());
  return {subjectId:subject.id,queries,candidates,coverage,total:all.length,omitted:Math.max(0,all.length-40),bounded:true,autoLinked:false,checkedAt:new Date().toISOString()};
}
