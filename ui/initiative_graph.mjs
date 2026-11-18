// A read-only projection. Overlap is not a dependency or an approved mapping.
export function initiativeGraph(view={}, {includeCandidates=true}={}){
 const initiatives=(view.initiatives||[]).filter(i=>i.status!=='archived'),topics=(view.topics||[]).filter(t=>t.status!=='archived');
 const owners=new Map(initiatives.map(i=>[i.id,i])),subjects=new Map(topics.map(t=>[t.id,t])),links=new Map();
 const topicSets=new Map(initiatives.map(i=>[i.id,new Map()])),folderSets=new Map(initiatives.map(i=>[i.id,new Map()]));
 function topicLink(from,to,state,proposal){
  if(!owners.has(from)||!subjects.has(to))return;
  const key=JSON.stringify([from,to]),prior=links.get(key);
  if(prior?.state==='saved')return;
  const value={from,to,state,proposal};links.set(key,value);topicSets.get(from).set(to,value);
 }
 function folderLink(owner,folder,state){
  if(!owners.has(owner)||!folder.provider||!folder.locator)return;
  const key=JSON.stringify([folder.provider,folder.locator,folder.recursive!==false]),rows=folderSets.get(owner);
  if(rows.get(key)?.state!=='saved')rows.set(key,{...folder,key,state});
 }
 for(const i of initiatives)for(const id of new Set(i.topic_ids||[]))topicLink(i.id,id,'saved');
 for(const folder of view.folders||[]){
  const ids=folder.all_initiatives?initiatives.map(i=>i.id):folder.initiative_ids||[];
  for(const id of ids)folderLink(id,folder,'saved');
 }
 if(includeCandidates)for(const p of view.mapping?.proposals||[]){
  if(p.status!=='proposed'||p.stale)continue;
  if(p.kind==='topic')topicLink(p.initiative_id,p.target?.id,'candidate',p.id);
  if(p.kind==='folder'&&p.target)folderLink(p.initiative_id,p.target,'candidate');
 }
 const overlaps=[];
 for(let a=0;a<initiatives.length;a++)for(let b=a+1;b<initiatives.length;b++){
  const from=initiatives[a].id,to=initiatives[b].id,row={from,to,savedTopics:[],candidateTopics:[],savedFolders:[],candidateFolders:[]};
  for(const [id,left] of topicSets.get(from)){
   const right=topicSets.get(to).get(id);if(!right)continue;
   row[left.state==='saved'&&right.state==='saved'?'savedTopics':'candidateTopics'].push(subjects.get(id));
  }
  for(const [key,left] of folderSets.get(from)){
   const right=folderSets.get(to).get(key);if(!right)continue;
   row[left.state==='saved'&&right.state==='saved'?'savedFolders':'candidateFolders'].push(left);
  }
  if(row.savedTopics.length+row.candidateTopics.length+row.savedFolders.length+row.candidateFolders.length){
   row.state=row.savedTopics.length||row.savedFolders.length?'saved':'candidate';overlaps.push(row);
  }
 }
 const topicLinks=[...links.values()],savedTopics=new Set(topicLinks.filter(e=>e.state==='saved').map(e=>e.to));
 return {initiatives,topics,topicLinks,overlaps,unlinkedTopics:topics.filter(t=>!savedTopics.has(t.id)),
  stats:{saved:topicLinks.filter(e=>e.state==='saved').length,candidates:topicLinks.filter(e=>e.state==='candidate').length}};
}

export function initiativeGraphLayout(source,targets,width=640){
 const w=Math.max(200,Math.floor(width)),height=Math.max(172,targets.length*112+32),nodeWidth=(w-56)/2;
 return {width:w,height,source:{...source,x:8,y:Math.min(150,(height-100)/2),width:nodeWidth,height:100},
  targets:targets.map((n,index)=>({...n,x:w-8-nodeWidth,y:16+index*112,width:nodeWidth,height:100}))};
}
