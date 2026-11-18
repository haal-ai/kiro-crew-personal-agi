// Explicit selected-reference reads through the supported SDK, never private stores.
const LIMIT=24000;
export function readSourceIds(current,capturedIds){
  const active=new Set((current.materials||[]).filter(source=>!source.withdrawn).map(source=>source.id));
  return [...new Set([...(current.sources||[]).filter(id=>active.has(id)),...capturedIds])];
}
export function readableHTML(value){
  return String(value).replace(/<(script|style|noscript|svg)\b[^>]*>[\s\S]*?<\/\1\s*>/gi,' ').replace(/<!--[\s\S]*?-->/g,' ').replace(/<[^>]*>/g,'\n').replace(/&nbsp;/gi,' ').replace(/&amp;/gi,'&').replace(/&lt;/gi,'<').replace(/&gt;/gi,'>').replace(/&quot;/gi,'"').replace(/&#39;/g,"'").replace(/[ \t]+/g,' ').replace(/\n\s*\n/g,'\n').trim();
}
async function boundedText(response){
  const type=response.headers?.get('content-type')||'';
  if(!/text\/|application\/json/.test(type))throw Error('No readable text companion; binary/media file was not read.');
  if(!response.body?.getReader){const value=await response.text();return {text:value.slice(0,250000),truncated:value.length>250000};}
  const reader=response.body.getReader(),decoder=new TextDecoder();let text='',truncated=false;
  try{while(true){const part=await reader.read();if(part.done)break;text+=decoder.decode(part.value,{stream:true});if(text.length>250000){text=text.slice(0,250000);truncated=true;await reader.cancel();break;}}}finally{reader.releaseLock();}
  return {text,truncated};
}
export async function readTopicReference(api,ref){
  const opts={signal:AbortSignal.timeout(20000)},url=new URL(ref.url,'https://crew.invalid');let text='',payload={},truncated=false;
  if(url.origin!=='https://crew.invalid')throw Error('Web references need a separate explicit research/read step.');
  if(url.pathname==='/chat'){
    const key=url.searchParams.get('sid');if(!/^[A-Za-z0-9_-]{1,200}$/.test(key||''))throw Error('Unsupported conversation link.');
    const result=await api.get('/api/sessions/search?'+new URLSearchParams({q:ref.title,limit:'20'}),opts);
    const match=result.sessions?.find(s=>s.key?.replace(/^dashboard[:_]/,'')===key);
    if(!match||['temporary','incognito'].includes(match.memory_mode))throw Error('Persistent authorized conversation is unavailable.');
    const history=await api.get('/api/sessions/'+encodeURIComponent(match.key),opts);
    if(!Array.isArray(history))throw Error('Historical conversation response is unavailable.');
    const messages=history.filter(m=>['user','assistant'].includes(m.role)&&typeof m.content==='string');
    text=messages.map(m=>'['+m.role+']\n'+m.content).join('\n\n');truncated=text.length>LIMIT;
    payload={kind:'conversation_excerpt',origin_session:key,native_id:match.key,source_timestamp:messages.at(-1)?.ts||null};
  }else if(/^\/artifacts\/[A-Za-z0-9_-]+$/.test(url.pathname)){
    const slug=url.pathname.split('/').at(-1),item=await api.get('/api/artifacts/'+encodeURIComponent(slug),opts);
    if(!['markdown','text','json','svg','html','widget'].includes(item.kind)||typeof item.content!=='string')throw Error('Readable slides, notes or a transcript are needed.');
    text=['html','widget','svg'].includes(item.kind)?readableHTML(item.content):item.content;
    payload={kind:'artifact',slug,native_id:slug,artifact_version:item.version,media_type:item.kind,source_timestamp:item.updated_at||null};
  }else if(url.pathname==='/presentation-forge'&&ref.key?.startsWith('presentation-forge:')){
    const id=ref.key.slice('presentation-forge:'.length);if(!/^[A-Za-z0-9_-]+$/.test(id))throw Error('Invalid output identity.');
    const state=await api.get('/api/apps/presentation-forge/state',opts),job=state.jobs?.find(j=>j.jobId===id);
    const file=job?.outputs?.map(o=>o.file).find(f=>/^(deck\.html|sources\.md|script\.retime\.txt)$/.test(f));
    if(!file)throw Error('No readable deck or notes companion is exposed.');
    const path='/api/apps/presentation-forge/output/'+encodeURIComponent(id)+'/'+encodeURIComponent(file);
    const value=await boundedText(await api.raw(path,{...opts,method:'GET'}));text=file.endsWith('.html')?readableHTML(value.text):value.text;truncated=value.truncated;
    payload={kind:'application_excerpt',native_id:id+':'+file,url:path,source_timestamp:job.updatedAt||job.createdAt||null};
  }else throw Error('This reference needs a readable source linked through Connections.');
  truncated=truncated||text.length>LIMIT;text=text.slice(0,LIMIT).trim();if(!text)throw Error('No readable evidence was returned.');
  const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(ref.key));
  const key='topic-read:'+Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,'0')).join('');
  return {key,title:ref.title,text,url:ref.url,...payload,native_source_uri:ref.key,evidence_level:truncated?'bounded_text_excerpt_partial_not_full_document':'selected_text_snapshot_not_independently_verified',coverage:{characters:text.length,truncated}};
}
