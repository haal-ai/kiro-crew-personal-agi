import {captureMemories} from './memory_sources.mjs';
// Capture only through granted, authenticated host APIs. No private stores or model calls.
export const TEXT_LIMIT=24000;
const list=value=>Array.isArray(value)?value:[];
const fail=(source,error)=>({source,status:'unavailable',read:0,detail:error?.status===403?'Permission is not active. This source was not read.':'This source could not be read; its absence is not an empty result.'});
export function readableText(value){return String(value||'').replace(/<(script|style|noscript|svg)\b[^>]*>[\s\S]*?<\/\1\s*>/gi,' ').replace(/<!--[\s\S]*?-->/g,' ').replace(/<[^>]*>/g,'\n').replace(/&nbsp;/gi,' ').replace(/&amp;/gi,'&').replace(/&lt;/gi,'<').replace(/&gt;/gi,'>').replace(/&quot;/gi,'"').replace(/&#39;/g,"'").replace(/[ \t]+/g,' ').replace(/\n\s*\n/g,'\n').trim();}
export function staticSlideText(value){
 // Read static literal slide content without evaluating any source JavaScript.
 // Interpolated templates remain an explicit extraction gap.
 const html=String(value||''),parts=[];
 for(const script of html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script\s*>/gi)){
  const start=script[1].search(/\b(?:const|let|var)\s+(?:slides|SLIDES)\s*=\s*\[/);
  if(start<0)continue;
  const source=script[1].slice(start);
  for(const match of source.matchAll(/\b(?:html|notes|narration|commentary|readText)\s*:\s*`((?:\\[\s\S]|[^`\\])*)`/g)){
   if(match[1].includes('${'))continue;
   const text=readableText(match[1].replace(/\\([`\\])/g,'$1').replace(/\\n/g,'\n'));
   if(text&&!parts.includes(text))parts.push(text);
  }
 }
 return parts.join('\n\n');
}
export function captureLimit(config={}){return Math.max(1,Math.min(200,Math.floor(Number(config.max_items_per_run)||40)));}
export function selectBatch(rows,offset,limit){const values=list(rows);const start=Math.max(0,Math.floor(Number(offset)||0))%Math.max(1,values.length);const batch=values.slice(start,start+limit);return {rows:batch,next:start+batch.length>=values.length?0:start+batch.length,remaining:Math.max(0,values.length-start-batch.length),total:values.length};}
export function artifactProvenance(art){
 const origin={artifact_slug:art.slug,native_id:art.slug,artifact_version:art.version,source_timestamp:art.updated_at||null};
 if(art.kind==='widget'&&art.auto_registered===true&&String(art.name||'').trim().toLowerCase()==='task board')origin.supporting_material='ephemeral-task-board';
 // Registry references describe provenance only: they never authorize regeneration or execution.
 const match=String(art.content||'').match(/\/api\/apps\/([A-Za-z0-9_-]+)\/(?:output\/([A-Za-z0-9_-]+)(?:\/|["'\s<])|jobs\/([A-Za-z0-9_-]+)\/files(?:\/|["'\s<]))/);
 if(match){origin.app=match[1];origin.registry_id=match[2]||match[3];}
 return origin;
}
export function artifactInFocus(art,config={}){
 if(!config.focus_supporting)return true;
 return !(config.excluded_artifacts||[]).includes(art.slug)&&!(art.kind==='widget'&&art.auto_registered===true&&String(art.name||'').trim().toLowerCase()==='task board');
}
export function artifactLocation(art,folders=null){
 if(typeof art?.folder_id!=='string')return undefined;
 if(!art.folder_id)return {folder_id:'',lineage:[]};
 const byId=new Map((folders||[]).map(f=>[f.id,f])),lineage=[],seen=new Set();let id=art.folder_id;
 while(id){
  const folder=byId.get(id);
  if(!folder||seen.has(id)||lineage.length>=32)return {folder_id:art.folder_id,lineage:null};
  seen.add(id);lineage.unshift({id:folder.id,name:folder.name});id=folder.parent_id||'';
 }
 return {folder_id:art.folder_id,lineage};
}
export function artifactItem(art,folders=null){
 if(!art||typeof art.slug!=='string'||typeof art.content!=='string')return null;
 if(!['markdown','text','json','html','widget','svg'].includes(art.kind))return null;
 const visible=['html','widget','svg'].includes(art.kind)?readableText(art.content):art.content.trim();
 const slides=['html','widget'].includes(art.kind)?staticSlideText(art.content):'';
 const text=[slides,visible].filter(Boolean).join('\n\n');if(!text)return null;
 const location=artifactLocation(art,folders);
 return {key:'artifact:'+art.slug,title:art.name||art.slug,text:text.slice(0,TEXT_LIMIT),kind:'artifact',url:'/artifacts/'+encodeURIComponent(art.slug),revision:String(art.version||''),...(location?{location}:{}),origin:{...artifactProvenance(art),characters:text.length,truncated:text.length>TEXT_LIMIT,coverage:slides?'Static slide literals and visible text; interpolated templates, audio and other scripts are not analysed':'readable text; embedded media and scripts are not analysed'}};
}
export const isInternalKnowledgeSession=(key,config={})=>{
 const identity=String(key||'').replace(/^(?:(?:session|dashboard)[:_])+/,'');
 return /^personal-hub-(brain-|maint-)/.test(identity)||!!config.focus_supporting&&/^personal-hub-(?:(?:ask|question)-[A-Za-z0-9_-]+|[a-f0-9]{12,64}(?:-[A-Za-z0-9_-]+)?)$/.test(identity);
};
export function sessionItem(row,messages){
 if(!row?.key||isInternalKnowledgeSession(row.key)||['temporary','incognito'].includes(row.memory_mode)||!Array.isArray(messages))return null;
 const readable=messages.filter(m=>['user','assistant'].includes(m.role)&&typeof m.content==='string');const text=readable.map(m=>'['+m.role+']\n'+m.content).join('\n\n').trim();if(!text)return null;
 const ts=readable.at(-1)?.ts||row.updated||row.created||null;
 return {key:'session:'+row.key,title:row.title||'Crew conversation',text:text.slice(0,TEXT_LIMIT),kind:'session',url:'/chat?sid='+encodeURIComponent(row.key.replace(/^dashboard[:_]/,'')),revision:String(ts||'')+':'+readable.length,origin:{native_id:row.key,source_session:row.key.replace(/^(?:dashboard[:_])+/,''),updated:ts,characters:text.length,truncated:text.length>TEXT_LIMIT,coverage:'authorized user and assistant messages only; no private memory store or tool logs'}};
}
const ARTIFACT_TEXT_KINDS=['markdown','text','json','html','widget','svg'],ARTIFACT_READ_LIMIT=40;
export async function captureNativeSources(api,config={}, {signal,knownItems=[]}={}){
 const cap=captureLimit(config),families=[['artifacts',config.artifacts!==false],['sessions',config.sessions!==false],['memories',config.memories===true]].filter(([,enabled])=>enabled),budgets=Object.fromEntries(families.map(([name],index)=>[name,Math.floor(cap/families.length)+(index<cap%families.length?1:0)])),artifactBudget=budgets.artifacts||0,sessionBudget=budgets.sessions||0;const cursor={artifacts:Number(config.native_cursor?.artifacts)||0,sessions:Number(config.native_cursor?.sessions)||0};const items=[],locations=[],coverage=[];let memory_cursor;
 const opts=()=>({signal:signal||AbortSignal.timeout(25000)});
 if(config.artifacts!==false){try{
  const data=await api.get('/api/artifacts',opts()),catalog=Array.isArray(data)?data:data?.artifacts;if(!Array.isArray(catalog))throw Error('Unexpected artifact catalogue');
  const eligible=catalog.filter(a=>a?.slug&&!a.archived&&!a.deleted&&artifactInFocus(a,config)&&(!a.kind||ARTIFACT_TEXT_KINDS.includes(a.kind)));
  let folders=null,folderError=null;
  if(eligible.some(a=>typeof a.folder_id==='string')){
   try{const value=await api.get('/api/artifact-folders',opts());folders=Array.isArray(value)?value:value?.folders;if(!Array.isArray(folders))throw Error('Invalid library folder catalogue');}
   catch(e){folderError=e;folders=null;}
  }
  const known=new Map(knownItems.filter(i=>i?.kind==='artifact'&&typeof i.key==='string').map(i=>[i.key,i]));
  const changed=eligible.filter(a=>{const prior=known.get('artifact:'+a.slug);return !prior||prior.status==='archived'||String(prior.revision??'')!==String(a.version||'')||a.live_dirty===true||(prior.title&&a.name&&prior.title!==a.name);})
   .sort((x,y)=>String(y.updated_at||'').localeCompare(String(x.updated_at||'')));
  const live=new Set(catalog.filter(a=>a?.slug&&!a.archived&&!a.deleted).map(a=>'artifact:'+a.slug));
  const gone=knownItems.filter(i=>i?.kind==='artifact'&&typeof i.key==='string'&&i.key.startsWith('artifact:')&&i.status!=='archived'&&!live.has(i.key));
  const withdrawn=gone.slice(0,artifactBudget);
  for(const i of withdrawn)items.push({key:i.key,title:i.title||i.key,kind:'artifact',url:i.url||'',text:'',status:'withdrawn'});
  const rows=changed.slice(0,Math.min(ARTIFACT_READ_LIMIT,Math.max(0,artifactBudget-withdrawn.length)));
  const batch={rows,next:0,remaining:changed.length-rows.length,total:eligible.length};let read=0,unsupported=0,errors=0;
  for(const entry of batch.rows){if(signal?.aborted)throw Error('Cancelled');try{const item=artifactItem(await api.get('/api/artifacts/'+encodeURIComponent(entry.slug),opts()),folders);if(item){items.push(item);read++;}else unsupported++;}catch(e){if(signal?.aborted)throw e;errors++;}}
  // Artifacts deleted or archived in Kiro Crew are withdrawn so their topics update.
  const remaining=batch.remaining+gone.length-withdrawn.length;
  cursor.artifacts=batch.next;coverage.push({source:'Artifacts',status:errors||unsupported||remaining?'partial':'ready',read,unsupported,errors,withdrawn:withdrawn.length,remaining,total:batch.total,next_offset:batch.next,detail:'Only new or changed artifacts are read; unchanged ones keep their saved version. '+(remaining?remaining+' artifact changes wait for the next refresh.':'No further version changes are listed.')});
  const readKeys=new Set(items.map(i=>i.key)),locationBudget=Math.max(0,500-items.filter(i=>i.location).length);
  let unresolved=eligible.filter(a=>typeof a.folder_id!=='string').length,pendingLocations=0;
  for(const entry of eligible){
   const key='artifact:'+entry.slug,prior=known.get(key),location=artifactLocation(entry,folders);
   if(location?.lineage===null)unresolved++;
   if(!location||!prior||prior.status==='archived'||String(prior.revision??'')!==String(entry.version||'')||readKeys.has(key)||JSON.stringify(prior.location)===JSON.stringify(location))continue;
   if(locations.length<locationBudget)locations.push({key,revision:String(entry.version||''),location});else pendingLocations++;
  }
  coverage.push({source:'Artifact folders',status:folderError||unresolved||pendingLocations?'partial':'ready',read:locations.length,unresolved,remaining:pendingLocations,
   detail:folderError?'Library folder catalogue is unavailable. Known document content is kept; folder ancestry is not confirmed.':unresolved?'Some library folders could not be resolved. Refresh again after the library change finishes.':'Library positions are checked separately from document versions. Folder moves do not rewrite topic pages.'});
 }catch(e){if(signal?.aborted)throw e;coverage.push(fail('Artifacts',e));}}
 if(config.sessions!==false&&sessionBudget>0){try{
  let offset=cursor.sessions;let data=await api.get('/api/sessions?'+new URLSearchParams({limit:String(sessionBudget),offset:String(offset),user_only:'1',exclude_incognito:'1'}),opts());
  if(!Array.isArray(data?.sessions))throw Error('Unexpected session catalogue');
  if(!data.sessions.length&&offset&&data.total){offset=0;data=await api.get('/api/sessions?'+new URLSearchParams({limit:String(sessionBudget),offset:'0',user_only:'1',exclude_incognito:'1'}),opts());}
  const rows=list(data.sessions).filter(row=>typeof row.key==='string'&&/^[A-Za-z0-9:_-]{1,200}$/.test(row.key)&&!isInternalKnowledgeSession(row.key,config)&&!['temporary','incognito'].includes(row.memory_mode));let read=0,errors=0;
  for(const row of rows){if(signal?.aborted)throw Error('Cancelled');try{const item=sessionItem(row,await api.get('/api/sessions/'+encodeURIComponent(row.key)+'?exclude_incognito=1',opts()));if(item){items.push(item);read++;}}catch(e){if(signal?.aborted)throw e;errors++;}}
  cursor.sessions=data.has_more?offset+data.sessions.length:0;coverage.push({source:'Crew conversations',status:errors?'partial':'ready',read,errors,remaining:Math.max(0,Number(data.total||0)-offset-data.sessions.length),next_offset:cursor.sessions,detail:'The host enforces the authenticated caller’s scope; app-token callers see app-owned conversations only. Temporary and incognito conversations are excluded.'});
 }catch(e){if(signal?.aborted)throw e;coverage.push(fail('Crew conversations',e));}}
 if(config.sessions!==false&&sessionBudget===0)coverage.push({source:'Crew conversations',status:'deferred',read:0,detail:'Increase the per-refresh limit above one to include both source families.'});
 if(config.memories===true){const captured=await captureMemories(api,config,{limit:budgets.memories||0,signal,knownItems});items.push(...captured.items);coverage.push(...captured.coverage);memory_cursor=captured.cursor;}
 return {items:items.slice(0,cap),locations,coverage,cursor,...(memory_cursor?{memory_cursor}:{})};
}
export function clusterTree(clusters=[]){const all=list(clusters).filter(c=>c.status!=='archived'&&!c.navigation_hidden),ids=new Set(all.map(c=>c.id));return all.filter(c=>!c.parent_id||!ids.has(c.parent_id)).map(root=>({...root,children:all.filter(c=>c.parent_id===root.id)}));}
export function visibleLinks(links=[],clusters=[]){const ids=new Set(list(clusters).filter(c=>c.status!=='archived').map(c=>c.id));return list(links).filter(l=>(!l.status||l.status==='active')&&ids.has(l.from_id)&&ids.has(l.to_id)&&l.from_id!==l.to_id&&Number.isFinite(Number(l.score))).map(l=>({...l,score:Math.max(0,Math.min(1,Number(l.score)))})).sort((a,b)=>b.score-a.score);}
export function improvementCounts(report={}){const c=report.counts||{};return ['new','updated','unchanged','archived','clusters','links'].map(key=>({key,value:Math.max(0,Number(c[key])||0)}));}
// Scheduled browser refreshes gather evidence without paying for a model turn on unchanged data.
export function shouldOrganise(state={},capture={}, {manual=false,initial=false}={}){
 if(manual)return true;
 if(Number(capture.counts?.new)>0||Number(capture.counts?.updated)>0)return true;
 const readable=list(state.items).filter(item=>item.status!=='archived'&&(item.text||item.excerpt));
 if(readable.some(item=>item.fingerprint&&item.fingerprint!==item.analyzed_fingerprint))return true;
 return initial&&!list(state.reports).length;
}
export function knowledgeMap(clusters=[],links=[],{width=900,selected='',filter='',threshold=0}={}){
 const w=Math.max(280,Math.min(1180,Number(width)||900));
 let columns=w<560?1:w<900?2:3;const limit=columns===1?4:6;
 let roots=clusterTree(clusters);const total=roots.length;
 const selectedRoot=roots.find(root=>root.id===selected||root.children.some(child=>child.id===selected));
 if(filter){const q=filter.toLowerCase();roots=roots.filter(root=>[root.title,root.summary,...root.children.map(child=>child.title)].some(text=>String(text||'').toLowerCase().includes(q)));}
 if(selectedRoot&&roots.indexOf(selectedRoot)>=limit)roots=[selectedRoot,...roots.filter(root=>root!==selectedRoot)];
 const matched=roots.length;roots=roots.slice(0,limit);columns=Math.min(columns,roots.length||1);
 const groupWidth=w/columns,groupHeight=206,nodes=[],groups=[],hierarchy=[];
 for(const [index,root] of roots.entries()){
  const gx=(index%columns)*groupWidth,gy=Math.floor(index/columns)*groupHeight,cx=gx+groupWidth/2;
  const children=[...root.children].sort((a,b)=>Number(b.id===selected)-Number(a.id===selected)).slice(0,3);
  const parent={...root,x:cx,y:gy+48,width:Math.min(182,groupWidth-42),height:52,depth:0};nodes.push(parent);
  groups.push({id:root.id,x:gx+7,y:gy+8,width:groupWidth-14,height:groupHeight-16});
  for(const [n,child] of children.entries()){
   const usable=groupWidth-26,cell=usable/Math.max(1,children.length);
   const node={...child,x:gx+13+cell*(n+.5),y:gy+145,width:Math.min(122,cell-8),height:48,depth:1};nodes.push(node);hierarchy.push({from:parent,to:node});
  }
 }
 const byId=new Map(nodes.map(node=>[node.id,node]));
 const edges=visibleLinks(links,clusters).filter(link=>link.score>=threshold&&byId.has(link.from_id)&&byId.has(link.to_id)).slice(0,24).map(link=>({...link,from:byId.get(link.from_id),to:byId.get(link.to_id)}));
 const allChildren=roots.reduce((sum,root)=>sum+root.children.length,0),shownChildren=nodes.filter(node=>node.depth===1).length;
 return {width:w,height:Math.max(220,Math.ceil(roots.length/columns)*groupHeight+10),nodes,groups,hierarchy,edges,total,matched,shownRoots:roots.length,omittedChildren:allChildren-shownChildren};
}
export function sourceProvenance(item={}){
 const origin=item.origin||{},registry=origin.registry||{};
 const app=origin.app||origin.source_app||registry.app_id||registry.app;
 return {app:typeof app==='string'&&/^[A-Za-z0-9_-]{1,100}$/.test(app)?app:null,registry_id:origin.registry_id||registry.job_id||registry.jobId||registry.id||null,version:item.revision||origin.artifact_version||registry.version||registry.revision||null,snapshots:Number(item.version_count)||0};
}
export function displayAnswer(text,citations=[]){
 const numbers=new Map(list(citations).map((c,index)=>[typeof c==='string'?c:c.id,String(index+1)]));
 return String(text||'').replace(/\bbi_[0-9a-f]{24}\b/g,id=>numbers.get(id)||id);
}
