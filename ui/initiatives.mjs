import React,{useEffect,useId,useState} from 'react';
import MappingPanel from './initiative_mapping.mjs';
const h=React.createElement,API='/api/apps/personal-hub/',opts=()=>({signal:AbortSignal.timeout(30000)});
const emptyInitiative=()=>({title:'',why:'',status:'draft',topic_ids:[]});
const emptyFolder=()=>({label:'',provider:'local',locator:'',recursive:true,all_initiatives:false,initiative_ids:[]});
const toggle=(values,id,checked)=>checked?[...values,id]:values.filter(value=>value!==id);
const css=`
.pi-layout{display:grid;grid-template-columns:minmax(220px,1fr) minmax(0,2fr);gap:18px;align-items:start}
.pi-meaning{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:16px 0}
.pi-meaning>div{padding:14px;border:1px solid var(--border);border-radius:9px;background:var(--bg-hover)}
.pi .pi-field{display:grid;gap:6px;margin:14px 0}.pi input:not([type=checkbox]),.pi textarea,.pi select{width:100%;min-width:0;padding:9px;border:1px solid var(--border);border-radius:6px;background:var(--bg);color:var(--text)}
.pi textarea{min-height:90px;resize:vertical}.pi fieldset{min-width:0;border:1px solid var(--border);border-radius:8px;margin:14px 0;padding:14px}
.pi-choice{display:flex;align-items:baseline;gap:9px;margin:9px 0;overflow-wrap:anywhere}.pi-choice input{flex-shrink:0}
.pi-picker{max-height:270px;overflow:auto}.pi .pi-item{display:block;text-align:left;width:100%;margin:7px 0;overflow-wrap:anywhere}
.pi .pi-item[aria-pressed=true]{border-color:var(--accent);background:var(--bg-hover)}.pi code{overflow-wrap:anywhere;white-space:normal}
.pi .pi-topic{display:flex;justify-content:space-between;align-items:center;gap:10px;margin:10px 0}.pi .pi-topic>span{min-width:0;overflow-wrap:anywhere}
@media(max-width:700px){.pi-layout,.pi-meaning{grid-template-columns:1fr}.pi .pb-card{padding:14px}.pi .pi-topic{align-items:start;flex-direction:column}}
`;

export function EvidenceInventory({counts}){
 if(!counts)return null;
 return h('details',{className:'pb-card','aria-label':'Source count details'},h('summary',{},'Source counts: '+counts.in_topics+' in topics; '+counts.stored+' retained'),
  h('p',{},'These counts measure different things. They do not measure how much has been read or verified.'),
  h('ul',{},h('li',{},counts.in_topics+' distinct sources linked to current topic pages: '+counts.documents_in_topics+' documents and '+counts.lessons_in_topics+' saved lessons.'),
   h('li',{},counts.eligible_for_topics+' current documents and lessons pass the topic source filter. '+counts.eligible_not_in_topics+' of these are not linked to a current topic page.'),
   h('li',{},counts.stored+' source records retained in total. '+counts.active+' are active; '+counts.archived+' are archived or outside the selected source scope.'),
   h('li',{},'Other records include conversations and other memory types. Retaining them does not add them to topic pages.')),
  h('p',{className:'pb-muted'},'A source can support several topics. It counts once here. Previous source versions stay inside their source record.'));
}

