const array=value=>Array.isArray(value)?value:[];
const STOP=new Set('a an and are as at be by de des du en et for from in is la le les of on or pour sur the to un une with about my topic subject study studies understand understanding knowledge learning learn notes documents document presentation presentations work research current overview'.split(' '));
const pair=(a,b)=>[a,b].sort().join('\0');
function terms(topic){
  const found=new Map();
  for(const term of (String(topic.title||'')+' '+String(topic.purpose||'')).match(/[\p{L}\p{N}][\p{L}\p{N}-]+/gu)||[]){
    const key=term.toLocaleLowerCase();
    if(!STOP.has(key)&&(term.length>=4||/^[A-Z][A-Z0-9]{1,7}$/.test(term)))found.set(key,term);
  }
  return found;
}
function currentSources(topic){
  return new Set(Array.isArray(topic.materials)?topic.materials.filter(source=>!source.withdrawn&&!source.archived).map(source=>source.id):array(topic.sources));
}
export function topicConnectionsModel(subjects=[],relations=[]){
  const topics=subjects.filter(topic=>!topic.archived&&!topic.merged_into),grouped=subjects.filter(topic=>!topic.archived&&topic.merged_into),ids=new Set(topics.map(topic=>topic.id)),recorded=new Map();
  for(const relation of [...relations,...subjects.flatMap(topic=>array(topic.relations))]){
    if(!ids.has(relation.from)||!ids.has(relation.to)||relation.from===relation.to||['dismissed','superseded','rejected'].includes(relation.state))continue;
    const key=pair(relation.from,relation.to),accepted=['accepted','approved','adopted'].includes(relation.state);
    if(recorded.get(key)?.status==='accepted')continue;
    recorded.set(key,{...relation,id:relation.id||'recorded:'+key,from:relation.from,to:relation.to,status:accepted?'accepted':'recorded_proposal',reason:relation.reason||relation.rationale||'Recorded relationship; explanation not supplied.',heuristic:false});
  }
  const suggestions=[];
  for(let i=0;i<topics.length;i++)for(let j=i+1;j<topics.length;j++){
    const a=topics[i],b=topics[j],key=pair(a.id,b.id);if(recorded.has(key))continue;
    const sources=currentSources(a),shared=[...currentSources(b)].filter(id=>sources.has(id));
    const aTerms=terms(a),overlap=[...terms(b)].filter(([word])=>aTerms.has(word)).map(([,original])=>original);
    if(!shared.length&&!overlap.length)continue;
    suggestions.push({id:'suggestion:'+key,from:a.id,to:b.id,status:'suggestion',heuristic:true,shared_source_ids:shared,shared_terms:overlap,reason:(shared.length?'Shares '+shared.length+' current linked '+(shared.length===1?'source':'sources')+'. ':'')+(overlap.length?'Shared words: '+overlap.slice(0,6).join(', ')+'. ':'')+'Heuristic suggestion only; relevance and relationship have not been reviewed.'});
  }
  return {topics,grouped,links:[...recorded.values(),...suggestions]};
}
export function combinedTopicTitle(topics){return topics.map(topic=>topic.title).join(' + ').slice(0,200);}
export function selectedTopicLinks(model,ids){const selected=new Set(ids);return model.links.filter(link=>selected.has(link.from)&&selected.has(link.to));}
export function activeMergeGroups(subjects=[]){
  const groups=new Map();
  for(const subject of subjects){
    const group=subject.topic_group||subject.group;
    if(group&&group.id&&group.mode==='merge'&&!['undone','reversed'].includes(group.status)&&group.can_undo!==false)groups.set(group.id,group);
  }
  return [...groups.values()];
}
