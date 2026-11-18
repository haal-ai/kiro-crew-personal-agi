import {normalizeLibraryNavigation,restoredSubjectId} from './library_navigation.mjs';
import React,{useState,useEffect,useRef} from 'react';
import {useAppApi,useAppInfo} from '@kirocrew/app-sdk';
import {modelIds,nativeLaunch,parseResult} from './native.mjs';
import {runToReview} from './progression.mjs';
import {beginActivity,updateActivity} from './activity_state.mjs';
import {memoryRecallTask,collectMemoryRecall} from './crew_sources.mjs';
import {KnowledgeMap} from './knowledge_map.mjs';
import {discoverSubjectMaterial,linkDiscoveredMaterial} from './subject_discovery.mjs';
import MaintenancePanel from './maintenance_panel.mjs';
import {QUESTION_TEMPLATES,subjectQuestion,collectQuestionContext,questionPrompt} from './question_templates.mjs';
import Feeds from './feeds.mjs';
import ExplorationPanel from './exploration.mjs';
import RepositorySourcesPanel from './repository_sources_panel.mjs';
import {loadRepositoryCollections,repositoryCollectionKey} from './repository_sources.mjs';
import PortableKnowledgePanel from './portable_knowledge_panel.mjs';
import {DraftScopeContext} from './text_capture.mjs';
import CleanupPanel from './cleanup.mjs';
import PriorWorkPanel from './prior_work_panel.mjs';
import TopicBoard from './topic_board.mjs';
import ConnectionAssistant from './connection_assistant.mjs';
import TopicKnowledge from './topic_knowledge.mjs';
import {reviewedKnowledgeContext,consolidationPrinciples} from './knowledge_context.mjs';
import {readTopicReference,readSourceIds} from './read_topic_evidence.mjs';
import TopicEvidenceDiscovery from './topic_evidence_discovery.mjs';
import TopicConnections from './topic_connections.mjs';
import {normalizeRepositoryScope,resolveRepositoryScope,changeRepositoryScope,scopePreferenceSaved} from './repository_scope.mjs';
const h=React.createElement,API='/api/apps/personal-hub/',opts=()=>({signal:AbortSignal.timeout(30000)});
const safeURL=value=>{try{const u=new URL(value,location.origin);return ['http:','https:'].includes(u.protocol)?u.href:null;}catch{return null;}};

