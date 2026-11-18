// A resumable, bounded sweep through the page's existing authorized SDK.
// Cursors retain source identities and offsets, never tokens or source bodies.
import {artifactItem,artifactInFocus,sessionItem,isInternalKnowledgeSession} from './brain_sources.mjs';
import {memoryItem} from './memory_sources.mjs';
const BATCH=24,MANIFEST_BYTES=750000;
const PHASES=new Set(['artifacts_catalog','artifacts','sessions_catalog','sessions','memories_catalog','memories','done']);
const clone=value=>JSON.parse(JSON.stringify(value));
const asciiSize=value=>JSON.stringify(value).replace(/[^\x00-\x7f]/g,'xxxxxx').length;
const opts=signal=>({signal:signal||AbortSignal.timeout(30000)});
const slugOK=value=>typeof value==='string'&&/^[A-Za-z0-9][A-Za-z0-9._-]{0,299}$/.test(value);
const sessionOK=(row,config)=>typeof row?.key==='string'&&/^[A-Za-z0-9:_-]{1,200}$/.test(row.key)&&!isInternalKnowledgeSession(row.key,config)&&!['temporary','incognito'].includes(row.memory_mode);
const storeOK=row=>typeof row?.name==='string'&&row.name.length>0&&row.name.length<=200&&!/[\u0000-\u001f]/.test(row.name);
const cleanLabel=value=>String(value||'').replace(/[\u0000-\u001f]/g,' ').slice(0,180);
const firstPhase=config=>config.artifacts!==false?'artifacts_catalog':config.sessions!==false?'sessions_catalog':config.memories===true?'memories_catalog':'done';
const afterArtifacts=config=>config.sessions!==false?'sessions_catalog':config.memories===true?'memories_catalog':'done';
const afterSessions=config=>config.memories===true?'memories_catalog':'done';
function gap(cursor,text){if(!cursor.gaps.includes(text)&&cursor.gaps.length<40)cursor.gaps.push(text);}
function failed(cursor,source,identity){cursor.counts.errors++;gap(cursor,source+' could not be read: '+cleanLabel(identity));}
function appendManifest(cursor,name,value){cursor[name].push(value);if(asciiSize(cursor)>MANIFEST_BYTES){cursor[name].pop();gap(cursor,'The initial source manifest reached its size limit. Additional source identities require a later sweep.');cursor.manifest_limited=true;return false;}return true;}
function newCursor(config){return {version:1,checkpoint:0,phase:firstPhase(config),artifact_slugs:[],artifact_index:0,session_rows:[],session_catalog_offset:0,session_target:null,session_index:0,memory_stores:[],memory_index:0,memory_offset:0,memory_target:null,memory_totals:{},gaps:[],counts:{visited:0,read:0,skipped:0,errors:0},scope:{artifacts:config.artifacts!==false,sessions:config.sessions!==false,memories:config.memories===true}};}
async function readMany(rows,reader,signal){const output=new Array(rows.length);let next=0;const work=async()=>{while(next<rows.length){if(signal?.aborted)throw Object.assign(Error('Source collection stopped'),{name:'AbortError'});const index=next++;try{output[index]={value:await reader(rows[index])};}catch(error){if(signal?.aborted)throw error;output[index]={error};}}};await Promise.all(Array.from({length:Math.min(4,rows.length)},work));return output;}
function result(cursor,items=[]){cursor.checkpoint=(cursor.checkpoint||0)+1;const stage={artifacts_catalog:'Finding artifacts',artifacts:'Collecting artifacts',sessions_catalog:'Finding conversations',sessions:'Collecting conversations',memories_catalog:'Finding saved memories',memories:'Collecting saved memories',done:'Source collection complete'}[cursor.phase];const progress={stage,...cursor.counts,artifacts_total:cursor.artifact_slugs.length,artifacts_visited:cursor.artifact_index,sessions_total:cursor.session_rows.length,sessions_visited:cursor.session_index,memory_stores:cursor.memory_stores.length,memory_stores_visited:cursor.memory_index,memory_rows_visited:Object.values(cursor.memory_totals||{}).reduce((a,b)=>a+Number(b.visited||0),0),memory_total:Object.values(cursor.memory_totals||{}).reduce((a,b)=>a+Number(b.total||0),0)};return {items,cursor,done:cursor.phase==='done',progress,coverage:[{source:'Initial source sweep',status:cursor.phase!=='done'?'partial':cursor.counts.errors||cursor.gaps.length?'partial':'ready',read:cursor.counts.read,visited:cursor.counts.visited,skipped:cursor.counts.skipped,errors:cursor.counts.errors,detail:'Bounded readable source snapshots. Temporary/incognito conversations and automatic knowledge workers are excluded. Source listings can change during collection.',gaps:cursor.gaps}]};}
export function initializationActive(run){return !!run&&['collecting','running','starting','processing','stopping'].includes(run.status);}
export async function initialCaptureStep(api,config,inputCursor=null,{signal}={}){
 const cursor=inputCursor&&Object.keys(inputCursor).length?clone(inputCursor):newCursor(config);
 if(cursor.version!==1||!PHASES.has(cursor.phase)||!Array.isArray(cursor.gaps)||!cursor.counts||asciiSize(cursor)>1000000)throw Error('Initial collection cursor is unavailable or invalid. Resume from its saved checkpoint.');
 if(signal?.aborted)throw Object.assign(Error('Source collection stopped'),{name:'AbortError'});
 const scope=cursor.scope||config,items=[];
 if(cursor.phase==='artifacts_catalog'){
  try{
   const data=await api.get('/api/artifacts',opts(signal)),rows=Array.isArray(data)?data:data?.artifacts;
   if(!Array.isArray(rows))throw Error('Invalid artifact catalogue');
   for(const row of rows){if(!row?.archived&&!row?.deleted&&slugOK(row?.slug)&&artifactInFocus(row,config)&&!cursor.artifact_slugs.includes(row.slug)){if(!appendManifest(cursor,'artifact_slugs',row.slug))break;}}
   cursor.phase=cursor.artifact_slugs.length?'artifacts':afterArtifacts(scope);
  }catch(error){if(signal?.aborted)throw error;failed(cursor,'Artifact catalogue','authorized host');cursor.phase=afterArtifacts(scope);}
 }else if(cursor.phase==='artifacts'){
  const rows=cursor.artifact_slugs.slice(cursor.artifact_index,cursor.artifact_index+BATCH);
  const results=await readMany(rows,async slug=>artifactItem(await api.get('/api/artifacts/'+encodeURIComponent(slug),opts(signal))),signal);
  for(const [index,entry] of results.entries()){cursor.counts.visited++;if(entry.error)failed(cursor,'Artifact',rows[index]);else if(entry.value){items.push(entry.value);cursor.counts.read++;}else{cursor.counts.skipped++;gap(cursor,'Some artifact entries are references or binary media without readable text. They were not semantically read.');}}
  cursor.artifact_index+=rows.length;if(cursor.artifact_index>=cursor.artifact_slugs.length)cursor.phase=afterArtifacts(scope);
 }else if(cursor.phase==='sessions_catalog'){
  try{
   const data=await api.get('/api/sessions?'+new URLSearchParams({limit:'100',offset:String(cursor.session_catalog_offset),user_only:'1',exclude_incognito:'1'}),opts(signal));
   if(!Array.isArray(data?.sessions)||!Number.isInteger(data.total)||data.total<0||typeof data.has_more!=='boolean')throw Error('Invalid conversation catalogue');
   if(cursor.session_target===null)cursor.session_target=data.total;else if(data.total!==cursor.session_target)gap(cursor,'The conversation catalogue changed during collection. Subsequent normal refreshes can capture newer or shifted entries.');
   let limited=false;for(const row of data.sessions){if(sessionOK(row,config)&&!cursor.session_rows.some(saved=>saved.key===row.key)){if(!appendManifest(cursor,'session_rows',{key:row.key,title:cleanLabel(row.title)||'Crew conversation',memory_mode:cleanLabel(row.memory_mode).slice(0,30)})){limited=true;break;}}}
   cursor.session_catalog_offset+=data.sessions.length;
   if(limited||!data.has_more||cursor.session_catalog_offset>=cursor.session_target||!data.sessions.length)cursor.phase=cursor.session_rows.length?'sessions':afterSessions(scope);
  }catch(error){if(signal?.aborted)throw error;failed(cursor,'Conversation catalogue','authorized host');cursor.phase=cursor.session_rows.length?'sessions':afterSessions(scope);}
 }else if(cursor.phase==='sessions'){
  const rows=cursor.session_rows.slice(cursor.session_index,cursor.session_index+BATCH);
  const results=await readMany(rows,async row=>isInternalKnowledgeSession(row.key,config)?null:sessionItem(row,await api.get('/api/sessions/'+encodeURIComponent(row.key)+'?exclude_incognito=1',opts(signal))),signal);
  for(const [index,entry] of results.entries()){cursor.counts.visited++;if(entry.error)failed(cursor,'Conversation',rows[index].key);else if(entry.value){items.push(entry.value);cursor.counts.read++;}else cursor.counts.skipped++;}
  cursor.session_index+=rows.length;if(cursor.session_index>=cursor.session_rows.length)cursor.phase=afterSessions(scope);
 }else if(cursor.phase==='memories_catalog'){
  try{
   const data=await api.get('/api/memory/stores',opts(signal));
   if(!Array.isArray(data?.stores)||!data.stores.length||data.stores.some(row=>!storeOK(row)))throw Error('Invalid memory store catalogue');
   const names=new Set();for(const row of data.stores){if(names.has(row.name))throw Error('Duplicate memory store');names.add(row.name);if(!appendManifest(cursor,'memory_stores',{name:row.name,owner_member:cleanLabel(row.owner_member)}))break;}
   cursor.phase=cursor.memory_stores.length?'memories':'done';gap(cursor,'Saved memories cover facts, guidance and episodes. Separate manual profile/history documents remain outside this source.');
  }catch(error){if(signal?.aborted)throw error;failed(cursor,'Saved memory catalogue','authorized owner access');cursor.phase='done';}
 }else if(cursor.phase==='memories'){
  const store=cursor.memory_stores[cursor.memory_index];
  if(!store){cursor.phase='done';return result(cursor);}
  try{
   const data=await api.get('/api/memory/records?'+new URLSearchParams({store:store.name,kind:'all',limit:String(BATCH),offset:String(cursor.memory_offset)}),opts(signal));
   if(!Array.isArray(data?.entries)||data.entries.length>BATCH||!Number.isInteger(data.total)||data.total<0||typeof data.has_more!=='boolean')throw Error('Invalid saved memory page');
   if(cursor.memory_target===null)cursor.memory_target=data.total;else if(data.total!==cursor.memory_target)gap(cursor,'A saved memory store changed during collection. Daily exact revision checks remain necessary.');
   const prior=Object.hasOwn(cursor.memory_totals,store.name)?cursor.memory_totals[store.name]:{visited:0,total:cursor.memory_target};
   for(const row of data.entries){cursor.counts.visited++;prior.visited++;try{const item=await memoryItem(store,row);if(item.status==='archived'){cursor.counts.skipped++;continue;}items.push(item);cursor.counts.read++;}catch{failed(cursor,'Saved memory',store.name);}}
   cursor.memory_totals=Object.fromEntries([...Object.entries(cursor.memory_totals).filter(([name])=>name!==store.name),[store.name,prior]]);
   cursor.memory_offset+=data.entries.length;
   if(!data.has_more||cursor.memory_offset>=cursor.memory_target||!data.entries.length){cursor.memory_index++;cursor.memory_offset=0;cursor.memory_target=null;}
  }catch(error){if(signal?.aborted)throw error;failed(cursor,'Saved memory store',store.name);cursor.memory_index++;cursor.memory_offset=0;cursor.memory_target=null;}
  if(cursor.memory_index>=cursor.memory_stores.length)cursor.phase='done';
 }
 return result(cursor,items);
}
export function captureBatches(items,maxBytes=700000){const batches=[];let batch=[];for(const item of items){const candidate=[...batch,item];if(batch.length&&new TextEncoder().encode(JSON.stringify(candidate)).length>maxBytes){batches.push(batch);batch=[item];}else batch=candidate;}if(batch.length)batches.push(batch);return batches;}