export default function InitiativesPanel({api,initialSelected='',onChanged=()=>{},onOpenTopic=()=>{},onDirtyChange=()=>{}}){
 const prefix=useId();
 const [view,setView]=useState(null),[error,setError]=useState(''),[message,setMessage]=useState(''),
  [busy,setBusy]=useState(false),[selected,setSelected]=useState(initialSelected),[draft,setDraft]=useState(null),
  [folder,setFolder]=useState(null),[baseline,setBaseline]=useState(''),[folderBaseline,setFolderBaseline]=useState(''),
  [filter,setFilter]=useState(''),[mappingDirty,setMappingDirty]=useState(false);
 const dirty=mappingDirty||(!!draft&&JSON.stringify(draft)!==baseline)||(!!folder&&JSON.stringify(folder)!==folderBaseline);
 useEffect(()=>{onDirtyChange(dirty);},[dirty]);
 useEffect(()=>{if(!dirty)return;const warn=event=>{event.preventDefault();event.returnValue='';};window.addEventListener('beforeunload',warn);return()=>window.removeEventListener('beforeunload',warn);},[dirty]);
 async function load(){const next=await api.get(API+'initiatives',opts());setView(next);return next;}
 useEffect(()=>{let alive=true;api.get(API+'initiatives',opts()).then(value=>{if(alive)setView(value);}).catch(e=>{if(alive)setError(e.message);});return()=>{alive=false;};},[]);
 function canLeave(){return !dirty||window.confirm('Discard your unsaved initiative or folder edit?');}
 function edit(value){if(!canLeave())return;const next=value?{id:value.id,revision:value.revision,title:value.title,why:value.why,status:value.status,topic_ids:[...value.topic_ids]}:emptyInitiative();setFolder(null);setDraft(next);setBaseline(JSON.stringify(next));setFilter('');setError('');}
 function editFolder(value){if(!canLeave())return;const next=value?{id:value.id,revision:value.revision,label:value.label,provider:value.provider,locator:value.locator,recursive:value.recursive,all_initiatives:value.all_initiatives,initiative_ids:[...value.initiative_ids]}:emptyFolder();setDraft(null);setFolder(next);setFolderBaseline(JSON.stringify(next));setError('');}
 function choose(id){if(!canLeave())return;setDraft(null);setFolder(null);setSelected(id);setError('');}
 async function save(event,kind){
  event.preventDefault();setBusy(true);setError('');setMessage('');
  try{
   const saved=await api.post(API+(kind==='initiative'?'initiative_save':'initiative_folder_save'),kind==='initiative'?draft:folder,opts());
   setDraft(null);setFolder(null);onDirtyChange(false);
   if(kind==='initiative')setSelected(saved.id);
   setMessage('Saved. No source was moved, read or published.');
   await load();await onChanged();
  }catch(e){setError(e.message+' If the save timed out, reload the saved list before trying again. Your edit stays here unless the save was confirmed.');}
  finally{setBusy(false);}
 }
 const field=(label,value,onChange,props={})=>{const id=prefix+'-'+label.replace(/\W+/g,'-');return h('div',{className:'pi-field'},h('label',{htmlFor:id},label),h('input',{id,value,onChange:e=>onChange(e.target.value),...props}));};
 const check=(label,checked,onChange,props={})=>h('label',{className:'pi-choice'},h('input',{type:'checkbox',checked,onChange:e=>onChange(e.target.checked),...props}),label);
 const button=(label,onClick,props={})=>h('button',{type:'button',disabled:busy,onClick,...props},label);
 if(!view)return h('section',{className:'pb-card',role:error?'alert':'status'},error||'Loading initiatives...',error&&button('Retry',()=>load().then(()=>setError('')).catch(e=>setError(e.message))));
 const current=view.initiatives.find(i=>i.id===selected),topics=new Map(view.topics.map(t=>[t.id,t])),
  available=view.topics.filter(t=>t.status!=='archived'),
  selectedFolders=current?view.folders.filter(f=>current.folder_ids.includes(f.id)):[];
 return h('section',{className:'pi','aria-label':'Initiatives'},h('style',{},css),
  h('div',{className:'pb-row pb-between'},h('h2',{},'Initiatives'),h('div',{className:'pb-row'},button('New initiative',()=>edit(null),{className:'pb-primary'}),button('Link a folder',()=>editFolder(null)))),
  h('p',{className:'pb-muted'},'Organize work by purpose. Keep its storage and its topics as separate links.'),
  h('div',{className:'pi-meaning','aria-label':'How the structure works'},
   h('div',{},h('strong',{},'Initiative = why'),h('p',{},'The goal and the reason for your work.')),
   h('div',{},h('strong',{},'Folder = where'),h('p',{},'A folder or subfolder can serve several initiatives, or all.')),
   h('div',{},h('strong',{},'Topic = what'),h('p',{},'A topic can link to several initiatives. It is not a folder.'))),
  error&&h('p',{className:'pb-error',role:'alert'},error),message&&h('p',{className:'pb-notice',role:'status'},message),
  !draft&&!folder&&h(MappingPanel,{api,mapping:view.mapping,initiatives:view.initiatives,initialInitiative:initialSelected,onOpenTopic,onDirtyChange:setMappingDirty,onChanged:async()=>{await load();await onChanged();}}),
  h('div',{className:'pi-layout'},h('aside',{className:'pb-card','aria-label':'Saved initiatives'},
   view.initiatives.length?view.initiatives.map(i=>button(i.title,()=>choose(i.id),{key:i.id,className:'pi-item','aria-pressed':selected===i.id})):h('p',{},'No initiatives yet. Create one with a clear reason.'),
   h('p',{className:'pb-muted'},'Draft maps are not imported or approved automatically.')),
  h('div',{},draft?h('form',{className:'pb-card','aria-label':'Edit initiative',onSubmit:e=>save(e,'initiative')},
   h('h3',{},draft.id?'Edit initiative':'New initiative'),
   field('Initiative name',draft.title,title=>setDraft({...draft,title}),{required:true,maxLength:200}),
   h('div',{className:'pi-field'},h('label',{htmlFor:prefix+'-why'},'Why do I do this work?'),h('textarea',{id:prefix+'-why',value:draft.why,onChange:e=>setDraft({...draft,why:e.target.value}),required:true,maxLength:6000})),
   h('div',{className:'pi-field'},h('label',{htmlFor:prefix+'-status'},'Initiative status'),h('select',{id:prefix+'-status',value:draft.status,onChange:e=>setDraft({...draft,status:e.target.value})},...['draft','active','paused','done','archived'].map(s=>h('option',{key:s,value:s},s)))),
   h('fieldset',{},h('legend',{},'Linked topics'),
    h('p',{className:'pb-muted'},'Choose topics directly. Folder links never select topics for you.'),
    field('Find a topic',filter,setFilter,{type:'search'}),
    h('div',{className:'pi-picker'},...available.filter(t=>t.title.toLowerCase().includes(filter.toLowerCase())).map(t=>h(React.Fragment,{key:t.id},
     check(t.title,draft.topic_ids.includes(t.id),checked=>setDraft({...draft,topic_ids:toggle(draft.topic_ids,t.id,checked)}))))),
    ...draft.topic_ids.filter(id=>!available.some(t=>t.id===id)).map(id=>h('div',{key:id},check((topics.get(id)?.title||id)+' (unavailable; review link)',true,()=>setDraft({...draft,topic_ids:draft.topic_ids.filter(t=>t!==id)}))))),
   h('div',{className:'pb-row'},h('button',{type:'submit',className:'pb-primary',disabled:busy},'Save initiative'),button('Cancel edit',()=>{if(canLeave())setDraft(null);})))
  :folder?h('form',{className:'pb-card','aria-label':'Edit folder link',onSubmit:e=>save(e,'folder')},
   h('h3',{},folder.id?'Edit shared folder link':'Link a folder'),
   field('Folder label',folder.label,label=>setFolder({...folder,label}),{required:true,maxLength:200}),
   h('div',{className:'pi-field'},h('label',{htmlFor:prefix+'-provider'},'Folder type'),h('select',{id:prefix+'-provider',value:folder.provider,onChange:e=>setFolder({...folder,provider:e.target.value,locator:''})},...['local','artifact','artifact_library','sharepoint','onedrive'].map(s=>h('option',{key:s,value:s},s==='artifact_library'?'Crew library folder':s)))),
   folder.provider==='artifact_library'?h('div',{className:'pi-field'},h('label',{htmlFor:prefix+'-library-folder'},'Crew library folder'),
    h('select',{id:prefix+'-library-folder',required:true,value:folder.locator,onChange:e=>{const value=(view.library_folders||[]).find(f=>f.id===e.target.value);setFolder({...folder,locator:e.target.value,label:folder.label||value?.label||''});}},
     h('option',{value:''},'Choose a captured library folder'),...(view.library_folders||[]).map(f=>h('option',{key:f.id,value:f.id},f.label))))
    :field('Folder location',folder.locator,locator=>setFolder({...folder,locator}),{required:true,maxLength:3000,placeholder:folder.provider==='artifact'?'artifact-folder-slug':folder.provider==='local'?'/absolute/folder/path':'https://tenant.sharepoint.com/sites/site/Documents/folder'}),
   h('p',{className:'pb-muted'},'Use an absolute path, an artifact folder slug, or a direct folder URL. SharePoint and OneDrive URLs must not contain a query or a sharing token.'),
   check('Include subfolders',folder.recursive,recursive=>setFolder({...folder,recursive})),
   h('fieldset',{},h('legend',{},'Participating initiatives'),
    check('All initiatives, including future ones',folder.all_initiatives,all_initiatives=>setFolder({...folder,all_initiatives,initiative_ids:[]})),
    !folder.all_initiatives&&view.initiatives.map(i=>h(React.Fragment,{key:i.id},check(i.title,folder.initiative_ids.includes(i.id),checked=>setFolder({...folder,initiative_ids:toggle(folder.initiative_ids,i.id,checked)})))),
    !folder.all_initiatives&&h('small',{},'Choose none to keep this folder link unassigned.')),
   h('p',{className:'pb-notice'},'Editing this shared link affects every listed initiative. This does not change source access or start a folder scan.'),
   h('div',{className:'pb-row'},h('button',{type:'submit',className:'pb-primary',disabled:busy},'Save folder link'),button('Cancel edit',()=>{if(canLeave())setFolder(null);})))
  :current?h('article',{className:'pb-card','aria-label':'Initiative details'},
   h('div',{className:'pb-row pb-between'},h('h3',{},current.title),button('Edit initiative',()=>edit(current))),
   h('small',{},current.status),h('h4',{},'Why'),h('p',{style:{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}},current.why),
   h('p',{},current.item_count+' distinct captured sources across folder matches and topic links. Overlap counts once.'),
   h('h4',{},'Linked topics'),
   current.topic_ids.length?current.topic_ids.map(id=>{const t=topics.get(id),unavailable=current.unavailable_topic_ids.includes(id);return h('div',{key:id,className:'pi-topic'},h('span',{},t?.title||id,unavailable?' (unavailable; review link)':''),!unavailable&&button('Open topic',()=>onOpenTopic(id)));}):h('p',{className:'pb-muted'},'No direct topic links yet.'),
   h('h4',{},'Participating folders'),
   selectedFolders.length?selectedFolders.map(f=>h('p',{key:f.id},h('strong',{},f.label),h('br'),h('code',{},f.locator),h('br'),h('small',{},f.all_initiatives?'Shared by all initiatives':f.initiative_ids.length+' linked initiatives'))):h('p',{className:'pb-muted'},'No folder links yet.'))
  :h('div',{className:'pb-card'},h('h3',{},'Select an initiative'),h('p',{},'Review its reason, its folders and its direct topic links.')))),
  h('section',{className:'pb-card','aria-label':'Shared folder links'},h('h3',{},'Folder links'),
   h('p',{className:'pb-muted'},view.coverage_note),
   view.folders.length?h('ul',{className:'pb-list'},...view.folders.map(f=>h('li',{key:f.id},
    h('div',{className:'pb-row pb-between'},h('strong',{},f.label),button('Edit folder '+f.label,()=>editFolder(f))),
    h('p',{},h('code',{},f.locator)),h('small',{},f.provider+' / '+(f.recursive?'with subfolders':'direct children only')+' / '+f.item_count+' captured matches'),
    h('p',{},f.all_initiatives?'All initiatives, including future ones':f.initiative_ids.map(id=>view.initiatives.find(i=>i.id===id)?.title||'Unavailable initiative').join(', ')||'Unassigned')))):h('p',{},'No folder links yet.')));
}
