export const DISCOVERY_API='/api/apps/personal-hub/discovery';
export const discoveryRunning=run=>['ready','starting','queued','searching','reading','matching','ranking','running','stopping'].includes(run?.status);

export function publicSourceURL(value){
 if(typeof value!=='string'||!/^https?:\/\//i.test(value))return null;
 try{const u=new URL(value);return ['http:','https:'].includes(u.protocol)&&!u.username&&!u.password?u.href:null;}catch{return null;}
}

export function publicDomains(value=''){
 const domains=[];
 for(const part of String(value).split(/[\s,;]+/).filter(Boolean)){
  let hostname;
  try{const u=new URL(part.includes('://')?part:'https://'+part);if(!['http:','https:'].includes(u.protocol)||u.username||u.password||u.port||u.search||u.hash||!['','/'].includes(u.pathname))throw Error();hostname=u.hostname.toLowerCase();}catch{throw Error('Enter website names only, such as arxiv.org or microsoft.com.');}
  if(!/^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}$/i.test(hostname))throw Error('Use public website names, such as arxiv.org.');
  if(!domains.includes(hostname))domains.push(hostname);
 }
 if(domains.length>8)throw Error('Choose up to eight websites.');
 return domains;
}

export function discoveryScope(clusters=[],links=[],selected=''){
 const current=clusters.filter(c=>c?.id&&c.status!=='archived'&&c.archived!==true),known=new Map(current.map(c=>[c.id,c]));
 if(!known.has(selected))return {clusters:[],neighbors:[]};
 const ids=new Set([selected]);let changed=true;
 while(changed){changed=false;for(const c of current)if(!ids.has(c.id)&&ids.has(c.parent_id)){ids.add(c.id);changed=true;}}
 const neighborIds=new Map();
 for(const link of links){
  if(!link||link.status!=='active'||!Number.isFinite(link.score)||link.score<.65||link.score>1)continue;
  const a=link.from_id,b=link.to_id;if(!known.has(a)||!known.has(b)||ids.has(a)===ids.has(b))continue;
  const other=ids.has(a)?b:a,previous=neighborIds.get(other);if(!previous||previous.score<link.score)neighborIds.set(other,{...known.get(other),score:link.score,reason:link.reason});
 }
 return {clusters:current.filter(c=>ids.has(c.id)),neighbors:[...neighborIds.values()].sort((a,b)=>b.score-a.score||String(a.title).localeCompare(String(b.title)))};
}

export function sourceEvidence(candidate={}){
 const level=candidate.evidence_level||candidate.source?.evidence_level;
 if(level==='search_snippet')return {label:'Search excerpt',readable:true,detail:'Only the search excerpt was captured. The full source was not read.'};
 if(level==='page_excerpt')return {label:'Page excerpt',readable:true,detail:'A bounded page excerpt was captured. This may cover only part of the source.'};
 return {label:'Reference only',readable:false,detail:'Readable source text has not been confirmed.'};
}

export function candidateCanAdd(candidate={}){
 return candidate.status==='pending'&&candidate.can_add!==false&&candidate.baseline_current!==false&&sourceEvidence(candidate).readable&&!!publicSourceURL(candidate.url||candidate.canonical_url||candidate.source?.url);
}

export function discoveryReviewSummary(candidates=[]){
 return {pending:candidates.filter(c=>c.status==='pending').length,added:candidates.filter(c=>c.status==='added').length,dismissed:candidates.filter(c=>c.status==='dismissed').length};
}

export function relevanceLabel(score){return Number.isFinite(score)&&score>=0&&score<=1?Math.round(score*100)+'% relevance':'Suggested match';}

export function discoveryDate(value){
 if(!value)return 'Date not provided';const date=new Date(typeof value==='number'&&value<1e12?value*1000:value);
 return Number.isNaN(date.valueOf())?'Date not provided':date.toLocaleDateString(undefined,{year:'numeric',month:'short',day:'numeric'});
}

export function discoveryCoverage(run={},plan={}){
 const lines=[],coverage=run?.coverage,scope=plan?.coverage;
 if(Array.isArray(coverage))for(const entry of coverage){const text=typeof entry==='string'?entry:entry?.detail||entry?.message||entry?.status;if(text)lines.push(text);}
 else if(coverage&&typeof coverage==='object'){
  for(const [key,label]of [['tool_sources','public sources captured'],['review_candidates','suggestions prepared'],['outside_window','sources outside the date window'],['undated_sources','sources with unknown publication dates'],['deduplicated_sources','duplicate sources removed']])if(Number.isFinite(coverage[key]))lines.push(coverage[key]+' '+label);
 }
 if(scope&&typeof scope==='object'){
  if(Number.isFinite(scope.scope_clusters)&&Number.isFinite(scope.baseline_items))lines.push('Compared with '+scope.scope_clusters+' clusters and '+scope.baseline_items+' saved source excerpts.');
  if(scope.omitted_clusters>0)lines.push(scope.omitted_clusters+' related clusters were outside this bounded comparison.');
  if(scope.omitted_items>0)lines.push(scope.omitted_items+' saved items were outside this bounded comparison.');
 }
 return lines;
}
