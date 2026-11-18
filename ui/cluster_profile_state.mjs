export const SUBJECT_TYPES={technical:'Technical',process:'Process',research:'Research',strategy:'Strategy',philosophy:'Philosophy',operations:'Operations',mixed:'Mixed',unclassified:'Type awaiting analysis'};
export const subjectLabel=cluster=>SUBJECT_TYPES[cluster?.subject_type]||SUBJECT_TYPES.unclassified;
export function conciseSummary(value,limit=360){
 const text=String(value||'A concise summary will appear after semantic analysis.').replace(/\s+/g,' ').trim();
 if(text.length<=limit)return text;
 const cut=text.slice(0,limit-1),space=cut.lastIndexOf(' ');
 return (space>limit*.65?cut.slice(0,space):cut).trimEnd()+'…';
}
function sourceDate(item,instant){
 const value=item?.origin?.published_at||item?.origin?.source_timestamp||item?.origin?.source_updated_at;
 if(!value)return null;
 const result=new Date(typeof value==='number'&&value<1e12?value*1000:value);
 return !Number.isFinite(result.valueOf())||result.valueOf()>instant.valueOf()+86400000?null:result;
}
export function clusterProfile(cluster,clusters=[],items=[],instant=new Date()){
 const children=clusters.filter(c=>c.status!=='archived'&&c.parent_id===cluster.id),ids=new Set([...(cluster.item_ids||[]),...children.flatMap(c=>c.item_ids||[])]);
 const sources=items.filter(i=>ids.has(i.id)&&i.status!=='archived'),dates=sources.map(i=>sourceDate(i,instant)).filter(Boolean).sort((a,b)=>a-b);
 const bands=[0,0,0,sources.length-dates.length];for(const date of dates){const days=(instant-date)/86400000;bands[days<=30?0:days<=180?1:2]++;}
 const analyzed=sources.map(i=>i.analyzed_at).filter(Boolean).map(v=>new Date(v)).filter(d=>Number.isFinite(d.valueOf())).sort((a,b)=>a-b);
 const format=date=>date.toLocaleDateString(undefined,{month:'short',year:'numeric'});
 const dateLabel=dates.length?format(dates[0])+(format(dates[0])===format(dates.at(-1))?'':' – '+format(dates.at(-1))):'Source dates unavailable';
 const fullSummary=String(cluster.summary||'A concise summary will appear after semantic analysis.').replace(/\s+/g,' ').trim();
 return {type:subjectLabel(cluster),summary:conciseSummary(fullSummary),fullSummary,children,parent:clusters.find(c=>c.id===cluster.parent_id),count:sources.length,dated:dates.length,unknown:sources.length-dates.length,bands,dateLabel,lastAnalyzed:analyzed.at(-1)||null};
}
export function clusterTooltip(cluster,profile){return cluster.title+' · '+profile.type+'\n'+profile.summary+'\n'+profile.count+' source items · '+profile.dateLabel+(profile.unknown?' · '+profile.unknown+' undated':'');}
