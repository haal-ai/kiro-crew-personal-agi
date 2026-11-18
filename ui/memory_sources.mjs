// Retained memory through owner-authorized host APIs only. No host files or credentials.
const KINDS=new Set(['fact','directive','episode']);
const RETIRED=new Set(['superseded','expired','forgotten','deleted','archived','retired']);
const bounded=(value,max=2000)=>typeof value==='string'&&!/[\u0000-\u001f]/.test(value)?value.slice(0,max):'';
const validName=value=>typeof value==='string'&&value.length>0&&value.length<=200&&!/[\u0000-\u001f]/.test(value);
const identity=(kind,id)=>JSON.stringify([kind,id]);
const native=item=>item?.origin?.source_type==='native_memory';
export function sourceSession(record){
 for(const candidate of [record?.metadata?.source_ref,record?.source,record?.derived_from]){
  const value=bounded(candidate,2000).replace(/^conversation:/,'');
  const match=value.match(/^((?:dashboard[:_])?[A-Za-z0-9][A-Za-z0-9:_-]{0,199})#message:\d+(?:\b|$)/);
  if(match)return match[1].replace(/^(?:dashboard[:_])+/,'');
 }
 return '';
}
async function memoryKey(store,kind,id){
 const bytes=new TextEncoder().encode(JSON.stringify([store,kind,id]));
 return 'memory:'+Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(x=>x.toString(16).padStart(2,'0')).join('');
}
export async function memoryItem(store,record,{now=Date.now()}={}){
 if(!validName(store?.name)||!KINDS.has(record?.kind)||typeof record.id!=='string'||!record.id||record.id.length>512||/[\u0000-\u001f]/.test(record.id)||typeof record.revision!=='string'||!/^[0-9a-f]{64}$/.test(record.revision))throw Error('Invalid memory record identity or revision');
 const metadata=record.metadata&&typeof record.metadata==='object'?record.metadata:{};
 const status=bounded(metadata.status,60).toLowerCase();
 const end=Date.parse(metadata.valid_until),start=Date.parse(metadata.valid_from);
 const retired=RETIRED.has(status)||(Number.isFinite(end)&&end<=now)||(Number.isFinite(start)&&start>now);
 if(status&&status!=='active'&&!RETIRED.has(status))throw Error('Memory record has an unsupported status');
 if(typeof record.text!=='string'||record.content_redacted===true)throw Error('Memory text is unavailable');
 const text=record.text.trim();
 if(!retired&&!text)throw Error('Memory has no readable text');
 const owner=bounded(store.owner_member,200),label=owner||'Shared memory';
 const subject=bounded(metadata.subject,100)||bounded(record.key,100)||text.replace(/\s+/g,' ').slice(0,100)||record.kind;
 const sourceRef=bounded(metadata.source_ref),source=bounded(record.source),derived=bounded(record.derived_from);
 return {key:await memoryKey(store.name,record.kind,record.id),kind:'memory',title:(label+' · '+subject).slice(0,290),
  text:retired?'':text.slice(0,24000),status:retired?'archived':'active',revision:record.revision,
  url:'/settings/overview?'+new URLSearchParams({view:'memory',store:store.name}),
  origin:{source_type:'native_memory',memory_store:store.name,memory_kind:record.kind,memory_record_id:record.id,memory_revision:record.revision,owner_member:owner,source_session:sourceSession(record),source_ref:sourceRef,derived_from:derived,memory_derived:!!derived,source_timestamp:bounded(record.updated_at,100),evidence_level:'retained_assertion',memory_conflicts:Math.max(0,Math.min(10000,Number(metadata.pending_conflicts)||0)),lineage:JSON.stringify({source,source_ref:sourceRef,derived_from:derived}),truncated:text.length>24000,coverage:'Saved facts, instructions and episodes; separate manual profile/history documents are not included.'}};
}
function tombstone(item){return {key:item.key,title:item.title,kind:'memory',url:item.url||'',revision:item.revision,origin:item.origin,text:'',status:'archived'};}
function knownRef(item){return {kind:item.origin.memory_kind,id:item.origin.memory_record_id};}
export async function captureMemories(api,config,{limit=12,signal,knownItems=[]}={}){
 const previous=config.memory_cursor||{store_name:'',offset:0,refresh_offset:0,pages:{}};
 const coverage={source:'Session and Mate memories',status:'ready',read:0,updated_checks:0,withdrawn:0,errors:0,detail:'Saved facts, instructions and episodes. Session links are retained where supplied. Manual profile/history documents are outside this source.'};
 if(!Number.isInteger(limit)||limit<1)return {items:[],coverage:[{...coverage,status:'deferred',detail:'Increase the source batch size to include memories alongside other sources.'}],cursor:previous};
 let failureCursor=previous;
 const opts=()=>({signal:signal||AbortSignal.timeout(25000)}),items=new Map();
 try{
  const catalog=await api.get('/api/memory/stores',opts());
  if(!Array.isArray(catalog?.stores)||catalog.stores.length>1000)throw Error('Invalid memory store catalogue');
  const stores=catalog.stores.filter(s=>validName(s?.name));
  if(stores.length!==catalog.stores.length||new Set(stores.map(s=>s.name)).size!==stores.length)throw Error('Invalid memory store identities');
  if(!stores.length)throw Error('Memory catalogue omitted the default store');
  const names=new Set(stores.map(s=>s.name)),known=knownItems.filter(i=>native(i)&&i.status!=='archived');
  // The complete owner catalogue is authoritative for stores no longer declared.
  for(const old of known.filter(i=>!names.has(i.origin.memory_store)).slice(0,limit)){items.set(old.key,tombstone(old));coverage.withdrawn++;}
  const available=stores.slice(0,200),index=Math.max(0,available.findIndex(s=>s.name===previous.store_name)),store=available[index];
  failureCursor={...previous,store_name:available[(index+1)%available.length].name,offset:0,refresh_offset:0};
  const pages=Object.assign(Object.create(null),previous.pages||{}),page=Object.hasOwn(pages,store.name)?pages[store.name]:{offset:previous.store_name===store.name?previous.offset||0:0,refresh_offset:previous.store_name===store.name?previous.refresh_offset||0:0};
  const old=known.filter(i=>i.origin.memory_store===store.name&&KINDS.has(i.origin.memory_kind)&&typeof i.origin.memory_record_id==='string').sort((a,b)=>a.key.localeCompare(b.key));
  const room=Math.max(0,limit-items.size),refreshLimit=old.length&&room>1?Math.min(old.length,Math.floor(room/2)):0,listLimit=room-refreshLimit;
  const deferredChecks=old.length>0&&room===1;
  if(deferredChecks)coverage.detail+=' Exact revision/deletion checks are deferred at this batch size; increase the batch to provide at least two memory slots.';
  let offset=page.offset||0,refreshOffset=page.refresh_offset||0,hasMore=false,total=null;
  const accept=async row=>{
   const item=await memoryItem(store,row);
   if(item.status==='archived'&&!old.some(x=>x.key===item.key))return;
   items.set(item.key,item);
   if(item.status==='archived')coverage.withdrawn++;else coverage.read++;
  };
  if(listLimit){
   let data=await api.get('/api/memory/records?'+new URLSearchParams({store:store.name,kind:'all',limit:String(listLimit),offset:String(offset)}),opts());
   if(!Array.isArray(data?.entries)||!Number.isInteger(data.total)||data.total<0||typeof data.has_more!=='boolean'||data.entries.length>listLimit)throw Error('Invalid retained-memory page');
   if(!data.entries.length&&offset&&data.total){offset=0;data=await api.get('/api/memory/records?'+new URLSearchParams({store:store.name,kind:'all',limit:String(listLimit),offset:'0'}),opts());
    if(!Array.isArray(data?.entries)||!Number.isInteger(data.total)||typeof data.has_more!=='boolean'||data.entries.length>listLimit)throw Error('Invalid retained-memory page');}
   for(const row of data.entries){try{await accept(row);}catch{coverage.errors++;}}
   hasMore=data.has_more;total=data.total;offset=hasMore?offset+data.entries.length:0;
  }
  if(refreshLimit){
   const start=refreshOffset%old.length,selected=old.slice(start,start+refreshLimit),expected=new Map(selected.map(i=>[identity(i.origin.memory_kind,i.origin.memory_record_id),i]));
   try{
    const result=await api.post('/api/memory/records/refresh?'+new URLSearchParams({store:store.name}),{items:selected.map(knownRef)},opts());
    if(!Array.isArray(result?.entries)||!Array.isArray(result?.missing))throw Error('Invalid memory refresh receipt');
    const returned=[...result.entries,...result.missing].map(r=>identity(r.kind,r.id));
    if(returned.length!==expected.size||new Set(returned).size!==returned.length||returned.some(key=>!expected.has(key)))throw Error('Refresh returned foreign or incomplete identities');
    for(const row of result.entries){try{await accept(row);}catch{coverage.errors++;}}
    for(const missing of result.missing){const item=expected.get(identity(missing.kind,missing.id));items.set(item.key,tombstone(item));coverage.withdrawn++;}
    coverage.updated_checks=selected.length;refreshOffset=start+selected.length>=old.length?0:start+selected.length;
   }catch(error){if(signal?.aborted)throw error;coverage.errors++;coverage.detail+=' Exact revision checks could not finish; missing records were not inferred.';}
  }
  coverage.read=[...items.values()].filter(item=>item.status==='active').length;coverage.withdrawn=[...items.values()].filter(item=>item.status==='archived').length;
  pages[store.name]={offset,refresh_offset:refreshOffset};
  const kept=Object.fromEntries(Object.entries(pages).filter(([name])=>available.some(s=>s.name===name)).slice(0,200));
  const next=available[(index+1)%available.length].name;
  Object.assign(coverage,{status:coverage.errors||hasMore||deferredChecks||stores.length>1?'partial':'ready',stores:stores.length,store:store.name,readable_total_in_store:total,more_in_store:hasMore,next_store:next});
  if(stores.length>200){coverage.status='partial';coverage.detail+=' This bounded scan includes the first 200 declared stores.';}
  return {items:[...items.values()].slice(0,limit),coverage:[coverage],cursor:{store_name:next,offset:0,refresh_offset:0,pages:kept}};
 }catch(error){if(signal?.aborted)throw error;const verified=[...items.values()];return {items:verified,coverage:[{...coverage,read:verified.filter(item=>item.status==='active').length,withdrawn:verified.filter(item=>item.status==='archived').length,status:verified.length?'partial':'unavailable',detail:error?.status===403?'Memory access is not approved or this sign-in is not the owner. No new memories were read.':'Retained memories could not be refreshed; absence from a failed page was not treated as deletion.'}],cursor:failureCursor};}
}
