import React,{useState,useEffect,useRef} from 'react';
import {REPOSITORY_EXCLUSIONS,loadRepositoryCollections,previewRepositorySource,repositorySourceStatus,controlRepositorySource,selectRepositoryDocumentationRoot,repositoryRegistry,repositoryRegistrySelection,repositoryCollectionKey,searchRepositoryMaterials,readRepositoryExcerpt} from './repository_sources.mjs';
import {literalMatchParts,repositoryMatchExplanation,readableRepositoryText,repositoryPreview} from './repository_search.mjs';
const h=React.createElement;
export default function RepositorySourcesPanel({api,report=()=>{},collections=[],onCollections=()=>{},selectedIds=[],query:externalQuery,onQueryChange,restoreQuery=false,scopeControls=null,includeSharedKnowledge=false}){
  const [name,setName]=useState(''),[root,setRoot]=useState(''),[documents,setDocuments]=useState(''),[preview,setPreview]=useState(null),[tracked,setTracked]=useState(null),[rows,setRows]=useState([]),[progress,setProgress]=useState({}),[localQuery,setLocalQuery]=useState(''),[results,setResults]=useState([]),[reading,setReading]=useState(null),[busy,setBusy]=useState(false),[consent,setConsent]=useState(false),[searching,setSearching]=useState(false),[searchError,setSearchError]=useState(''),[searchedQuery,setSearchedQuery]=useState(null);
  const query=externalQuery??localQuery,setQuery=value=>{setLocalQuery(value);onQueryChange?.(value);};
  const restored=useRef(false),searchGeneration=useRef(0);
  const selected=collections.filter(c=>selectedIds.includes(repositoryCollectionKey(c))),detected=selectRepositoryDocumentationRoot(root),selection={...detected,documentsRoot:documents||detected.documentsRoot};
  async function refresh(){const r=await loadRepositoryCollections(api);setRows(r.rows);onCollections(r.collections);if(r.metadataError)report('Repository registry unavailable: '+r.metadataError);return r;}
  useEffect(()=>{refresh().catch(e=>report(e.message));},[]);
  const act=fn=>async()=>{setBusy(true);try{await fn();}catch(e){report(e.message||String(e));}finally{setBusy(false);}};
  const button=(label,fn,disabled=false)=>h('button',{type:'button',disabled:busy||disabled,onClick:act(fn)},label);
  function invalidate(){setTracked(null);setPreview(null);setConsent(false);}
  async function register(){await repositoryRegistry(api,'add',{name,...repositoryRegistrySelection(selection.root,selection.documentsRoot),native_source_id:rows.find(r=>r.uri===selection.documentsRoot)?.id||''});await refresh();report('Repository registered. Originals are available through direct keyword search; no import or enrichment started.');}
  async function nativePreview(c){setConsent(false);const existing=rows.find(r=>r.uri===c.documentsRoot);if(existing){setPreview({id:existing.id,status:existing.sync_status,existing:true});report('Existing native source reused. No enrichment started; a fresh estimate is not supplied by its status endpoint.');return;}const p=await previewRepositorySource(api,{name:c.name,documentsRoot:c.documentsRoot});setPreview(p);await repositoryRegistry(api,'update',{id:c.id,native_source_id:p.id});await refresh();}
  async function search(event){event?.preventDefault();if(searching||!query.trim()||!selected.length||selected.length>5)return;const submitted=query.trim(),generation=++searchGeneration.current;setSearching(true);setSearchError('');setSearchedQuery(submitted);setResults([]);try{const rows=await searchRepositoryMaterials(api,submitted,selected,{includeSharedKnowledge});if(generation===searchGeneration.current)setResults(rows);}catch(e){if(generation===searchGeneration.current)setSearchError(e.message||String(e));}finally{if(generation===searchGeneration.current)setSearching(false);}}
  useEffect(()=>{searchGeneration.current++;setResults([]);setReading(null);setSearchedQuery(null);setSearching(false);},[includeSharedKnowledge,selected.map(repositoryCollectionKey).join('|')]);
  useEffect(()=>{if(!restoreQuery||restored.current||!query.trim()||!selected.length)return;restored.current=true;report('Restored repository query: loading selected original sources (read-only).');search();},[restoreQuery,query,selected.map(repositoryCollectionKey).join('|')]);
  const highlight=text=>literalMatchParts(text,searchedQuery).map((p,i)=>p.match?h('mark',{key:i},p.text):p.text);
  function renderItem(item){return h('article',{key:item.id,className:'ph-card','aria-label':item.title,style:{maxWidth:'74ch',padding:20,marginBlock:16,lineHeight:1.65,overflowWrap:'anywhere'}},
    h('h3',{style:{fontSize:'1.15rem',lineHeight:1.4,margin:'0 0 10px'}},highlight(readableRepositoryText(item.title))),
    h('p',{style:{margin:'0 0 12px',color:'var(--text-secondary)'}},repositoryMatchExplanation(item,searchedQuery)),
    h('p',{'data-repository-preview':true,style:{display:'-webkit-box',WebkitLineClamp:3,WebkitBoxOrient:'vertical',overflow:'hidden',margin:'0 0 14px',lineHeight:1.7}},highlight(repositoryPreview(item.snippet,searchedQuery))),
    h('details',{style:{marginBlock:12}},h('summary',{},'Read more of this excerpt'),h('p',{style:{whiteSpace:'pre-wrap',lineHeight:1.75,marginBlock:14}},highlight(readableRepositoryText(item.snippet))),h('details',{},h('summary',{},'Exact source text (formatting retained)'),h('pre',{style:{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}},item.snippet))),
    item.sourceType==='repository_excerpt'&&h('div',{style:{marginBlock:14}},button('Read original excerpt: '+item.title,async()=>setReading(await readRepositoryExcerpt(api,item)))),
    h('details',{style:{marginBlock:12}},h('summary',{},'Source details and citation'),
      h('p',{},item.repository.relativePath||'Native local path not supplied'),
      h('p',{},item.sourceType==='repository_excerpt'?'Repository excerpt · direct keyword search · not indexed or semantically verified':'Existing Crew Knowledge excerpt'),
      item.repository.gitAnchor&&h('p',{},h('a',{href:item.repository.gitAnchor,target:'_blank',rel:'noreferrer'},item.revision?.workingTreeModified?'Git HEAD baseline (current file has local changes)':'Git HEAD baseline (indexed revision unverified)')),
      ...item.repository.publishedUrls.map(url=>h('p',{key:url},h('a',{href:url,target:'_blank',rel:'noreferrer'},'Recorded Confluence copy · same evidence chain'))),
      h('p',{},'Tags from frontmatter: '+(item.repository.tags?.join(', ')||'none recorded')),h('p',{},'Explicit links are syntax observations, not inferred relationships.'),...(item.repository.explicitLinks||[]).map((l,i)=>h('p',{key:i},l.label+' → '+l.target)),
      h('p',{},'SHA-256: '+(item.revision?.sourceHash||item.revision?.contentHash||'not supplied')),h('p',{},'Excerpt: '+(item.locator?.start??'?')+'–'+(item.locator?.end??'?')+' · Git HEAD '+(item.revision?.gitRevision||item.repository.observedGitRevision||'unknown')),h('p',{},'Private source; external use not authorized. Conclusions remain proposals.')));}
  return h('section',{className:'ph-card'},h('h2',{},'Knowledge repositories'),h('p',{},'Find a phrase in your selected repository documents.'),
    h('form',{'aria-label':'Search repository originals',onSubmit:search,style:{marginBlock:12}},
      h('label',{htmlFor:'repository-original-query',style:{display:'block',fontWeight:600}},'Search repository originals'),
      h('div',{style:{display:'flex',flexWrap:'wrap',gap:8,alignItems:'center',marginBlock:8}},h('input',{id:'repository-original-query','aria-label':'Repository search',value:query,maxLength:300,placeholder:'For example: Agent Commander',style:{flex:'1 1 180px',minWidth:0,width:'100%'},onChange:e=>setQuery(e.target.value)}),h('button',{type:'submit',disabled:searching||!query.trim()||!selected.length||selected.length>5},searching?'Searching…':'Search selected repositories')),
      h('small',{},'Selected scope: '+(selected.map(c=>c.name).join(', ')||'Choose a repository below')+' · up to five repositories.'),
      searching&&h('p',{role:'status'},'Searching selected repositories…'),searchError&&h('p',{role:'alert'},searchError),
      !searching&&searchedQuery!==null&&!searchError&&results.length>0&&results.every(r=>r.status==='ready'&&!r.items.length)&&h('p',{role:'status'},'No literal matches found in the selected repositories. Try a different phrase.')),
    scopeControls&&h('details',{},h('summary',{},'Choose repositories and search scope'),scopeControls),
    h('details',{},h('summary',{},'How this search works'),h('p',{},'Search reads original tracked documents in selected repositories using literal matches. It makes no model calls or imports. Titles, tags and links are observed metadata; new conclusions require review. Optional enrichment and Dreaming are separate actions.')),
    ...results.map(r=>h('section',{key:'search-results:'+repositoryCollectionKey(r.collection)},h('h3',{},r.collection.name+' · '+r.status+' · '+r.items.length+' excerpts'),h('details',{},h('summary',{},'Coverage'),h('pre',{style:{whiteSpace:'pre-wrap'}},JSON.stringify(r.coverage,null,2))),r.error&&h('p',{role:'alert'},'Search unavailable: '+r.error.code),...r.items.map(renderItem))),
    h('details',{},h('summary',{},'Add a named repository / documentation folder'),
      h('label',{},'Repository name',h('input',{'aria-label':'Repository name',value:name,onChange:e=>setName(e.target.value)})),
      h('label',{},'Repository root',h('input',{'aria-label':'Repository documentation folder',value:root,onChange:e=>{setRoot(e.target.value);setDocuments('');invalidate();}})),
      h('label',{},'Documentation subfolder (absolute path)',h('input',{'aria-label':'Documentation subfolder',value:selection.documentsRoot,onChange:e=>{setDocuments(e.target.value);invalidate();}})),
      detected.autoDetected&&h('p',{},'Verified pages layout detected; selected root '+selection.documentsRoot),
      button('Preview selected tracked documentation',async()=>{const r=await repositoryRegistry(api,'preview',repositoryRegistrySelection(selection.root,selection.documentsRoot));setTracked(r.preview);},!root.trim()),
      tracked&&h('p',{},'Eligible: '+tracked.eligible_count+' · excluded: '+tracked.excluded_count+' · types: '+JSON.stringify(tracked.types)+' · Git HEAD '+tracked.git_revision),
      h('details',{},h('summary',{},'Excluded scope'),h('p',{},REPOSITORY_EXCLUSIONS.join(', '))),button('Register repository — no import',register,!name.trim()||!tracked)),
    h('h3',{},'Registered repositories'),button('Refresh repository catalog',refresh),
    ...collections.map(c=>{const key=repositoryCollectionKey(c),n=rows.find(r=>r.id===c.native_source_id)||c.native,p=progress[key];return h('article',{key,className:'ph-card'},h('strong',{},c.name),h('p',{},c.documentsRoot),
      h('p',{},c.id?'Available from repo · direct original-file search':'Native source present · register repository metadata for direct file search'),
      h('p',{},n?.item_count>0?'Enriched in Crew Knowledge · '+n.item_count+' indexed items · '+n.sync_status:'Enriched in Crew Knowledge: not yet · '+(n?.sync_status||'not requested')),
      h('details',{},h('summary',{},'Optional Crew Knowledge enrichment'),h('p',{},'Optional native extraction, summaries and embeddings use model calls. Originals are searchable without this. Per-sweep budget controls pacing, not total calls.'),
        button('Preview optional enrichment: '+c.name,()=>nativePreview(c),!c.id),
        c.native_source_id&&h(React.Fragment,{},
          button('Inspect indexing status: '+c.name,async()=>{const r=await repositorySourceStatus(api,c.native_source_id);setProgress(x=>({...x,[key]:r}));await refresh();}),
          button('Pause indexing: '+c.name,async()=>{await controlRepositorySource(api,c.native_source_id,'pause');await refresh();}),
          button('Resume / refresh enriched files: '+c.name,async()=>{await controlRepositorySource(api,c.native_source_id,'resume');await refresh();report('Optional native enrichment resumed for selected scope; model calls may be incurred.');},n?.sync_status==='pending_confirmation'),
          h('a',{href:'/knowledge',target:'_blank',rel:'noreferrer'},'Native Knowledge controls')),
        p&&h('p',{},'Files '+p.progress.done+'/'+p.progress.total+' · failed '+p.progress.failed+' · remaining estimated calls '+(p.spend.estimated_llm_calls_remaining??'unknown'))));}),
    preview&&h('section',{className:'ph-card'},h('h3',{},'Optional enrichment preview'),h('p',{},preview.status+' · files '+(preview.file_count??'not supplied')+' · estimated model calls '+(preview.estimated_llm_calls??'not supplied')),h('p',{},'No USD cost inferred. Existing pending sources without a fresh estimate must be reviewed in native controls.'),
      h('label',{},h('input',{type:'checkbox',checked:consent,onChange:e=>setConsent(e.target.checked)}),' I approve this optional enrichment scope and displayed model-call estimate'),
      button('Confirm optional enrichment',async()=>{await controlRepositorySource(api,preview.id,'confirm');setPreview(null);await refresh();report('Optional native enrichment requested. Direct repository reads remain available independently.');},!consent||preview.estimated_llm_calls===undefined)),
    reading&&h('section',{'aria-label':'Original repository excerpt',className:'ph-card'},h('h3',{},'Original repository excerpt'),renderItem(reading),button('Close excerpt',async()=>setReading(null))));
}
