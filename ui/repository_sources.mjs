import {searchKnowledge} from './crew_sources.mjs';
export const REPOSITORY_NAMESPACE='personal-agi-repositories';
export const REPOSITORY_EXCLUSIONS=['.git','**/.git/**','.venv','**/.venv/**','.env','**/.env*','*secret*','*credential*','**/secrets/**','**/generated/**','**/node_modules/**','**/dist/**','**/build/**'];
const options=()=>({signal:AbortSignal.timeout(25000)});
export function repositorySourceRequest({name,documentsRoot}){
  if(typeof name!=='string'||!name.trim()||name.length>200)throw Error('Name this repository (1–200 characters).');
  if(typeof documentsRoot!=='string'||!documentsRoot.startsWith('/')||documentsRoot.startsWith('//')||documentsRoot.split('/').some(p=>p==='..'||/^\.env(?:\.|$)/.test(p)||['.git','.venv','secrets'].includes(p)))throw Error('Select an absolute documentation folder without sensitive path components.');
  return {name:name.trim(),source_type:'local_folder',uri:documentsRoot.replace(/\/$/,''),namespace:REPOSITORY_NAMESPACE,properties:{confine_to_root:true,include_extensions:['.md','.txt'],ignore_patterns:REPOSITORY_EXCLUSIONS,extra_skip_dirs:['.git','.venv','secrets','generated','node_modules','dist','build'],max_files:1000,chunk_budget:2}};
}
export async function listRepositoryNativeSources(api){const rows=await api.get('/api/knowledge/sources',options());if(!Array.isArray(rows))throw Error('Native source catalog response unavailable.');return rows;}
export async function previewRepositorySource(api,selection){return api.post('/api/knowledge/sources',repositorySourceRequest(selection),options());}
export async function repositorySourceStatus(api,nativeSourceId){if(!nativeSourceId)throw Error('Select a registered native source.');const rows=await listRepositoryNativeSources(api);const source=rows.find(r=>r.id===nativeSourceId);if(!source)return {status:'missing',source:null,files:[]};const result=await api.get('/api/knowledge/sources/'+encodeURIComponent(nativeSourceId)+'/files',options());return {status:source.sync_status||'unknown',source,files:result.files||[],progress:{total:result.total,done:result.done,failed:result.failed,skipped:result.skipped},spend:source.spend||{},lastObservedAt:new Date().toISOString(),indexedGitRevision:null};}
export async function controlRepositorySource(api,nativeSourceId,action){if(!nativeSourceId||!['confirm','resume','pause'].includes(action))throw Error('Choose an explicit native source and supported indexing action.');return api.post('/api/knowledge/sources/'+encodeURIComponent(nativeSourceId)+'/'+action,{},options());}
export function nativeRepositoryCollections(rows){return rows.filter(r=>{let p=r.properties||{};try{if(typeof p==='string')p=JSON.parse(p);}catch{return false;}return r.source_type==='local_folder'&&p.namespace===REPOSITORY_NAMESPACE;}).map(r=>({name:r.name,native_source_id:r.id,documentsRoot:r.uri,namespace:REPOSITORY_NAMESPACE,native:r}));}
export function normalizeRepositoryHit(item,collection){
  if(!collection?.native_source_id||item.scope?.sourceId!==collection.native_source_id)throw Error('Repository hit outside selected native source scope.');
  const uri=item.locator?.filePath||item.sourceUrl||item.source_uri||'',root=collection.documentsRoot?.replace(/\/$/,'');let relativePath=null;
  const path=uri.startsWith('file://')?decodeURIComponent(uri.slice(7)):uri;
  if(root&&path.startsWith(root+'/'))relativePath=path.slice(root.length+1);
  else if(path&&!path.startsWith('/')&&!path.includes(':')&&!path.split('/').includes('..'))relativePath=path;
  const prefix=collection.root&&root?.startsWith(collection.root+'/')?root.slice(collection.root.length+1)+'/':'';
  const mapping=(collection.pages||[]).filter(p=>p.relative_file===prefix+relativePath);
  const gitAnchor=collection.gitRemote&&relativePath&&collection.observedRevision?collection.gitRemote.replace(/\.git$/,'')+'/blob/'+encodeURIComponent(collection.observedRevision)+'/'+(prefix+relativePath).split('/').map(encodeURIComponent).join('/'):null;
  const section=item.locator?.sourceLocations?.find(s=>typeof s.section_title==='string'&&s.section_title.trim())?.section_title;
  const frontmatter=/^---\r?\n([\s\S]{0,2000}?)\r?\n---(?:\r?\n|$)/.exec(item.snippet||'');
  const explicitTitle=frontmatter?.[1].match(/^title:\s*(.+?)\s*$/m)?.[1]?.replace(/^(['"])(.*)\1$/,'$2');
  const title=(item.title&&item.title!=='---')?item.title:section||explicitTitle||item.title;
  return {...item,repository:{name:collection.name,nativeSourceId:collection.native_source_id,relativePath,gitAnchor,publishedUrls:[...new Set(mapping.map(m=>m.published_url).filter(Boolean))],observedGitRevision:collection.observedRevision||null,indexedGitRevision:null,evidenceChain:'Repository page and published copy are one evidence chain, not independent corroboration'},nativeTitle:item.title,title,titleOrigin:title===item.title?'native_item':section?'native_section_metadata':'indexed_markdown_frontmatter'};
}
export function selectRepositoryDocumentationRoot(path){const selected=String(path||'').trim().replace(/\/$/,'');return {root:selected,documentsRoot:selected,autoDetected:false};}
export async function repositoryRegistry(api,op='list',fields={}){return api.post('/api/apps/personal-hub/repository_sources',{op,...fields},options());}
export async function loadRepositoryCollections(api){
  const [native,registry]=await Promise.allSettled([listRepositoryNativeSources(api),repositoryRegistry(api)]);
  const rows=native.status==='fulfilled'?native.value:[],collections=nativeRepositoryCollections(rows);let metadataError=null;
  if(registry.status==='fulfilled'){for(const c of registry.value.collections||[]){if(c.hidden)continue;const index=c.native_source_id?collections.findIndex(x=>x.native_source_id===c.native_source_id):-1;const merged={...(collections[index]||{}),...c,root:c.repository_root,documentsRoot:c.repository_root.replace(/\/$/,'')+(c.docroots[0]==='.'?'':'/'+c.docroots[0])};if(index>=0)collections[index]=merged;else collections.push(merged);}}else metadataError=registry.reason.message||String(registry.reason);
  return {rows,collections,metadataError,nativeCatalogError:native.status==='rejected'?native.reason.message:null};
}
export function repositoryCollectionKey(collection){return collection.id||collection.native_source_id;}
export function normalizeRepositoryExcerpt(hit,collection){
  if(!collection.id||hit.collection_id!==collection.id)throw Error('Repository excerpt outside selected collection.');
  if(typeof hit.relative_file!=='string'||hit.relative_file.startsWith('/')||hit.relative_file.split('/').includes('..')||!hit.source_hash||typeof hit.excerpt!=='string')throw Error('Repository excerpt has incomplete provenance.');
  const gitAnchor=collection.gitRemote&&hit.git_revision?collection.gitRemote.replace(/\.git$/,'')+'/blob/'+encodeURIComponent(hit.git_revision)+'/'+hit.relative_file.split('/').map(encodeURIComponent).join('/'):null;
  return {id:hit.evidence_group||collection.id+':'+hit.relative_file,nativeId:hit.relative_file,sourceType:'repository_excerpt',kind:'document',title:hit.title,snippet:hit.excerpt,content:hit.excerpt,version:hit.source_hash,access:'permitted',evidenceLevel:'extracted',url:gitAnchor,private:true,externalUseAuthorized:false,
    match:hit.match&&['title','path','tag','heading','body'].includes(hit.match.kind)?{kind:hit.match.kind,rank:hit.match.rank,query:hit.match.query,text:hit.match.text,start:hit.match.start,end:hit.match.end,line:hit.match.line}:null,
    scope:{authority:'repository_sources',collectionId:collection.id,docroots:collection.docroots},
    revision:{sourceHash:hit.source_hash,excerptHash:hit.excerpt_hash,gitRevision:hit.git_revision,workingTreeModified:hit.working_tree_modified},
    locator:{relativeFile:hit.relative_file,start:hit.excerpt_start,end:hit.excerpt_end},
    repository:{name:collection.name,relativePath:hit.relative_file,repositoryRelativePath:hit.relative_file,gitAnchor,publishedUrls:hit.published_urls||[],evidenceGroup:hit.evidence_group,tags:hit.tags||[],explicitLinks:hit.markdown_links||[],metadataCoverage:hit.metadata_coverage,workingTreeModified:hit.working_tree_modified,retrieval:'literal_git_worktree',indexed:false,semantic:false,evidenceChain:'Original repository page and published copy are one evidence chain'}};
}
export async function searchOriginalRepositories(api,query,collections){
  if(typeof query!=='string'||!query.trim()||query.length>300||/[\r\n]/.test(query))throw Error('Use a literal query of 1–300 characters on one line.');
  if(!Array.isArray(collections)||collections.length>5)throw Error('Select at most five repository collections.');
  return Promise.all(collections.map(async collection=>{if(!collection.id)return {collection,status:'not_registered',items:[],coverage:{direct:'App collection registration required; existing native Knowledge remains separate'}};try{const response=await repositoryRegistry(api,'search',{id:collection.id,query,limit:5});if(!Array.isArray(response.hits)||response.retrieval!=='literal_git_worktree'||response.indexed!==false||response.semantic!==false)throw Error('Invalid direct repository search contract.');return {collection,status:'ready',items:response.hits.map(h=>normalizeRepositoryExcerpt(h,collection)),coverage:response.coverage,retrieval:response.retrieval,indexed:false,semantic:false};}catch(e){return {collection,status:'error',items:[],error:{code:e.message||String(e)},coverage:{direct:'unavailable'}};}}));
}
export async function readRepositoryExcerpt(api,reference,{length=4000}={}){
  if(reference.sourceType!=='repository_excerpt'||!reference.scope?.collectionId||!reference.locator?.relativeFile||!reference.revision?.sourceHash)throw Error('Select a repository excerpt with an exact source hash.');
  const result=await repositoryRegistry(api,'read',{id:reference.scope.collectionId,relative_file:reference.locator.relativeFile,start:reference.locator.start||0,length:Math.max(1,Math.min(8000,length)),expected_hash:reference.revision.sourceHash});
  if(result.indexed!==false||result.semantic!==false||result.item?.source_hash!==reference.revision.sourceHash)throw Error('Original repository changed or read contract is invalid; search again.');
  return normalizeRepositoryExcerpt(result.item,{id:reference.scope.collectionId,name:reference.repository.name,docroots:reference.scope.docroots,gitRemote:reference.repository.gitAnchor?.split('/blob/')[0]});
}
export async function searchRepositoryMaterials(api,query,collections,{includeSharedKnowledge=false}={}){
  const direct=await searchOriginalRepositories(api,query,collections);
  if(!includeSharedKnowledge)return direct.map(r=>({...r,coverage:{originals:r.coverage,enriched:'excluded_from_collection_retrieval'},retrievalScope:'direct_originals_only'}));
  return Promise.all(direct.map(async r=>{const c=r.collection;if(!c.native_source_id||!(c.native?.item_count>0))return {...r,coverage:{originals:r.coverage,enriched:c.native?.sync_status||'not_enriched'}};const [indexed]=await searchRepositorySources(api,query,[c]);const items=[...r.items];for(const item of indexed.items){const prefix=c.documentsRoot?.startsWith(c.root+'/')?c.documentsRoot.slice(c.root.length+1)+'/':'';const relative=prefix+(item.repository.relativePath||'');const original=items.find(x=>x.locator?.relativeFile===relative);if(original)original.nativeKnowledgeReferences=[...(original.nativeKnowledgeReferences||[]),{itemId:item.nativeId,sourceId:c.native_source_id}];else items.push(item);}return {...r,status:r.status==='ready'||indexed.status==='ready'?'ready':r.status,items,coverage:{originals:r.coverage,enriched:{status:indexed.status,count:indexed.items.length,native_source_id:c.native_source_id}}};}));
}
export function repositoryRegistrySelection(root,documentsRoot){
  const base=root.replace(/\/$/,''),path=documentsRoot.replace(/\/$/,'');if(path!==base&&!path.startsWith(base+'/'))throw Error('Documentation folder must remain inside the selected repository.');
  return {repository_root:base,docroots:[path===base?'.':path.slice(base.length+1)]};
}
export function groupPublicationMappings(items){const groups=new Map();for(const item of items||[]){if(!item.relative_file)continue;const key=item.evidence_group||item.native_source_id+':'+item.relative_file;const group=groups.get(key)||{key,relativeFile:item.relative_file,gitRevision:item.git_revision,publishedCopies:[],remoteCurrentVerified:false};group.publishedCopies.push({url:item.published_url||null,space:item.space,pageId:item.page_id,recordedVersion:item.recorded_sync_version});groups.set(key,group);}return [...groups.values()];}
export function repositoryFileChanges(previous,current){if(!previous)return {baseline:true,added:[],missing:[],metadataChanged:[]};const before=new Map(previous.map(f=>[f.file_path,f]));const now=new Map(current.map(f=>[f.file_path,f]));return {baseline:false,added:current.filter(f=>!before.has(f.file_path)).map(f=>f.file_path),missing:previous.filter(f=>!now.has(f.file_path)).map(f=>f.file_path),metadataChanged:current.filter(f=>before.has(f.file_path)&&(before.get(f.file_path).mtime!==f.mtime||before.get(f.file_path).status!==f.status||before.get(f.file_path).item_count!==f.item_count)).map(f=>f.file_path)};}
export async function searchRepositorySources(api,query,collections){
  if(!Array.isArray(collections)||collections.length>5||collections.some(c=>!c.native_source_id))throw Error('Select at most five registered native repository sources.');
  return Promise.all(collections.map(async c=>{const result=await searchKnowledge(api,query,{sourceId:c.native_source_id,...(c.namespace?{namespace:c.namespace}:{}),limit:5});return {collection:c,...result,items:result.items.map(x=>normalizeRepositoryHit(x,c))};}));
}
