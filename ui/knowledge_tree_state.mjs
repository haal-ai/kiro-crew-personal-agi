import {clusterTree} from './brain_sources.mjs';
export function knowledgeTreeModel(clusters=[],domains=[],filter=''){
 const all=clusterTree(clusters),query=String(filter||'').trim().toLocaleLowerCase(),matches=c=>[c.title,c.summary].some(v=>String(v||'').toLocaleLowerCase().includes(query));
 const visible=(root,domainMatch=false)=>!query||domainMatch||matches(root)?root:root.children.some(matches)?{...root,children:root.children.filter(matches)}:null;
 const ids=new Map(all.map(root=>[root.id,root])),assigned=new Set(),groups=[];
 for(const domain of domains){
  const roots=[];const domainMatch=[domain.title,domain.summary].some(v=>String(v||'').toLocaleLowerCase().includes(query));
  for(const id of domain.root_ids||[]){if(assigned.has(id)||!ids.has(id))continue;assigned.add(id);const root=visible(ids.get(id),domainMatch);if(root)roots.push(root);}
  if(roots.length)groups.push({...domain,roots});
 }
 const unassigned=all.filter(root=>!assigned.has(root.id)).map(root=>visible(root)).filter(Boolean);
 return {groups,unassigned,totalRoots:all.length,totalClusters:all.reduce((n,r)=>n+1+r.children.length,0),query};
}