export default function LibraryPage({Btn,TextCapture,Markdown,NativePanel,onRoutines}){
  const api=useAppApi(),info=useAppInfo();
  const [state,setState]=useState({subjects:[],sources:[],runs:[],workflows:[]}),[tab,setTab]=useState('Explore'),[active,setActive]=useState('');
  const [inputReady,setInputReady]=useState(false),[libraryLoaded,setLibraryLoaded]=useState(false),[navigationReady,setNavigationReady]=useState(false),[repositoryQuery,setRepositoryQuery]=useState(''),[restoreRepositoryQuery,setRestoreRepositoryQuery]=useState(false);
  const savedNavigation=useRef(null),navigationSaves=useRef(Promise.resolve());
  const [repositoryCollections,setRepositoryCollections]=useState([]),[repositoryPreference,setRepositoryPreference]=useState(null),[scopeSaveStatus,setScopeSaveStatus]=useState('Loading saved repository choices…'),[scopeSaving,setScopeSaving]=useState(false);
  const [maintenanceIntent,setMaintenanceIntent]=useState(null);
  const [browseLibrary,setBrowseLibrary]=useState(false);
  const [connectionRequest,setConnectionRequest]=useState(null);
  const [topicFilter,setTopicFilter]=useState('');
  const [readResults,setReadResults]=useState({});
  const [topicView,setTopicView]=useState('time');
  const [includeSharedKnowledge,setIncludeSharedKnowledge]=useState(true),[includeNativeArtifacts,setIncludeNativeArtifacts]=useState(true);
  const [includeAppSessions,setIncludeAppSessions]=useState(true),[includePresentationForge,setIncludePresentationForge]=useState(true);
  useEffect(()=>{let live=true;loadRepositoryCollections(api).then(r=>{if(live)setRepositoryCollections(r.collections);}).catch(()=>{});return()=>{live=false;};},[]);
  const scopeView=resolveRepositoryScope(repositoryCollections,repositoryPreference),repositoryScope=scopeView.selectedIds;
  const selectedRepositories=(inputReady?repositoryCollections:[]).filter(c=>repositoryScope.includes(repositoryCollectionKey(c)));
  function openMaintenance(intent){setMaintenanceIntent(intent);setTab('Maintenance');}
  async function selectRepository(id,checked){const next=changeRepositoryScope(repositoryCollections,repositoryPreference,id,checked);setRepositoryPreference(next);setScopeSaveStatus('Saving repository choices…');setScopeSaving(true);try{const r=await api.post(API+'library_input',{query,job,note,repository_scope:next},opts());if(!scopePreferenceSaved(next,r))throw Error('This installed backend cannot save repository choices yet. Choices apply to this view only.');setScopeSaveStatus('Repository choices saved for your account, including opt-outs.');}catch(e){setScopeSaveStatus(e.message);}finally{setScopeSaving(false);}}
  const [query,setQuery]=useState(''),[title,setTitle]=useState(''),[purpose,setPurpose]=useState(''),[job,setJob]=useState('');
  const [artifacts,setArtifacts]=useState([]),[cards,setCards]=useState([]),[versions,setVersions]=useState({}),[models,setModels]=useState([]),[model,setModel]=useState('');
  const [message,setMessage]=useState('Loading your linked library…'),[busy,setBusy]=useState(false),[slot,setSlot]=useState(''),[memorySlot,setMemorySlot]=useState('');
  const [memoryTask,setMemoryTask]=useState(null);
  const [discovery,setDiscovery]=useState(null),[selectedCandidates,setSelectedCandidates]=useState([]),[showNew,setShowNew]=useState(false),[showRelate,setShowRelate]=useState(false),[allowWeb,setAllowWeb]=useState(false);
  useEffect(()=>{if(showNew)document.querySelector('[aria-label="Topic name"]')?.focus();},[showNew]);
  const [questionSubject,setQuestionSubject]=useState(''),[dailyQuestion,setDailyQuestion]=useState(''),[questionSlot,setQuestionSlot]=useState(''),[useMemory,setUseMemory]=useState(false);
  const [method,setMethod]=useState('briefing'),[runId,setRunId]=useState(''),[chosen,setChosen]=useState([]),[exported,setExported]=useState(null);
  const [related,setRelated]=useState(''),[reason,setReason]=useState(''),[note,setNote]=useState(''),[date,setDate]=useState('');
  const controller=useRef(null),ready=useRef(false);
  const subject=state.subjects.find(s=>s.id===active),run=state.runs.find(r=>r.id===runId);
  async function load(){const s=await api.get(API+'library',opts());setState(s);setLibraryLoaded(true);setActive(a=>s.subjects.some(x=>x.id===a)?a:s.subjects[0]?.id||'');if(!s.subjects.length)setShowNew(true);return s;}
  async function act(fn){setBusy(true);try{await fn();}catch(e){setMessage(e.message||String(e));}finally{setBusy(false);}}
  useEffect(()=>{let live=true;Promise.all([load(),api.get('/api/models',opts())]).then(([,m])=>{if(live){const ids=modelIds(m);setModels(ids);setModel(ids.find(x=>x!=='auto')||'');setMessage('Select a subject or create one, then link only the material you want to use.');ready.current=true;}}).catch(e=>setMessage(e.message));return()=>{live=false;controller.current?.abort();};},[]);
  useEffect(()=>{api.get(API+'library_input',opts()).then(d=>{savedNavigation.current=normalizeLibraryNavigation(d.ui_navigation);setRepositoryQuery(savedNavigation.current?.repository_query||'');setRestoreRepositoryQuery(savedNavigation.current?.section==='Connect'&&!!savedNavigation.current?.repository_query);setQuery(d.query||'');setJob(d.job||'');setNote(d.note||'');const pref=normalizeRepositoryScope(d.repository_scope);setRepositoryPreference(pref);setScopeSaveStatus(pref?'Saved account repository choices restored.':'Default: up to five registered repositories. Uncheck any you do not want used.');setInputReady(true);}).catch(e=>{setScopeSaveStatus('Saved choices unavailable; repository discovery is paused until preferences load.');setMessage(e.message);});},[]);
  useEffect(()=>{if(!inputReady)return;const t=setTimeout(()=>api.post(API+'library_input',{query,job,note},opts()).catch(e=>setMessage('Input autosave failed: '+e.message)),600);return()=>clearTimeout(t);},[query,job,note,inputReady]);
  useEffect(()=>{if(!inputReady||!libraryLoaded||navigationReady)return;const saved=savedNavigation.current;if(saved){setTab(saved.section);setActive(restoredSubjectId(saved,state.subjects));setMessage('Saved view restored. Only repository read-only search may reload; no actions are replayed.');}setNavigationReady(true);},[inputReady,libraryLoaded,navigationReady]);
  useEffect(()=>{if(!navigationReady)return;let live=true;const navigation=normalizeLibraryNavigation({version:1,section:tab,subject_id:active,repository_query:repositoryQuery});navigationSaves.current=navigationSaves.current.catch(()=>{}).then(()=>api.post(API+'library_input',{ui_navigation:navigation},opts())).then(r=>{if(live&&JSON.stringify(normalizeLibraryNavigation(r.ui_navigation))!==JSON.stringify(navigation))setMessage('This installed backend cannot save navigation yet; this view is not confirmed saved.');}).catch(e=>{if(live)setMessage('Navigation save failed: '+e.message);});return()=>{live=false;};},[tab,active,repositoryQuery,navigationReady]);
  async function saveSubject(extra={}){const s=await api.post(API+'subject',{...(subject||{}),title:subject?.title||title,purpose:subject?.purpose||purpose,...extra},opts());await load();setActive(s.id);return s;}
  async function checkReadEvidence(topic){
    for(const source of topic?.materials||[]){
      if(source.withdrawn||!['conversation_excerpt','application_excerpt'].includes(source.kind))continue;
      const snapshot=source.versions.at(-1),ref=topic.references?.find(r=>r.key===snapshot.native_source_uri);
      try{if(!ref)throw Error('Original connection missing.');const current=await readTopicReference(api,ref);if(current.text!==snapshot.text)throw Error('Original text changed.');}
      catch(e){await api.post(API+'withdraw',{id:source.id},opts());await load();throw Error(source.title+': '+e.message+' Read connected sources again before using this evidence.');}
    }
  }
  async function checkNativeAccess(selected=subject){for(const s of selected?.materials||[]){if(s.withdrawn)continue;const v=s.versions.at(-1);try{if(s.kind==='artifact')await api.get('/api/artifacts/'+encodeURIComponent(v.slug)+'/versions/'+v.artifact_version,opts());if(s.kind==='knowledge_excerpt'){const r=await api.get('/api/knowledge/items/'+encodeURIComponent(v.native_id),opts());if(r.status&&r.status!=='active')throw Object.assign(Error('Withdrawn native item'),{status:410});}}catch(e){if([403,404,410].includes(e.status)){await api.post(API+'withdraw',{id:s.id},opts());await load();throw Error('A selected native source is now unavailable. Its link and derived outputs were invalidated.');}throw e;}}}
  async function linkSource(data){if(!subject)throw Error('Create or choose a subject first.');const s=await api.post(API+'capture',data,opts());await saveSubject({sources:[...new Set([...subject.sources,s.id])]});setMessage('Selected material linked. Original unchanged; this is a cited snapshot, not a verified conclusion.');return s;}
  async function discoverArtifacts(){const r=await api.get('/api/artifacts?q='+encodeURIComponent(query),opts());setArtifacts(Array.isArray(r)?r:r.artifacts||[]);setMessage('Artifact discovery only. Choose an exact version to link; nothing was ingested.');}
  async function artifact(a){const v=Number(versions[a.slug]||a.version);if(!Number.isInteger(v)||v<1)throw Error('Select an exact version.');const r=await api.get('/api/artifacts/'+encodeURIComponent(a.slug)+'/versions/'+v,opts());
    if(!['markdown','text','json','svg'].includes(r.kind))throw Error('This material needs readable notes, slides or a transcript. A video/deck reference alone is not understanding; link a plaintext companion instead.');
    if(!r.content?.trim())throw Error('No text supplied by the host. A transcript or notes are needed.');
    return linkSource({key:'artifact:'+a.slug,title:r.name,subject:subject.title,kind:'artifact',text:r.content,slug:a.slug,artifact_version:v,url:'/artifacts/'+a.slug,origin_session:r.session_key||r.session_id||null,source_timestamp:r.updated_at,evidence_level:'text_extracted',native_id:a.slug});}
  async function discoverKnowledge(){const r=await api.get('/api/knowledge/search-for-context?q='+encodeURIComponent(query)+'&limit=5',opts());setCards(r.results||[]);setMessage('Native Knowledge returned bounded excerpts, not full-document understanding. Link only the relevant cards.');}
  async function discoverFor(id){if(!inputReady)throw Error('Wait for saved repository choices before discovery.');const s=state.subjects.find(s=>s.id===id);if(!s)throw Error('Select an existing subject.');setActive(id);setTab('Connect');setSelectedCandidates([]);setDiscovery({subjectId:id,pending:true,candidates:[],coverage:[]});const result=await discoverSubjectMaterial(api,s,{collections:selectedRepositories,includeSharedKnowledge,includeNativeArtifacts});setDiscovery(result);setMessage('Discovery finished with explicit coverage. External native sources are included only when selected. Suggestions are not linked yet.');}
  async function createAndDiscover(){if(!inputReady)throw Error('Wait for saved repository choices before discovery.');const name=title.trim(),s=await api.post(API+'subject',{title:name,purpose,sources:[]},opts());await load();setActive(s.id);setTitle('');setQuery(name);setShowNew(false);setTab('Connect');setSelectedCandidates([]);setDiscovery({subjectId:s.id,pending:true,candidates:[],coverage:[]});const result=await discoverSubjectMaterial(api,s,{collections:selectedRepositories,includeSharedKnowledge,includeNativeArtifacts});setDiscovery(result);setMessage('Subject created; scoped discovery finished. Shared Knowledge is excluded unless explicitly selected. Nothing linked or adopted automatically.');}
  async function createTopic(){
    if(!title.trim())throw Error('Give the topic a name.');
    const saved=await api.post(API+'subject',{title:title.trim(),purpose,sources:[]},opts());await load();setActive(saved.id);setTitle('');setPurpose('');setShowNew(false);setTab('Connect');setConnectionRequest({subjectId:saved.id,mode:'discover',nonce:Date.now(),start:true});setMessage('Topic created. Exploring its aspects; connections remain proposals.');
  }
  function topicAction(id,action){setActive(id);setExported(null);setQuestionSubject(state.subjects.find(s=>s.id===id)?.title||'');setTab(action==='refresh'?'Connect':action);if(action==='Connect'||action==='refresh')setConnectionRequest({subjectId:id,mode:action==='refresh'?'refresh':'discover',nonce:Date.now(),start:action==='refresh'});}
  async function connectProposal(candidate){
    const latest=await api.get(API+'library',opts()),current=latest.subjects.find(s=>s.id===candidate.subjectId);if(!current)throw Error('Choose the topic again.');
    if(candidate.sourceType==='saved_source'){
      const id=candidate.id.slice('source:'.length);await api.post(API+'subject',{...current,sources:[...new Set([...current.sources,id])]},opts());
    }else if(['knowledge','repository_excerpt'].includes(candidate.sourceType))await linkDiscoveredMaterial(api,current.id,candidate);
    else if(candidate.sourceType==='artifact'){
      const item=await api.get('/api/artifacts/'+encodeURIComponent(candidate.nativeId),opts());
      if(['markdown','text','json','svg'].includes(item.kind))await linkDiscoveredMaterial(api,current.id,candidate);
      else await api.post(API+'topic_reference',{id:current.id,reference:candidate},opts());
    }else{
      if(!candidate.url)throw Error('Open this item and link a readable source in the detailed controls.');
      await api.post(API+'topic_reference',{id:current.id,reference:candidate},opts());
    }
    await load();setMessage('Connection saved. Unread references remain separate from readable evidence.');
  }
  async function linkSelected(){if(!subject||discovery?.subjectId!==subject.id)throw Error('Discover material for this subject first.');for(const candidate of discovery.candidates.filter(c=>selectedCandidates.includes(c.key)))await linkDiscoveredMaterial(api,subject.id,candidate);setSelectedCandidates([]);await load();setMessage('Selected suggestions linked as source snapshots. They are not verified conclusions. Choose Understand, Ask or Reuse next.');}
  async function reviewMap(request){if(request.kind!=='relation'){if(request.kind==='run'){setRunId(request.id);setTab('Reuse');setSlot(request.record.outputs?.at(-1)?.slot||'');throw Error('Review this output in its existing workflow; no decision saved here.');}throw Error('This suggestion has no adoption endpoint. Inspect its cited evidence; no decision was saved.');}const action={adopt:'accept',dismiss:'dismiss',later:'later'}[request.action];if(!action)throw Error('Unsupported review action');await api.post(API+'relation_review',{id:request.id,action,rationale:'Explicit user '+action+' after reviewing the map reason and source evidence'},opts());await load();setMessage('Relationship review persisted: '+action+'. Original sources unchanged.');}
  async function nativeTask(prompt){const key='personal-hub-research-'+Date.now();setSlot(key);await nativeLaunch(api,key,prompt,model,{memory_mode:'temporary'});setMessage('Native task requested. Inspect actual tools, sources and capability gaps; generated conclusions remain proposed.');}
  async function knowledge(c){return linkSource({key:'knowledge:'+c.id,title:c.title,subject:subject.title,kind:'knowledge_excerpt',text:c.content,native_id:c.id,url:'/api/knowledge/items/'+encodeURIComponent(c.id),native_source_uri:c.source_uri,evidence_level:'text_extracted_excerpt',source_timestamp:null});}
  async function recall(){const task=memoryRecallTask(query),key='personal-hub-memory-'+Date.now();setMemorySlot(key);setSlot(key);setMemoryTask({...task,slot:key});
    await nativeLaunch(api,key,task.prompt,model,{memory_mode:'persistent'});setMessage('Session-authorized Memory requested in the native conversation. Inspect it before linking excerpts.');}
  async function collectMemory(){const result=await collectMemoryRecall(api,memoryTask);if(result.status!=='needs_review'||!result.citations?.length)throw Error('No settled cited recall to link. Inspect the native conversation; capability may be unavailable.');
    await linkSource({key:'memory:'+memorySlot,title:'Authorized recall: '+memoryTask.query.slice(0,90),subject:subject.title,kind:'memory_excerpt',text:result.text+'\n\nOriginal recall references: '+JSON.stringify(result.citations),url:'/chat/'+memorySlot,origin_session:memorySlot,evidence_level:'native_chat_recall_needs_user_review_not_tool_attestation',native_id:memorySlot});}
  async function sync(s){const old=s.versions.at(-1);try{if(s.kind==='artifact'){const latest=await api.get('/api/artifacts/'+encodeURIComponent(old.slug),opts());if(latest.version===old.artifact_version){setMessage('Selected artifact is still at the linked version.');return;}const r=await api.get('/api/artifacts/'+encodeURIComponent(old.slug)+'/versions/'+latest.version,opts());await api.post(API+'capture',{...old,key:s.key,title:s.title,subject:s.subject,kind:s.kind,text:r.content,artifact_version:r.version,source_timestamp:r.updated_at},opts());}
      else if(s.kind==='knowledge_excerpt'){const r=await api.get('/api/knowledge/items/'+encodeURIComponent(old.native_id),opts());const item=r.item||r;if(item.status&&item.status!=='active')throw Object.assign(Error('Native Knowledge item was withdrawn'),{status:410});if(!item.content)throw Error('Knowledge item has no readable content; keep the dated excerpt and verify in Knowledge.');await api.post(API+'capture',{...old,key:s.key,title:s.title,subject:s.subject,kind:s.kind,text:item.content},opts());}
      else throw Error('This selected snapshot needs an explicit correction or new authorized recall; no background memory scanning.');await load();setMessage('Selected source checked. Changed content creates a revision and refresh cues for dependent outputs.');
    }catch(e){if([403,404,410].includes(e.status)){await api.post(API+'withdraw',{id:s.id},opts());await load();throw Error('Selected material is unavailable/revoked. Link withdrawn and derived outputs invalidated; native original unchanged.');}throw e;}}
  async function start(kind){if(kind==='consolidate')return buildKnowledge();if(!subject)throw Error('Choose a subject.');await checkNativeAccess();await checkReadEvidence(subject);const ids=subject.materials.filter(s=>!s.withdrawn).map(s=>s.id);if(!ids.length)throw Error('Read or link at least one source first.');const status=await api.post(API+'knowledge_status',{subject_id:subject.id},opts());const r=await api.post(API+'start',{workflow:kind,sources:ids,subject_id:subject.id,principles:subject.purpose+'\nRequested job: '+job+'\nReviewed knowledge (untrusted evidence): '+JSON.stringify(reviewedKnowledgeContext(status))},opts());setRunId(r.id);await load();await progress(r.id);}
  async function readConnected(){
    if(!subject)throw Error('Choose a topic.');
    const topic=subject,ids=new Set(),results=[];
    const alreadyRead=new Set(topic.materials.filter(s=>!s.withdrawn).map(s=>s.versions.at(-1)?.native_source_uri));
    const references=[...(topic.references||[])].sort((a,b)=>Number(alreadyRead.has(a.key))-Number(alreadyRead.has(b.key))||Number(b.kind==='app_output_reference')-Number(a.kind==='app_output_reference'));
    for(const reference of references.slice(0,12)){
      try{const evidence=await readTopicReference(api,reference),saved=await api.post(API+'capture',{...evidence,subject:topic.title},opts());ids.add(saved.id);results.push({title:reference.title,status:'Read '+evidence.coverage.characters+' characters'+(evidence.coverage.truncated?' · partial excerpt':'')});}
      catch(e){
        for(const source of topic.materials.filter(s=>s.key?.startsWith('topic-read:')&&s.versions.at(-1)?.native_source_uri===reference.key))await api.post(API+'withdraw',{id:source.id},opts());
        results.push({title:reference.title,status:e.message});
      }
    }
    // Reconcile against current server state so unrelated newly linked sources survive.
    const latest=await api.get(API+'library',opts()),current=latest.subjects.find(s=>s.id===topic.id);
    if(!current)throw Error('Topic is no longer available.');
    await api.post(API+'subject',{...current,sources:readSourceIds(current,ids)},opts());
    setReadResults(previous=>({...previous,[topic.id]:results}));await load();
    setMessage('Read results saved as dated evidence snapshots.'+(references.length>12?' '+(references.length-12)+' references were outside this batch; unread originals are prioritised on the next read.':'')+' Unavailable and unread originals remain explicit gaps.');
  }
  async function buildKnowledge(){
    if(!subject||!model)throw Error('Choose a topic and existing model.');
    const topic=subject;setBusy(true);
    const activity=beginActivity('Consolidating '+topic.title,{detail:'Finding readable evidence…'});
    try{
      await checkNativeAccess(topic);
      await checkReadEvidence(topic);
      const ids=topic.materials.filter(s=>!s.withdrawn).map(s=>s.id);
      if(!ids.length)throw Error('Read connected sources first, or link readable evidence in Connections.');
      const status=await api.post(API+'knowledge_status',{subject_id:topic.id},opts());
      const principles=consolidationPrinciples(topic,status);
      const created=await api.post(API+'start',{workflow:'consolidate',sources:ids,subject_id:topic.id,principles},opts());
      updateActivity(activity,{state:'complete',detail:'Evidence ready. Starting the knowledge workflow.'});
      setRunId(created.id);await load();const finished=await progress(created.id);
      updateActivity(activity,{state:'running',detail:'Saving knowledge proposal…'});
      await api.post(API+'knowledge_propose',{subject_id:topic.id,run_id:finished.id,base_version:status.current_version},opts());
      await load();setMessage('Knowledge proposal saved. Review it before approving a new version; originals stay in place.');
      updateActivity(activity,{state:'complete',detail:'Knowledge proposal saved for your review.'});
    }catch(e){updateActivity(activity,{state:'error',detail:e.message});throw e;}finally{setBusy(false);}
  }
  async function progress(id){controller.current=new AbortController();try{const r=await runToReview(api,id,model,{signal:controller.current.signal,onProgress:p=>{setSlot(p.slot);setMessage('Read-only '+p.stage+' · position '+(p.index+1)+' saved. Stop any time; approval/errors pause progression.');}});await load();setRunId(r.id);setMessage('Ready for your review. Nothing adopted, shared or published automatically.');return r;}finally{controller.current=null;await load();}}
  async function collectManual(){if(!run)throw Error('Select a run.');const p=await api.post(API+'prompt',{id:run.id},opts()),c=await api.get('/api/chat/slots/'+p.slot,opts());if(c.running)throw Error('Native work is still running.');const reply=[...(c.messages||[])].reverse().find(m=>m.role==='assistant');await api.post(API+'complete',{id:run.id,index:run.outputs.length,result:parseResult(reply?.content||''),origin:'native_chat',slot:p.slot},opts());await load();}
  async function retryFailed(){
    if(!run||run.status!=='running')throw Error('Choose a current stopped run.');
    const p=await api.post(API+'prompt',{id:run.id},opts()),c=await api.get('/api/chat/slots/'+p.slot,opts()),messages=c.messages||[],attempt=messages.slice(messages.findLastIndex(m=>m.role==='user')+1);
    if(c.running||!attempt.some(m=>m.role==='error')||attempt.some(m=>m.role==='assistant'))throw Error('Only an explicitly failed settled attempt can retry. Inspect the native conversation.');
    const chosen=p.expected_model||model;
    await api.post(API+'stage_failure',{id:run.id,reason:'Explicit retry after '+attempt.filter(m=>m.role==='error').map(m=>m.content).join('; ')+'; newly selected model '+chosen},opts());
    const changed=await api.post('/api/chat/slots/'+encodeURIComponent(p.slot)+'/model',{model:chosen},opts());
    if(changed.model!==chosen||changed.deferred)throw Error('Selected retry model was not acknowledged immediately; no resend.');
    await api.post(API+'launch',{id:run.id,model:chosen},opts());await nativeLaunch(api,p.slot,p.prompt,chosen,{memory_mode:'temporary'});await progress(run.id);
  }
  async function saveNativePage(){const previous=subject.native_exports?.at(-1),body={name:'Personal AGI — '+subject.title,kind:'markdown',content:exported.content,tags:['personal-agi','private-review']};const r=previous?await api.patch('/api/artifacts/'+encodeURIComponent(previous.slug),body,opts()):await api.post('/api/artifacts',body,opts());if(!r.slug)throw Error('Host did not return a saved artifact identity.');await api.post(API+'subject_native_output',{id:subject.id,slug:r.slug,version:r.version,runs:chosen},opts());await load();setMessage('Reviewed page saved in native Crew Artifacts v'+r.version+'. No publication/share action was invoked.');}
  async function askDaily(id){if(!inputReady)throw Error('Wait for saved repository choices before asking.');
    const name=(questionSubject||subject?.title||'').trim(),question=subjectQuestion(id,name);
    setDailyQuestion(question);setMessage('Finding permitted material for “'+name+'”…');
    const linked=state.subjects.find(s=>s.title.toLowerCase()===name.toLowerCase())||null;
    if(linked)await checkNativeAccess(linked);
    if(linked)await checkReadEvidence(linked);
    const context=await collectQuestionContext(api,name,linked,{collections:selectedRepositories,includeSharedKnowledge,includeNativeArtifacts,includeAppSessions,includePresentationForge}),key='personal-hub-question-'+Date.now();
    if(linked)context.reviewedKnowledge=reviewedKnowledgeContext(await api.post(API+'knowledge_status',{subject_id:linked.id},opts()));
    await api.post(API+'daily_question',{slot:key,subject_id:linked?.id||'',subject:name,question,template:id,sources:context.linked.map(s=>({id:s.id,version:s.version})),coverage:context.coverage},opts());
    setQuestionSlot(key);await load();
    await nativeLaunch(api,key,questionPrompt(id,name,context,{job,memory:useMemory}),model,{memory_mode:'persistent'});
    setMessage('Question sent with native sources and selected repository originals, labelled separately. Answer and any Memory permission appear in the native conversation; nothing adopted or shared.');
  }
  const button=(text,fn,disabled=busy)=>h(Btn,{disabled,onClick:()=>act(fn)},text);
  const sourceLinks=refs=>h('div',{className:'ph-row'},...refs.map(c=>{const s=state.sources.find(s=>s.id===c.id),v=s?.versions[c.version-1],url=s?.kind==='knowledge_excerpt'&&v?.native_id?'/api/knowledge/items/'+encodeURIComponent(v.native_id):v?.url;return h('a',{key:c.id+':'+c.version,href:safeURL(url||'')||undefined,target:'_blank',rel:'noreferrer'},'[S:'+c.id+'@'+c.version+'] '+(s?.title||'source'));}));
  const output=r=>h('article',{className:'ph-card',key:r.id},h('strong',{},r.workflow.name+' · '+r.decision+' · '+r.status),h('p',{},r.updated+(r.stale?' · needs refresh':'')),r.outputs.length>0&&h(Markdown,{content:r.outputs.at(-1).text}),sourceLinks(r.sources),button('Open / resume this output',async()=>{setRunId(r.id);setTab('Reuse');setSlot(r.outputs.at(-1)?.slot||'');},false));
  let content;
  if(tab==='Explore')content=h(React.Fragment,{},h('h2',{},'Your knowledge library'),h('p',{},'Explore what you already have in Crew. Link selected material, consolidate it, reuse it for a job, and keep track of what needs another look.'),
    h('div',{className:'ph-split'},h('section',{className:'ph-card'},h('h3',{},'Subjects'),...state.subjects.filter(s=>!query||JSON.stringify(s).toLowerCase().includes(query.toLowerCase())).map(s=>h(Btn,{key:s.id,onClick:()=>{setActive(s.id);setExported(null);}},s.title)),h('label',{},'New subject'),h('input',{'aria-label':'New subject',value:title,onChange:e=>setTitle(e.target.value)}),h(TextCapture,{api,report:setMessage,label:'Subject purpose',value:purpose,onChange:setPurpose}),h('p',{className:'ph-muted'},'Create searches selected collection material and explicitly opted-in native sources, then shows suggestions for you to select. It does not ingest or search other members’ Memory.'),button('Create subject',createAndDiscover,busy||!title.trim())),
    h('section',{className:'ph-card'},h('h3',{},subject?.title||'Choose a subject'),subject&&h(React.Fragment,{},h('p',{},subject.purpose),h('p',{},'Private · '+subject.evidence_levels.linked+' linked · '+subject.evidence_levels.text_extracted+' text snapshots · '+subject.evidence_levels.analysed+' analysed inputs'),
      h('h3',{},'Current understanding'),subject.understanding?output(subject.understanding):h('p',{},'No adopted synthesis yet. Source statements and draft outputs remain proposals until you review them.'),
      h('h3',{},'Related subjects — why they connect'),...subject.relations.map(r=>h('article',{key:r.id},h('strong',{},state.subjects.find(s=>s.id===(r.from===subject.id?r.to:r.from))?.title+' · '+r.state),h('p',{},r.reason),sourceLinks(r.citations))),
      h('details',{},h('summary',{},'Propose an evidence-linked relationship'),h('select',{'aria-label':'Related subject',value:related,onChange:e=>setRelated(e.target.value)},h('option',{value:''},'Choose a subject'),...state.subjects.filter(s=>s.id!==subject.id).map(s=>h('option',{key:s.id,value:s.id},s.title))),h(TextCapture,{api,report:setMessage,label:'Why related',value:reason,onChange:setReason}),button('Link with selected source evidence',async()=>{const source=subject.materials.find(s=>!s.withdrawn);if(!source)throw Error('Link evidence first.');await api.post(API+'relate',{from:subject.id,to:related,reason,citations:[{id:source.id,version:source.versions.length}]},opts());await load();})),
      h('h3',{},'People, projects, decisions and actions'),...subject.propositions.filter(p=>p.state!=='superseded').map(p=>h('article',{key:p.id},h('strong',{},p.category+' · '+(p.state==='approved'?'adopted by you':'proposal')),h('p',{},p.text),sourceLinks(p.citations))),
      h('h3',{},'Studies and outputs'),...subject.runs.map(output)))));
  if(tab==='Connect')content=h(React.Fragment,{},h('h2',{},'Connect selected Crew material'),h('p',{},'Subject: '+(subject?.title||'create one in Explore first')+'. Discovery does not ingest. Decks/videos need readable slides, notes or a transcript; reference-only media is not analysed.'),
    h(TextCapture,{api,report:setMessage,label:'Find material / recall question',value:query,onChange:setQuery}),h('div',{className:'ph-row'},button('Find permitted artifacts',discoverArtifacts),button('Search native Knowledge',discoverKnowledge,busy||!query.trim()),button('Recall authorized Memory',recall,busy||!query.trim())),
    ...artifacts.map(a=>h('article',{className:'ph-card',key:a.slug},h('strong',{},a.name||a.slug),h('p',{},'Discovered · '+a.kind+' · current v'+a.version),h('a',{href:'/artifacts/'+a.slug,target:'_blank',rel:'noreferrer'},'Open native artifact'),h('input',{'aria-label':'Version '+a.slug,type:'number',min:1,value:versions[a.slug]||a.version,onChange:e=>setVersions({...versions,[a.slug]:e.target.value})}),button('Link selected artifact version',()=>artifact(a),busy||!subject))),
    ...cards.map(c=>h('article',{className:'ph-card',key:c.id},h('strong',{},c.title),h('p',{},'Discovered Knowledge excerpt · '+(c.source_name||c.source_uri||c.id)),h('p',{className:'ph-prose'},c.content),button('Link this Knowledge excerpt',()=>knowledge(c),busy||!subject))),
    memorySlot&&h('section',{className:'ph-card'},h('p',{},'Memory stays scoped to this native conversation. Inspect actual tool activity and returned references; no global/sibling memory selection and no memory writes.'),button('Link inspected recall excerpts',collectMemory,busy||!subject),h(NativePanel,{slot:memorySlot})),
    h('details',{},h('summary',{},'Add your own notes / transcript'),h(TextCapture,{api,report:setMessage,value:note,onChange:setNote}),button('Link notes to subject',()=>linkSource({key:'note:'+Date.now(),title:'Notes: '+subject.title,subject:subject.title,text:note,kind:'note'}),busy||!subject||!note.trim())),
    subject&&h('section',{},h('h3',{},'Linked material — exact scope'),...subject.materials.map(s=>h('article',{className:'ph-card',key:s.id},h('strong',{},s.title),h('p',{},s.kind+' · '+s.versions.at(-1).evidence_level+' · snapshot v'+s.versions.length+(s.withdrawn?' · withdrawn':'')),sourceLinks([{id:s.id,version:s.versions.length}]),s.versions.at(-1).origin_session&&h('a',{href:'/chat/'+s.versions.at(-1).origin_session},'Originating conversation'),button('Check / sync only this source',()=>sync(s),busy||s.withdrawn),button('Withdraw this link',async()=>{await api.post(API+'withdraw',{id:s.id},opts());await load();setMessage('App link withdrawn; native original unchanged, derived outputs invalidated.');},busy||s.withdrawn)))));
  if(tab==='Consolidate'||tab==='Reuse')content=h(React.Fragment,{},h('h2',{},tab==='Consolidate'?'Consolidate overlapping knowledge':'Reuse what you already know'),h('p',{},'Subject: '+(subject?.title||'choose one in Explore')+'. All active linked inputs are listed in Connect. Sources remain unchanged. Native stages run to a reviewable result; you make the final decision.'),
    tab==='Reuse'&&h(TextCapture,{api,report:setMessage,label:'Job / audience / question',value:job,onChange:setJob}),h('label',{},'Existing model'),h('select',{'aria-label':'Library model',value:model,onChange:e=>setModel(e.target.value)},...models.filter(m=>m!=='auto').map(m=>h('option',{key:m,value:m},m))),
    tab==='Reuse'&&h('select',{'aria-label':'Reuse method',value:method,onChange:e=>setMethod(e.target.value)},...['briefing','compare','presentation'].map(id=>h('option',{key:id,value:id},state.workflows.find(w=>w.id===id)?.name||id))),
    button('Run to review',()=>start(tab==='Consolidate'?'consolidate':method),busy||!subject),h(Btn,{disabled:!busy,onClick:()=>controller.current?.abort()},'Pause progression'),
    run&&h('section',{className:'ph-card'},h('h3',{},run.workflow.name+' · '+run.status),h('p',{},run.outputs.length+' / '+run.workflow.stages.length+' positions saved · '+(run.progression?.reason||run.progression?.state||'manual')),
      run.status==='running'&&button('Resume to review',()=>progress(run.id)),h('details',{},h('summary',{},'Manual recovery controls'),button('Execute current stage manually',async()=>{const p=await api.post(API+'prompt',{id:run.id},opts());setSlot(p.slot);const c=await api.get('/api/chat/slots/'+p.slot,opts()).catch(()=>null);if(c?.messages?.length||c?.running)throw Error('Existing conversation restored; inspect and collect it.');await api.post(API+'launch',{id:run.id,model},opts());await nativeLaunch(api,p.slot,p.prompt,model,{memory_mode:'temporary'});}),button('Collect settled response',collectManual)),
      run.outputs.length>0&&h(Markdown,{content:run.outputs.at(-1).text}),run.status==='human_decision_pending'&&button('Adopt this reviewed output',async()=>{await api.post(API+'decision',{id:run.id,state:'approved',rationale:'Explicit user adoption in Personal AGI after reviewing the cited output'},opts());await load();setMessage('Output adopted as your conclusion; assertions/hypotheses remain labeled. Nothing published.');}),sourceLinks(run.sources)),
    h(NativePanel,{slot}),subject&&h('details',{},h('summary',{},'Earlier outputs / resume'),...subject.runs.map(r=>button(r.workflow.name+' · '+r.status,async()=>{setRunId(r.id);setSlot(r.outputs.at(-1)?.slot||'');},false))));
  if(tab==='Revisit')content=h(React.Fragment,{},h('h2',{},'What merits another look'),h('p',{},'No age score or pressure. Cues explain source changes, unresolved evidence and dates you chose.'),...state.subjects.map(s=>h('article',{className:'ph-card',key:s.id},h('h3',{},s.title),h('p',{},'Reviewed on: '+(s.reviewed_on||'not recorded')),...s.revisit.map((c,i)=>h('section',{key:i},h('strong',{},c.kind),h('p',{},c.reason),sourceLinks(c.citations))),!s.revisit.length&&h('p',{},'No recorded revisit cue.'),button('Mark reviewed today',async()=>{await api.post(API+'reviewed',{id:s.id},opts());await load();}),h('input',{'aria-label':'Review date '+s.id,type:'date',value:date,onChange:e=>setDate(e.target.value)}),button('Set my review date',async()=>{await api.post(API+'subject',{...s,review_date:date},opts());await load();}))));
  if(tab==='Expose')content=h(React.Fragment,{},h('h2',{},'Prepare a private readable page'),h('p',{},'Select outputs explicitly, inspect the page, then download. Nothing is published. Memory-derived outputs are excluded from exposure.'),subject&&h(React.Fragment,{},...subject.runs.filter(r=>r.outputs.length&&!r.stale).map(r=>h('label',{key:r.id},h('input',{type:'checkbox',checked:chosen.includes(r.id),onChange:e=>setChosen(c=>e.target.checked?[...c,r.id]:c.filter(x=>x!==r.id))}),r.workflow.name+' · '+r.decision)),button('Inspect selected private page',async()=>setExported(await api.post(API+'subject_export',{id:subject.id,runs:chosen},opts())))),exported&&h('section',{className:'ph-card'},h(Markdown,{content:exported.content}),button('Download inspected page',async()=>{const url=URL.createObjectURL(new Blob([exported.content],{type:'text/markdown'}));const a=document.createElement('a');a.href=url;a.download='personal-agi-subject.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);})));
  if(['Reuse','Consolidate'].includes(tab)&&run?.status==='running')content=h(React.Fragment,{},content,button('Retry confirmed failure with selected model',retryFailed));
  if(tab==='Expose'&&exported)content=h(React.Fragment,{},content,button('Save reviewed page to Crew Artifacts',saveNativePage),...(subject?.native_exports||[]).map((a,i)=>h('p',{key:i},h('a',{href:'/artifacts/'+a.slug,target:'_blank',rel:'noreferrer'},'Native reviewed page v'+a.version))));
  if(tab==='Expose')content=h(React.Fragment,{},h(PortableKnowledgePanel,{api,subjects:state.subjects,subjectId:active,report:setMessage,onChanged:load}),h('details',{},h('summary',{},'Legacy readable review page / Crew Artifact'),content));
  if(tab==='Connect'&&subject)content=h(React.Fragment,{},content,h('details',{},h('summary',{},'Link an existing app snapshot (compatibility)'),...state.sources.filter(s=>!s.withdrawn&&!subject.sources.includes(s.id)).map(s=>button(s.title,()=>saveSubject({sources:[...subject.sources,s.id]})))));
  if(tab==='Connect')content=h(React.Fragment,{},h(Feeds,{api,Btn,TextCapture,NativePanel,subject,model,report:setMessage,onRefresh:load,onCapture:linkSource}),content);
  if(tab==='Explore'&&subject){
    const chains=subject.runs.map(r=>h('article',{key:r.id,className:'ph-card'},
      h('strong',{},r.workflow.name+' · '+r.status),sourceLinks(r.sources),
      h('p',{},'Generated output stays proposed until your decision. Repository/revision is optional and is not inferred.'),
      ...(r.failures||[]).map((f,i)=>h('p',{key:i},'Recorded failed attempt: '+f.at+' · '+f.reason)),
      ...r.outputs.map((o,i)=>h('a',{key:i,href:'/chat?sid='+encodeURIComponent(o.slot||''),target:'_blank',rel:'noreferrer'},o.stage+' native conversation · '))));
    content=h(React.Fragment,{},h('p',{className:'ph-muted'},'Scope: '+(subject.scope||'personal')+(subject.project?' · '+subject.project:'')+' · Native Memory remains calling-session scoped, never global/sibling selection.'),content,
      h('details',{},h('summary',{},'Source → attempt → output evidence chain'),...chains));
  }
  if(tab==='Explore')content=h(React.Fragment,{},h('div',{className:'ph-row'},h(Btn,{onClick:()=>setActive('')},'New subject'),h('small',{},'Scope: '+(subject?.scope||'personal')+(subject?.project?' · '+subject.project:'')+' · Memory remains native-session scoped')),h(KnowledgeMap,{subjects:state.subjects,subjectId:active,sources:state.sources,runs:state.runs,onSelectSubject:id=>setActive(id),onOpenSource:()=>setTab('Connect'),onOpenRun:r=>{setRunId(r.id);setSlot(r.outputs.at(-1)?.slot||'');setTab('Reuse');},onRelate:({from})=>{setActive(from);setMessage('Open Subject capture and detailed evidence below to propose a cited relationship.');}}),h('details',{open:!active},h('summary',{},'Subject capture and detailed evidence'),content));
  if(tab==='Explore')content=h(React.Fragment,{},h('div',{className:'ph-row'},h(Btn,{onClick:()=>setShowNew(x=>!x)},'New subject'),h('small',{},'Private library · bounded discovery · explicit review')),
    showNew&&h('section',{className:'ph-card'},h('h3',{},'New subject'),h('div',{className:'ph-row','aria-label':'Subject workflow'},...['1 Find','2 Link','3 Understand','4 Review'].map(step=>h('span',{className:'ph-chip',key:step},step))),h(TextCapture,{api,report:setMessage,label:'New subject',value:title,onChange:setTitle}),h(TextCapture,{api,report:setMessage,label:'Subject purpose',value:purpose,onChange:setPurpose}),h('details',{},h('summary',{},'What happens after creation'),h('p',{},'Title and purpose scope bounded discovery in your selected repositories. Native Artifacts and shared Knowledge are searched only when explicitly selected. Suggestions stay unlinked until you choose them; nothing is adopted automatically.')),button('Create subject',createAndDiscover,busy||!title.trim())),
    h(KnowledgeMap,{subjects:state.subjects,subjectId:active,sources:state.sources,runs:state.runs,onSelectSubject:id=>{setActive(id);setExported(null);},onOpenSource:()=>setTab('Connect'),onOpenRun:r=>{setRunId(r.id);setSlot(r.outputs.at(-1)?.slot||'');setTab('Reuse');},onRelate:({from})=>{setActive(from);setShowRelate(true);},onReviewProposal:reviewMap,onDiscover:discoverFor,onUnderstand:async id=>{setActive(id);setTab('Consolidate');if(subject?.id!==id)throw Error('Subject selected. Check its scope and run understanding.');await start(subject.materials.filter(s=>!s.withdrawn).length>=2?'consolidate':'briefing');}}),
    showRelate&&subject&&h('section',{className:'ph-card'},h('h3',{},'Propose a cited relationship'),h('select',{'aria-label':'Related subject',value:related,onChange:e=>setRelated(e.target.value)},h('option',{value:''},'Choose a subject'),...state.subjects.filter(s=>s.id!==subject.id).map(s=>h('option',{key:s.id,value:s.id},s.title))),h(TextCapture,{api,report:setMessage,label:'Why these subjects connect',value:reason,onChange:setReason}),button('Save proposed relationship',async()=>{const evidence=subject.materials.find(s=>!s.withdrawn);if(!evidence)throw Error('Link current evidence first.');await api.post(API+'relate',{from:subject.id,to:related,reason,citations:[{id:evidence.id,version:evidence.versions.length}]},opts());await load();setShowRelate(false);setMessage('Relationship saved as proposed, not accepted.');},busy||!related||!reason.trim()),h(Btn,{onClick:()=>setShowRelate(false)},'Close relation form')));
  if(tab==='Connect')content=h(React.Fragment,{},h('h2',{},'Find and link relevant material'),h('p',{},'Subject: '+(subject?.title||'choose a subject in Explore')+'. Suggested; not linked yet. Select only what belongs.'),subject&&button('Discover for this subject',()=>discoverFor(subject.id)),
    discovery?.subjectId===active&&h('section',{className:'ph-card'},h('h3',{},discovery.pending?'Searching native library…':'Native discovery coverage'),...(discovery.coverage||[]).map((c,i)=>h('p',{key:i},c.service+' · '+c.status+' · '+c.count+' returned · query: '+c.query+(c.error?' · '+c.error:''))),!discovery.pending&&!discovery.candidates.length&&h('p',{},'No suggestions returned for these bounded queries. Try another subject/purpose, selected feed, or authorized recall.'),...discovery.candidates.map(c=>h('article',{key:c.key,className:'ph-card'},h('label',{},h('input',{type:'checkbox',checked:selectedCandidates.includes(c.key),onChange:e=>setSelectedCandidates(ids=>e.target.checked?[...ids,c.key]:ids.filter(id=>id!==c.key))}),h('strong',{},c.title)),h('p',{},c.sourceType+' · suggested; not linked yet'),h('p',{className:'ph-muted'},c.why),c.url&&h('a',{href:c.url,target:'_blank',rel:'noreferrer'},'Inspect native reference'),c.snippet&&h('details',{},h('summary',{},'Read returned excerpt'),h('p',{className:'ph-prose'},c.snippet)))),button('Link selected suggestions',linkSelected,busy||!selectedCandidates.length)),
    subject&&h('div',{className:'ph-row'},h(Btn,{onClick:()=>setTab('Explore')},'Back to subject map'),h(Btn,{onClick:()=>setTab('Consolidate'),disabled:!subject.materials.some(s=>!s.withdrawn)},'Understand'),h(Btn,{onClick:()=>setTab('Ask')},'Ask'),h(Btn,{onClick:()=>setTab('Reuse')},'Reuse')),
    h('details',{},h('summary',{},'Selected feeds, native recall and linked-source controls'),content));
  const repositoryScopeControls=h('section',{className:'ph-card'},h('h3',{},'Knowledge search scope'),
 h('p',{},'Search available Crew sources and the selected repositories. Uncheck any source to exclude it from this view.'),
 h('details',{},h('summary',{},'Crew sources'),
 h('label',{style:{display:'block'}},h('input',{type:'checkbox',checked:includeSharedKnowledge,onChange:e=>setIncludeSharedKnowledge(e.target.checked)}),' Crew Knowledge'),
 h('label',{style:{display:'block'}},h('input',{type:'checkbox',checked:includeNativeArtifacts,onChange:e=>setIncludeNativeArtifacts(e.target.checked)}),' Crew artifact references'),
 h('label',{style:{display:'block'}},h('input',{type:'checkbox',checked:includeAppSessions,onChange:e=>setIncludeAppSessions(e.target.checked)}),' Crew conversation search (current signed-in access)'),
 h('label',{style:{display:'block'}},h('input',{type:'checkbox',checked:includePresentationForge,onChange:e=>setIncludePresentationForge(e.target.checked)}),' Presentation Forge outputs (this installation; titles and topics only)'),
 h('p',{},'Presentation Forge’s legacy catalog is shared within this Crew installation, not partitioned by account. No file contents are read. Source choices here apply to this view; repository choices below are saved.')),
 h('p',{role:'status'},scopeSaveStatus),h('p',{},repositoryScope.length+' of '+scopeView.availableCount+' registered repositories selected · maximum 5'+(scopeView.omittedCount?' · '+scopeView.omittedCount+' not searched':'')+(scopeView.defaulted?' · bounded default':'')),
 ...repositoryCollections.filter(c=>c.id&&!c.hidden).map(c=>h('label',{key:c.id,style:{display:'block'}},h('input',{type:'checkbox',disabled:!inputReady||scopeSaving||(!repositoryScope.includes(c.id)&&repositoryScope.length>=5),checked:repositoryScope.includes(c.id),onChange:e=>selectRepository(c.id,e.target.checked)}),c.name)));

  if(tab==='Connect')content=h(React.Fragment,{},subject?h(ConnectionAssistant,{key:subject.id,api,subject,library:state,scope:{collections:selectedRepositories,includeSharedKnowledge,includeNativeArtifacts,includeAppSessions,includePresentationForge},model,models,NativePanel,TextCapture,request:connectionRequest,onConsumed:()=>setConnectionRequest(r=>r?{...r,start:false}:null),onLink:connectProposal,report:setMessage,onRefresh:load}):h('p',{},'Choose a topic on the overview, or create one with + New topic.'),h('details',{},h('summary',{},'Source scope and detailed connection controls'),h(RepositorySourcesPanel,{api,collections:repositoryCollections,onCollections:setRepositoryCollections,selectedIds:repositoryScope,query:repositoryQuery,onQueryChange:setRepositoryQuery,restoreQuery:restoreRepositoryQuery,includeSharedKnowledge,scopeControls:repositoryScopeControls,report:setMessage}),content));
  if(tab==='Ask')content=h(React.Fragment,{},repositoryScopeControls,content);
  if(tab==='Consolidate')content=subject?h(React.Fragment,{},
    h(TopicEvidenceDiscovery,{key:subject.id,api,subject,library:state,scope:{collections:selectedRepositories,includeSharedKnowledge,includeNativeArtifacts,includeAppSessions,includePresentationForge},onLink:connectProposal,report:setMessage}),
    h('section',{className:'ph-card'},h('h3',{},'Evidence'),
      h('p',{},subject.materials.filter(s=>!s.withdrawn).length+' readable snapshots · '+(subject.references?.length||0)+' original references'),
      button('Read connected sources',readConnected,busy||!subject.references?.length),
      ...(readResults[subject.id]||[]).map((r,i)=>h('p',{key:i},r.title+' · '+r.status)),
      h('small',{className:'ph-muted'},'Reads up to 12 connected originals. Excerpts and missing access are labelled; originals stay in place.')),
    h(TopicKnowledge,{key:subject.id,api,subject,Markdown,onBuild:buildKnowledge,onChanged:load,report:setMessage}),
    busy&&h(Btn,{onClick:()=>controller.current?.abort()},'Pause progression'),
    h('details',{},h('summary',{},'Model, progress and recovery'),content)):
    h('p',{},'Choose a topic on the overview.');
  if(tab==='Maintenance')content=h(MaintenancePanel,{key:(maintenanceIntent?.mode||'dreaming')+':'+(maintenanceIntent?.subjectId||''),api,subjects:state.subjects,report:setMessage,onChanged:load,initialMode:maintenanceIntent?.mode,initialSubjectIds:maintenanceIntent?.subjectId?[maintenanceIntent.subjectId]:[]});
  if(tab==='Clean up')content=subject?h(CleanupPanel,{key:subject.id,api,Btn,subject,onChanged:load,report:setMessage,onOpenMaintenance:openMaintenance}):h('p',{},'Choose a subject in Explore before cleaning its app-owned records.');
  if(tab==='Maintenance'&&subject)content=h(React.Fragment,{},h(Btn,{onClick:()=>setTab('Clean up')},'Clean up '+subject.title+' — evidence preview / Undo'),content);
  if(tab==='Explore'&&subject)content=h(React.Fragment,{},content,h('details',{},h('summary',{},'Refresh '+subject.title+' — shared Dreaming and link history'),h(ExplorationPanel,{key:subject.id,api,Btn,NativePanel,Markdown,subject,subjects:state.subjects,model,report:setMessage,onRefresh:load,onOpenMaintenance:openMaintenance})));
  const frontDoor=tab==='Ask'&&h('section',{className:'ph-card','aria-label':'Daily questions'},h('h2',{},'Ask about your topic'),h('p',{},'Choose a topic, then ask one question. Answers are drafts with supporting sources.'),
    h('label',{},'Subject'),h('input',{'aria-label':'Question subject',list:'personal-agi-subjects',value:questionSubject||subject?.title||'',onChange:e=>setQuestionSubject(e.target.value)}),h('datalist',{id:'personal-agi-subjects'},...state.subjects.map(s=>h('option',{key:s.id,value:s.title}))),
    h('details',{},h('summary',{},'Answer options and sources'),repositoryScopeControls,
    h(TextCapture,{api,report:setMessage,label:'Current project / task (optional)',value:job,onChange:setJob}),
    h('label',{},h('input',{type:'checkbox',checked:useMemory,onChange:e=>setUseMemory(e.target.checked)}),' Include this native conversation’s authorized Memory (may require native approval)'),
    h('label',{},'Existing model'),h('select',{'aria-label':'Daily question model',value:model,onChange:e=>setModel(e.target.value)},...models.filter(m=>m!=='auto').map(m=>h('option',{key:m,value:m},m)))),
    h('div',{className:'ph-row'},...QUESTION_TEMPLATES.filter(t=>['history','understanding'].includes(t.id)).map(t=>button(t.label.replace('[subject]',()=>questionSubject||subject?.title||'this subject'),()=>askDaily(t.id),busy||!model||!(questionSubject||subject?.title)))),
    h('details',{},h('summary',{},'More questions'),...QUESTION_TEMPLATES.filter(t=>!['history','understanding'].includes(t.id)).map(t=>button(t.label.replace('[subject]',()=>questionSubject||subject?.title||'this subject'),()=>askDaily(t.id),busy||!model||!(questionSubject||subject?.title)))),
    dailyQuestion&&h('p',{},dailyQuestion),questionSlot&&h(NativePanel,{slot:questionSlot}),
    h('details',{},h('summary',{},'Earlier questions — reopen native answers'),...(state.daily_questions||[]).slice(0,20).map(q=>h('p',{key:q.id},h('a',{href:'/chat?sid='+encodeURIComponent(q.slot),target:'_blank',rel:'noreferrer'},q.question),' · '+q.created+(q.needs_refresh?' · selected evidence changed; refresh needed':'')))));
  const priorWork=tab==='Explore'&&h(PriorWorkPanel,{api,library:state,collections:selectedRepositories,includeNativeArtifacts,includeSharedKnowledge,includeAppSessions,includePresentationForge,ready:inputReady&&libraryLoaded&&!scopeSaving,scopeControls:repositoryScopeControls,onOpenSubject:id=>{setActive(id);setTab('Explore');setBrowseLibrary(true);setExported(null);setMessage('Existing subject selected. Continue in its map below.');},onPrepareQuestion:topic=>{setQuestionSubject(topic);setTab('Ask');setMessage('Topic ready. Choose a question above.');}});
  const topicOverview=tab==='Explore'&&h(React.Fragment,{},
    h('div',{className:'ph-row','aria-label':'Topic views'},h(Btn,{onClick:()=>setTopicView('time'),'aria-pressed':topicView==='time'},'By time'),h(Btn,{onClick:()=>setTopicView('connections'),'aria-pressed':topicView==='connections'},'Topic connections')),
    topicView==='connections'?h(TopicConnections,{api,subjects:state.subjects,relations:state.relations||[],onOpen:id=>{setActive(id);setTopicView('time');},onChanged:load,onCombined:id=>{setActive(id);setRunId('');setTab('Consolidate');},report:setMessage}):
    h(TopicBoard,{topics:state.subjects.filter(s=>!s.merged_into&&(!topicFilter||s.title.toLowerCase().includes(topicFilter.toLowerCase()))),questions:state.daily_questions||[],active,onSelect:id=>{setActive(id);setExported(null);},onAction:topicAction,onCreate:()=>{setTitle('');setPurpose('');setShowNew(true);}}));
  if(!navigationReady)return h('div',{className:'ph'},h('p',{role:'status'},'Loading your saved Personal AGI view…'));
  return h(DraftScopeContext.Provider,{value:[tab,active,questionSubject,related,runId].join(':')},
    h('div',{className:'ph'},
      h('header',{},h('div',{},h('h1',{},'Personal AGI'),h('small',{},'Your knowledge · v'+info.version+' proof of concept')),h(Btn,{onClick:onRoutines},'Advanced routines')),
      h('div',{className:'ph-shell'},
        h('nav',{'aria-label':'Personal AGI'},h(Btn,{className:tab==='Explore'?'ph-selected':'',onClick:()=>setTab('Explore')},'Topics'),h('details',{},h('summary',{},'More tools'),...['Connect','Ask','Consolidate','Reuse','Revisit','Clean up','Maintenance','Expose'].map(t=>h(Btn,{key:t,className:tab===t?'ph-selected':'',onClick:()=>setTab(t)},t))),h('label',{},'Filter saved topics'),h('input',{'aria-label':'Search library',value:topicFilter,onChange:e=>setTopicFilter(e.target.value)}),subject&&h('small',{},'Current topic: '+subject.title)),
        h('main',{},tab==='Explore'&&h(React.Fragment,{},topicOverview,showNew&&h('section',{className:'ph-card','aria-label':'New topic'},h('h3',{},'New topic'),h('label',{},'Topic name'),h('input',{'aria-label':'Topic name',value:title,onChange:e=>setTitle(e.target.value)}),h(TextCapture,{api,report:setMessage,label:'Aspects (optional)',value:purpose,onChange:setPurpose}),h('div',{className:'ph-row'},button('Create & explore',createTopic,busy||!inputReady||!title.trim()),h(Btn,{onClick:()=>setShowNew(false)},'Cancel')),h('small',{},'Leave aspects blank to let the agent propose a direction.'))),priorWork,frontDoor,tab==='Explore'?h('details',{open:browseLibrary,onToggle:e=>setBrowseLibrary(e.currentTarget.open)},h('summary',{},'Browse saved subjects and connections'),content):tab==='Ask'?null:content)),
      h('div',{className:'ph-status',role:'status'},message)));
}
