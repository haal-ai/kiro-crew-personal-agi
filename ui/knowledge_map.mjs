// Graphical view of Library.view(): no search, inference, storage or network calls.
const list=value=>Array.isArray(value)?value:[];
const text=value=>typeof value==='string'?value:'';
const unique=values=>[...new Set(values)];
const short=(value,size=180)=>text(value).length>size?text(value).slice(0,size)+'…':text(value);
const safeURL=value=>{
  if(typeof value!=='string'||!value)return null;
  if(value.startsWith('/')&&!value.startsWith('//')&&!value.includes('\\'))return value;
  try{const u=new URL(value);return ['https:','http:'].includes(u.protocol)&&!u.username&&!u.password?value:null;}catch{return null;}
};
const latest=source=>list(source?.versions).at(-1)||{};
function materialType(source){
  const kind=text(source?.kind),media=text(latest(source).media_type);
  for(const value of [kind,media]){
    if(['memory','memory_excerpt'].includes(value))return 'Memory';
    if(['video','audio','recording'].includes(value))return value==='video'?'Video':'Recording';
    if(['presentation','slides','deck','pptx'].includes(value))return 'Presentation';
    if(['code','code_reference','repository','repo'].includes(value))return 'Code';
    if(['study','research','research_study'].includes(value))return 'Study';
    if(['transcript','meeting_transcript'].includes(value))return 'Transcript';
    if(['meeting','meeting_minutes','minutes'].includes(value))return 'Meeting';
    if(['knowledge','knowledge_excerpt'].includes(value))return 'Knowledge';
  }
  return kind==='note'?'Note':'Document';
}
function evidence(source){
  const v=latest(source);
  if(source?.withdrawn)return 'Withdrawn';
  if(['video','audio','recording'].includes(v.media_type)||['video','audio','recording'].includes(source?.kind)){
    return /transcript/.test(v.evidence_level||'')&&text(v.text).trim()?'Transcript retrieved':'Reference only';
  }
  return text(v.text).trim()?'Text snapshot':'Reference only';
}
function sourceNode(source,subject){
  const v=latest(source),withdrawn=source.withdrawn===true;
  return {id:'source:'+source.id,nativeId:source.id,type:'source',title:text(source.title)||'Untitled material',
    category:materialType(source),status:withdrawn?'Withdrawn':evidence(source),stale:withdrawn,withdrawn,
    why:'Linked source, not a verified conclusion. Explicitly linked to “'+subject.title+'” so you can use it as material for this subject. This association does not prove a semantic relationship or a code change.',
    url:safeURL(v.url),sourceUri:safeURL(v.native_source_uri),date:v.source_timestamp||v.captured||source.updated||null,
    originSession:v.origin_session||null,nativeSourceId:v.native_id||v.slug||null,
    version:v.version??null,nativeVersion:v.artifact_version??null,evidenceLevel:v.evidence_level||null,
    excerpt:withdrawn||evidence(source)==='Reference only'?'':short(v.text,1000),raw:source};
}
export function buildKnowledgeMap(state={},subjectId=''){
  const subjects=list(state.subjects),sources=list(state.sources),globalRuns=list(state.runs);
  const bySource=new Map(sources.map(s=>[s.id,s])),bySubject=new Map(subjects.map(s=>[s.id,s]));
  for(const s of subjects)for(const m of list(s.materials))if(!bySource.has(m.id))bySource.set(m.id,m);
  const materials=s=>Array.isArray(s.materials)?s.materials:list(s.sources).map(id=>bySource.get(id)).filter(Boolean);
  const runsFor=s=>Array.isArray(s.runs)?s.runs:globalRuns.filter(r=>r.subject_id===s.id||list(r.sources).some(c=>list(s.sources).includes(c.id)));
  const cite=ref=>{
    const source=bySource.get(ref?.id),version=list(source?.versions).find(v=>v.version===ref?.version);
    return {id:ref?.id||null,version:ref?.version??null,title:source?.title||'Unavailable source',url:safeURL(version?.url),
      current:!!source&&!source.withdrawn&&latest(source).version===ref?.version,available:!!version&&!source?.withdrawn,
      label:(source?.title||'Unavailable source')+(ref?.version!=null?' · snapshot '+ref.version:'')};
  };
  const countsFor=s=>{
    const ms=materials(s),rs=runsFor(s).filter(r=>list(r.outputs).length),types={};
    for(const m of ms){const kind=materialType(m);types[kind]=(types[kind]||0)+1;}
    return {materials:ms.length,types,outputs:rs.length,adopted:rs.filter(r=>r.decision==='approved'&&!r.stale&&list(r.sources).every(c=>cite(c).current)).length,
      revisit:list(s.revisit).length,withdrawn:ms.filter(m=>m.withdrawn).length};
  };
  const nextActionFor=s=>{
    const active=materials(s).filter(m=>!m.withdrawn);
    if(!active.length)return {kind:'discover',label:'Find related material',description:'Find a small set of relevant items in your personal library. Suggested; not linked yet. You choose what to link.',subjectId:s.id};
    const synthesis=runsFor(s).some(r=>r.subject_id===s.id&&r.workflow?.id==='consolidate'&&list(r.outputs).length&&!r.stale&&list(r.sources).every(c=>cite(c).current));
    if(!synthesis)return {kind:'understand',label:'Understand this subject',description:'Use the linked sources to draft an explanation of how this subject fits together. The result will be proposed for your review.',subjectId:s.id};
    return null;
  };
  const overview=subjects.map(s=>{
    const reviewCount=runsFor(s).filter(r=>list(r.outputs).length&&!r.stale&&r.decision==='proposed').length+
      unique(list(s.relations).filter(r=>r.state==='proposed').map(r=>r.id)).length+
      list(s.propositions).filter(p=>['proposed','proposal'].includes(p.state)).length;
    return {id:s.id,title:text(s.title)||'Untitled subject',purpose:text(s.purpose),counts:countsFor(s),reviewCount,
      nextStep:!materials(s).some(m=>!m.withdrawn)?'Find related material':reviewCount?'Review '+reviewCount+' suggestion'+(reviewCount===1?'':'s'):nextActionFor(s)?.label||'Explore linked material',raw:s};
  });
  const relationRecords=new Map();
  for(const s of subjects)for(const r of list(s.relations))if(r.id&&!relationRecords.has(r.id))relationRecords.set(r.id,r);
  const relations=[...relationRecords.values()].filter(r=>r.from!==r.to&&bySubject.has(r.from)&&bySubject.has(r.to)).map(r=>{
    const citations=list(r.citations).map(cite),stale=r.state==='needs_refresh'||citations.some(c=>!c.current);
    return {...r,citations,evidenceBacked:citations.length>0&&citations.every(c=>c.available),stale,
      status:stale?'Needs refresh':['approved','adopted','accepted'].includes(r.state)?'Adopted':r.state==='dismissed'?'Dismissed':'Proposed'};
  });
  const subject=bySubject.get(subjectId);
  if(!subject)return {mode:'overview',overview,relations,focus:null,empty:subjects.length===0};
  const nodes=materials(subject).map(s=>sourceNode(s,subject));
  const outputs=runsFor(subject).filter(r=>list(r.outputs).length).map(r=>{
    const citations=list(r.sources).map(cite),stale=r.stale===true||citations.some(c=>!c.current);
    const direct=r.subject_id===subject.id;
    return {id:'run:'+r.id,nativeId:r.id,type:'run',title:text(r.workflow?.name)||'Derived output',category:'Output',
      status:stale?'Needs refresh':r.decision==='approved'?'Adopted':r.decision==='superseded'?'Superseded':'Proposed',stale,
      why:direct?'Created for this subject from the cited source snapshots.':'Listed here because this run uses material linked to the subject; this is source overlap, not a semantic claim.',
      citations,date:r.updated||r.created||null,originSession:list(r.outputs).at(-1)?.slot||null,
      excerpt:short(list(r.outputs).at(-1)?.text,1000),raw:r};
  });
  const related=relations.filter(r=>r.from===subject.id||r.to===subject.id).map(r=>{
    const targetId=r.from===subject.id?r.to:r.from,target=bySubject.get(targetId);
    return {id:'relation:'+r.id,nativeId:targetId,type:'relation',title:target.title,category:'Related subject',
      fromTitle:bySubject.get(r.from).title,toTitle:bySubject.get(r.to).title,
      status:r.status,stale:r.stale,why:text(r.reason)||'No recorded explanation.',citations:r.citations,
      evidenceBacked:r.evidenceBacked,date:r.created||null,raw:r,target};
  });
  const propositions=list(subject.propositions).filter(p=>p.state!=='superseded').map(p=>{
    const citations=list(p.citations).map(cite),stale=citations.some(c=>!c.current);
    return {...p,id:'proposition:'+p.id,nativeId:p.id,type:'proposition',title:short(p.text,90),
      category:text(p.category)||'Proposition',status:stale?'Needs refresh':p.state==='approved'?'Adopted':'Proposed',stale,citations,
      why:'Recorded '+(p.category||'proposition')+' using material linked to this subject. '+text(p.text),raw:p};
  });
  const center={id:'subject:'+subject.id,nativeId:subject.id,type:'subject',title:subject.title,category:'Subject',
    status:subject.understanding&&!subject.understanding.stale?'Adopted synthesis':'Developing understanding',
    why:text(subject.purpose)||'Your explicitly selected subject and its linked material.',date:subject.updated||subject.created||null,raw:subject};
  const edges=[...nodes.map(n=>({from:n.id,to:center.id,type:'association',label:'Linked material'})),
    ...outputs.map(n=>({from:center.id,to:n.id,type:'derivation',label:n.raw.subject_id===subject.id?'Subject output':'Shared input',citations:n.citations})),
    ...related.map(n=>({from:center.id,to:n.id,type:n.evidenceBacked?'cited-relation':'unavailable-evidence',label:n.evidenceBacked?'Cited relationship':'Evidence unavailable',citations:n.citations}))];
  return {mode:'focus',overview,relations,empty:false,focus:{subject:center,materials:nodes,outputs,related,propositions,
    revisit:list(subject.revisit),counts:countsFor(subject),nextAction:nextActionFor(subject),edges}};
}

export function proposalReviewDetails(node){
  if(!node||!['relation','run','proposition'].includes(node.type))return null;
  const relation=node.type==='relation';
  return {kind:node.type,id:node.raw?.id||null,status:node.status,
    proposed:node.status==='Proposed',adopted:node.status==='Adopted',
    heading:relation?'Proposed relationship':node.type==='run'?'Proposed output':'Proposed '+(node.category||'item'),
    proposal:relation?node.fromTitle+' → '+node.toTitle:node.title,
    reason:node.why,
    whatWouldChange:relation?'Adopting would record your acceptance of this connection in your library. Original documents stay unchanged; nothing is published.':
      node.type==='run'?'Adopting would record your acceptance of this output in your library. It would not independently verify its source claims or publish anything.':
      node.category==='action'?'Adopting would record your acceptance of this suggested action. It would not execute the action or file it elsewhere.':
      'Adopting would record this suggestion as accepted in your library. It would not independently verify the statement or change the original sources.',
    expectedFromYou:'Check the reason and citations. Adopt if you agree, or keep it for later.',
    adoptLabel:relation?'Adopt this relationship':node.type==='run'?'Adopt this output':'Adopt this suggestion',
    adoptionBlocked:node.stale===true||(relation&&!node.evidenceBacked),citations:list(node.citations)};
}

export function ProposalReviewPanel({node,onReviewProposal}){
  const React=globalThis.__kirocrew_modules?.react || globalThis.window?.__kirocrew_modules?.react;
  if(!React)throw new Error('ProposalReviewPanel requires host React.');
  const h=React.createElement,[pending,setPending]=React.useState(false),[notice,setNotice]=React.useState('');
  const review=proposalReviewDetails(node);
  if(!review)return null;
  const enabled=typeof onReviewProposal==='function';
  async function request(action){
    if(!enabled||pending||action==='adopt'&&review.adoptionBlocked)return;
    setPending(true);setNotice('Sending your review request…');
    try{await onReviewProposal({kind:review.kind,id:review.id,action,record:node.raw});setNotice(action==='later'?'Keep-for-later request sent. The parent view must confirm any saved change.':'Review request sent. The status stays unchanged until the parent confirms it with refreshed data.');}
    catch{setNotice('Review request failed. This proposal has not changed.');}
    finally{setPending(false);}
  }
  return h('section',{className:'km-review','aria-label':'Proposal review'},
    h('strong',{},review.adopted?'Adopted: already accepted by you':review.proposed?review.heading:'Review status: '+review.status),
    h('h3',{className:'km-review-proposal'},review.proposal),
    h('h4',{},'Why this is suggested'),h('p',{},review.reason),
    h('h4',{},'Supporting evidence'),review.citations.length?h('ul',{},...review.citations.map((c,i)=>h('li',{key:i},c.url?h('a',{href:c.url,target:'_blank',rel:'noopener noreferrer'},c.label):c.label,!c.current?' · needs checking':''))):h('p',{},'No supporting citation is available.'),
    !review.adopted&&h(React.Fragment,{},h('h4',{},'What would change'),h('p',{},review.whatWouldChange),
      h('h4',{},'What is expected from you'),h('p',{},review.expectedFromYou),
      review.adoptionBlocked&&h('p',{},'Refresh the evidence before adopting this item.'),
      !enabled&&h('p',{className:'km-sub'},'Read-only here. Open the parent review workflow to record your decision.'),
      h('div',{className:'km-meta km-review-actions'},h('button',{type:'button',className:'km-btn',disabled:!enabled||pending||review.adoptionBlocked||!review.proposed,onClick:()=>request('adopt')},review.adoptLabel),
        node.type==='relation'&&h('button',{type:'button',className:'km-btn',disabled:!enabled||pending||!review.proposed,onClick:()=>request('dismiss')},'Dismiss this relationship'),
        h('button',{type:'button',className:'km-btn',disabled:!enabled||pending,onClick:()=>request('later')},'Keep for later'))),
    notice&&h('p',{role:'status'},notice));
}

const CSS=`
.km{container-type:inline-size;color:var(--text);font-family:inherit;min-width:0;--km-accent:var(--accent,#7c3aed);--km-ok:var(--ok,#047857);--km-warn:var(--warning,#a16207)}
.km *{box-sizing:border-box}.km button{font:inherit;color:inherit;cursor:pointer}.km button:focus-visible,.km a:focus-visible,.km summary:focus-visible{outline:3px solid var(--km-accent);outline-offset:3px}.km button:disabled{opacity:.5;cursor:default}
.km-head,.km-toolbar,.km-legend,.km-meta{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.km-head{justify-content:space-between;margin-bottom:15px}.km h2,.km h3,.km p{margin:0}.km h2{font-size:19px;line-height:1.3}.km-sub{font-size:12px;color:var(--muted);margin-top:4px!important;line-height:1.5}.km-tag{display:inline-flex;align-items:center;gap:4px;font-size:10px;line-height:1.4;padding:3px 7px;border-radius:20px;border:1px solid var(--border);color:var(--muted)}
.km-review h4{font-size:11px;margin:14px 0 3px}.km-review>strong{font-size:12px;color:var(--km-accent)}.km-review .km-review-proposal{font-size:14px;font-weight:600}.km-state-legend{display:flex;gap:12px;flex-wrap:wrap;margin:0 0 15px;font-size:11px;line-height:1.5;color:var(--muted)}.km-state-legend strong{color:var(--text)}
.km-review-actions{position:sticky;bottom:0;background:var(--card,var(--bg));padding:10px 0 3px;border-top:1px solid var(--border);z-index:2}
.km-next{border:1px solid var(--border);border-radius:12px;background:var(--card,var(--bg));padding:15px;margin:0 0 16px;display:flex;gap:16px;align-items:center;justify-content:space-between}.km-next strong{font-size:13px}.km-next p{font-size:12px;line-height:1.6;margin-top:5px;color:var(--muted)}.km-next .km-btn{flex-shrink:0;border-color:var(--km-accent);color:var(--km-accent)}.km-map.km-map-empty{grid-template-rows:auto;min-height:210px;align-items:center}.km-map-empty .km-center{grid-row:1;grid-column:1/-1;max-width:440px;justify-self:center;width:100%}
.km-btn{border:1px solid var(--border);background:var(--card,var(--bg));border-radius:20px;padding:6px 12px;font-size:12px!important}.km-btn[aria-pressed=true]{color:var(--km-accent);border-color:var(--km-accent);background:color-mix(in srgb,var(--km-accent) 10%,transparent)}
.km-overview{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,245px),1fr));gap:14px}.km-cluster{text-align:left;background:var(--card,var(--bg));border:1px solid var(--border);border-radius:14px;padding:16px;min-height:190px;display:flex;flex-direction:column;gap:12px;min-width:0}.km-cluster:hover,.km-node:hover{border-color:var(--km-accent)}.km-cluster h3{font-size:16px;line-height:1.35;overflow-wrap:anywhere}.km-cluster-count{font-size:27px;font-weight:650;line-height:1}.km-cluster-count small{font-size:11px;font-weight:400;color:var(--muted);padding-left:7px}.km-cluster-types{display:flex;flex-wrap:wrap;gap:6px}.km-cluster-bottom{margin-top:auto;display:flex;justify-content:space-between;gap:6px;color:var(--muted);font-size:11px}.km-empty{padding:28px;border:1px dashed var(--border);border-radius:12px;color:var(--muted);line-height:1.6;font-size:13px}.km-relation-strip{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0}.km-relation-strip button{max-width:100%;text-align:left;overflow-wrap:anywhere;font-size:11px}
.km-layout{display:grid;grid-template-columns:minmax(0,1fr) 270px;gap:16px;align-items:start}.km-map{position:relative;display:grid;grid-template-columns:minmax(0,1fr) minmax(145px,.85fr) minmax(0,1fr);grid-template-rows:240px 240px;column-gap:34px;row-gap:16px;min-height:496px}.km-wires{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:0;overflow:visible}.km-wires path{fill:none;stroke:var(--border);stroke-width:2;vector-effect:non-scaling-stroke}.km-wires .km-wire-relation{stroke:var(--km-accent);stroke-dasharray:5 5}.km-wires .km-wire-output{stroke:var(--km-ok)}.km-wires text{font-size:10px;fill:var(--muted);paint-order:stroke;stroke:var(--bg);stroke-width:5px;stroke-linejoin:round}
.km-group,.km-center{position:relative;z-index:1;min-width:0}.km-group{background:var(--card,var(--bg));border:1px solid var(--border);border-radius:12px;padding:12px;display:flex;flex-direction:column;gap:8px;overflow:auto}.km-group h3{font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);display:flex;justify-content:space-between;gap:4px}.km-materials{grid-column:1;grid-row:1/3}.km-outputs{grid-column:3;grid-row:1}.km-related{grid-column:3;grid-row:2}.km-center{grid-column:2;grid-row:1/3;align-self:center;border:2px solid var(--km-accent);border-radius:18px;background:var(--card,var(--bg));box-shadow:0 0 0 7px color-mix(in srgb,var(--km-accent) 7%,transparent);padding:17px 12px;text-align:center;overflow-wrap:anywhere}.km-center h3{font-size:17px;line-height:1.3;margin:9px 0 12px}.km-center .km-tag{justify-content:center}.km-center small{font-size:11px;line-height:1.6;color:var(--muted)}.km-center button{width:100%;border:0;background:none;padding:0;text-align:center}.km-center-mark{font-size:27px;color:var(--km-accent)}
.km-node{display:flex;align-items:flex-start;gap:9px;border:1px solid var(--border);background:var(--bg);border-radius:9px;padding:10px;text-align:left;width:100%;min-width:0}.km-node[aria-pressed=true]{border-color:var(--km-accent);box-shadow:0 0 0 1px var(--km-accent)}.km-node-copy{min-width:0;flex:1}.km-node-title{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;font-size:12px;line-height:1.4;font-weight:550;overflow-wrap:anywhere}.km-node small{display:block;font-size:10px;color:var(--muted);margin-top:5px;line-height:1.4}.km-icon{height:26px;width:26px;flex-shrink:0;border-radius:7px;background:color-mix(in srgb,var(--km-accent) 9%,transparent);color:var(--km-accent);display:grid;place-items:center;font-size:12px;font-weight:650}.km-node[data-stale=true] .km-icon{color:var(--km-warn)}.km-status{color:var(--muted)}.km-status[data-status=Adopted]{color:var(--km-ok)}.km-status[data-status="Needs refresh"],.km-status[data-status=Withdrawn]{color:var(--km-warn)}.km-group-empty{font-size:12px;line-height:1.6;color:var(--muted);padding:8px 0}.km-more{font-size:11px!important;margin-top:auto;align-self:flex-start}.km-legend{font-size:11px;color:var(--muted);gap:14px;margin-top:15px;line-height:1.5}.km-line{display:inline-block;width:24px;border-top:2px solid var(--border);margin-right:5px;vertical-align:middle}.km-line.derived{border-color:var(--km-ok)}.km-line.related{border-color:var(--km-accent);border-top-style:dashed}
.km-detail{border:1px solid var(--border);border-radius:12px;background:var(--card,var(--bg));padding:16px;min-width:0;max-height:550px;overflow:auto}.km-detail h3{font-size:15px;line-height:1.4;margin:9px 0;overflow-wrap:anywhere}.km-detail p{font-size:12px;line-height:1.6;margin:10px 0;white-space:pre-wrap;overflow-wrap:anywhere}.km-detail dl{font-size:11px;line-height:1.6}.km-detail dt{color:var(--muted);margin-top:9px}.km-detail dd{margin:1px 0;overflow-wrap:anywhere}.km-detail a{color:var(--km-accent);overflow-wrap:anywhere}.km-detail ul{padding-left:17px;font-size:11px;line-height:1.6}.km-detail .km-excerpt{border-left:2px solid var(--border);padding-left:10px;color:var(--muted);max-height:180px;overflow:auto}.km-list{margin-top:16px;border-top:1px solid var(--border);padding-top:12px;font-size:12px}.km-list summary{cursor:pointer;color:var(--muted)}.km-list ul{padding-left:18px;display:grid;gap:7px}.km-list button{background:none;border:0;color:var(--km-accent);text-align:left;padding:3px;overflow-wrap:anywhere}.km-cues{display:flex;gap:6px;flex-wrap:wrap;margin-top:14px}.km-cues .km-tag{border-color:color-mix(in srgb,var(--km-warn) 35%,var(--border))}
@container (max-width:1100px){.km-layout{grid-template-columns:minmax(0,1fr)}.km-detail{max-height:310px}.km-map{grid-template-rows:220px 220px;min-height:456px}}
@container (max-width:620px){.km-map{display:flex;flex-direction:column;min-height:0;gap:12px}.km-center{order:-1;align-self:stretch;text-align:left;padding:14px}.km-center button{text-align:left}.km-center h3{font-size:17px;margin:5px 0}.km-center-mark{display:none}.km-group{max-height:350px}.km-wires{display:none}.km-node{min-height:56px}.km-group h3:after{content:'Linked to selected subject';font-size:9px;letter-spacing:0;text-transform:none;font-weight:400}.km-outputs h3:after{content:'Derived from cited inputs'}.km-related h3:after{content:'Recorded relations only'}.km-detail{max-height:380px}.km-head{align-items:flex-start}.km-overview{gap:10px}.km-cluster{min-height:170px}}
@media(prefers-reduced-motion:reduce){.km *{animation:none!important;transition:none!important;scroll-behavior:auto!important}}
@container(max-width:620px){.km-next{align-items:flex-start;flex-direction:column}.km-map.km-map-empty{min-height:0}.km-map-empty .km-center{max-width:none}}
`;

export function KnowledgeMap({subjects=[],subjectId='',sources=[],runs=[],onSelectSubject,onOpenSource,onOpenRun,onRelate,onReviewProposal,onDiscover,onUnderstand}){
  const React=globalThis.__kirocrew_modules?.react || globalThis.window?.__kirocrew_modules?.react;
  if(!React)throw new Error('KnowledgeMap requires the host React module in __kirocrew_modules.react.');
  const h=React.createElement;
  const [overview,setOverview]=React.useState(!subjectId),[localSubjectId,setLocalSubjectId]=React.useState(subjectId),[selected,setSelected]=React.useState(null),[expanded,setExpanded]=React.useState({});
  const [nextPending,setNextPending]=React.useState(false),[nextNotice,setNextNotice]=React.useState('');
  React.useEffect(()=>{setLocalSubjectId(subjectId);setOverview(!subjectId);setSelected(null);setExpanded({});},[subjectId]);
  const model=buildKnowledgeMap({subjects,sources,runs},localSubjectId),focus=model.focus;
  const detail=selected && focus?[focus.subject,...focus.materials,...focus.outputs,...focus.related,...focus.propositions].find(n=>n.id===selected):focus?.subject;
  const showOverview=overview||!focus;
  const unstarted=focus&&!focus.materials.length&&!focus.outputs.length&&!focus.related.length;
  const nextAction=focus?.nextAction;
  const nextHandler=nextAction?.kind==='discover'?onDiscover:onUnderstand;
  const nextSubjectRef=React.useRef(localSubjectId);nextSubjectRef.current=localSubjectId;
  React.useEffect(()=>setNextNotice(''),[localSubjectId,nextAction?.kind]);
  async function requestNext(){
    if(!nextAction||typeof nextHandler!=='function'||nextPending)return;
    setNextPending(true);setNextNotice('Requesting '+nextAction.label.toLowerCase()+'…');
    try{await nextHandler(nextAction.subjectId);if(nextSubjectRef.current===nextAction.subjectId)setNextNotice(nextAction.kind==='discover'?'Discovery requested. Review suggestions in the library; nothing is linked automatically.':'Understanding requested. Any resulting explanation remains proposed until you review it.');}
    catch{if(nextSubjectRef.current===nextAction.subjectId)setNextNotice('The request could not be completed. Your linked material is unchanged.');}
    finally{setNextPending(false);}
  }
  const count=Object.values(model.overview).reduce((n,s)=>n+s.counts.materials,0);
  const button=(label,fn,props={})=>h('button',{type:'button',className:'km-btn',onClick:fn,...props},label);
  const tag=(label,key)=>h('span',{className:'km-tag',key:key||label},label);
  const icon=category=>({Document:'D',Knowledge:'K',Study:'S',Presentation:'P',Video:'▶',Recording:'♪',Code:'</>',Memory:'M',Transcript:'T',Meeting:'M',Note:'N',Output:'↗','Related subject':'↔'}[category]||'•');
  const node=n=>h('button',{type:'button',key:n.id,className:'km-node','data-stale':n.stale||false,'aria-pressed':detail?.id===n.id,onClick:()=>setSelected(n.id)},
    h('span',{className:'km-icon','aria-hidden':true},icon(n.category)),h('span',{className:'km-node-copy'},h('span',{className:'km-node-title'},n.title),h('small',{},n.category+' · ',h('span',{className:'km-status','data-status':n.status},n.status)),n.type==='relation'&&h('small',{},n.evidenceBacked?n.citations.length+' cited source'+(n.citations.length===1?'':'s'):'Evidence unavailable')));
  const group=(name,nodes,cls,empty)=>h('section',{className:'km-group '+cls,'aria-label':name},h('h3',{},name,h('span',{},nodes.length)),...nodes.slice(0,expanded[cls]?nodes.length:cls==='km-materials'?5:2).map(node),!nodes.length&&h('p',{className:'km-group-empty'},empty),nodes.length>(cls==='km-materials'?5:2)&&button(expanded[cls]?'Show fewer':'Show all '+nodes.length,()=>setExpanded(x=>({...x,[cls]:!x[cls]})),{className:'km-btn km-more'}));
  const links=detail?.citations||[];
  const reviewable=detail&&['relation','run','proposition'].includes(detail.type);
  const pane=detail&&h('aside',{className:'km-detail','aria-label':'Selected map item',role:'region','aria-live':'polite'},tag(detail.category),!reviewable&&h('h3',{},detail.title),
    !reviewable&&h('span',{className:'km-status','data-status':detail.status},detail.status),!reviewable&&h('p',{},detail.why),
    reviewable&&h(ProposalReviewPanel,{key:detail.id,node:detail,onReviewProposal}),
    detail.type==='relation'&&list(detail.raw.review_history).length>0&&h('details',{},h('summary',{},'Persisted review history'),h('p',{},'Recorded review state: '+detail.raw.review_state),h('ul',{},...detail.raw.review_history.map((r,i)=>h('li',{key:i},r.action+' · '+(r.at||r.created||r.date||'date unavailable')+(r.rationale?' · '+r.rationale:''))))),
    detail.type==='subject'&&h('div',{className:'km-meta'},tag(focus.counts.materials+' linked material'),tag(focus.counts.outputs+' outputs'),tag(focus.counts.adopted+' adopted')),
    detail.type==='subject'&&focus.revisit.length>0&&h('p',{},focus.revisit.length+' recorded revisit cue'+(focus.revisit.length===1?'':'s')+'. '+short(focus.revisit[0].reason,160)),
    h('dl',{},detail.date&&h(React.Fragment,{},h('dt',{},'Source / output date'),h('dd',{},detail.date)),detail.version!=null&&h(React.Fragment,{},h('dt',{},'Library snapshot'),h('dd',{},detail.version)),detail.nativeVersion!=null&&h(React.Fragment,{},h('dt',{},'Native artifact version'),h('dd',{},detail.nativeVersion)),detail.originSession&&h(React.Fragment,{},h('dt',{},'Origin conversation'),h('dd',{},detail.originSession)),detail.nativeSourceId&&h(React.Fragment,{},h('dt',{},'Native source reference'),h('dd',{},detail.nativeSourceId)),detail.evidenceLevel&&h(React.Fragment,{},h('dt',{},'Recorded evidence level'),h('dd',{},detail.evidenceLevel))),
    detail.url&&h('p',{},h('a',{href:detail.url,target:'_blank',rel:'noopener noreferrer'},'Open native source ↗')),
    detail.sourceUri&&h('p',{},h('a',{href:detail.sourceUri,target:'_blank',rel:'noopener noreferrer'},'Original source ↗')),
    !reviewable&&links.length>0&&h(React.Fragment,{},h('strong',{style:{fontSize:11}},'Cited evidence'),h('ul',{},...links.map((c,i)=>h('li',{key:i},c.url?h('a',{href:c.url,target:'_blank',rel:'noopener noreferrer'},c.label):c.label,!c.current?' · needs checking':'')))),
    detail.excerpt&&h('details',{},h('summary',{},'Read a short excerpt'),h('p',{className:'km-excerpt'},detail.excerpt)),
    detail.type==='source'&&onOpenSource&&button('Inspect linked material',()=>onOpenSource(detail.raw)),
    detail.type==='run'&&onOpenRun&&button('Review this output',()=>onOpenRun(detail.raw)),
    detail.type==='relation'&&button('Focus this subject',()=>{setSelected(null);setLocalSubjectId(detail.nativeId);onSelectSubject?.(detail.nativeId);}));
  return h('section',{className:'km','aria-label':'Knowledge map'},h('style',{},CSS),
    h('div',{className:'km-head'},h('div',{},h('h2',{},showOverview?'Your knowledge, grouped by subject':focus.subject.title),h('p',{className:'km-sub'},showOverview?model.overview.length+' subjects · '+count+' material links · select a cluster to explore':'See what belongs together. Select a card for its evidence and origin.')),
      h('div',{className:'km-toolbar'},button('All subjects',()=>setOverview(true),{'aria-pressed':showOverview}),focus&&button('Subject focus',()=>setOverview(false),{'aria-pressed':!showOverview}),!showOverview&&onRelate&&button('Relate a subject',()=>onRelate({from:focus.subject.nativeId})))),
    h('div',{className:'km-state-legend','aria-label':'Review status legend'},h('span',{},h('strong',{},'Proposed'),': suggested; waiting for your review.'),h('span',{},h('strong',{},'Adopted'),': accepted by you.'),h('span',{},h('strong',{},'Needs refresh'),': evidence changed; check again.')),
    model.empty?h('div',{className:'km-empty'},'Name a subject you want to understand. The next step is a bounded search of your personal library; suggestions stay unlinked until you choose them.'):
    showOverview?h(React.Fragment,{},h('div',{className:'km-overview'},...model.overview.map(s=>h('button',{type:'button',key:s.id,className:'km-cluster',onClick:()=>{setLocalSubjectId(s.id);setOverview(false);setSelected(null);onSelectSubject?.(s.id);}},
      h('h3',{},s.title),h('div',{className:'km-cluster-count'},s.counts.materials,h('small',{},'linked material')),
      h('div',{className:'km-cluster-types'},...Object.entries(s.counts.types).map(([kind,n])=>tag(n+' '+kind,kind))),
      h('div',{className:'km-cluster-bottom'},h('span',{},s.counts.outputs+' outputs · '+s.counts.adopted+' adopted'),h('span',{},s.nextStep+' →'))))),
      model.relations.length>0&&h('div',{className:'km-relation-strip','aria-label':'Recorded subject relationships'},...model.relations.map(r=>button(model.overview.find(s=>s.id===r.from)?.title+' ↔ '+model.overview.find(s=>s.id===r.to)?.title+' · '+r.status,()=>{setLocalSubjectId(r.from);onSelectSubject?.(r.from);setOverview(false);setSelected('relation:'+r.id);},{key:r.id})))):
    h(React.Fragment,{},nextAction&&h('section',{className:'km-next','aria-label':'Next subject action'},h('div',{},h('strong',{},!focus.materials.some(m=>!m.withdrawn)?'Your subject is ready. Find its material next.':'Linked material is ready. Build understanding next.'),h('p',{},nextAction.description),typeof nextHandler!=='function'&&h('p',{},'This action is handled by the main library view; no work has started here.'),nextNotice&&h('p',{role:'status'},nextNotice)),button(nextPending?'Requesting…':nextAction.label,requestNext,{disabled:typeof nextHandler!=='function'||nextPending})),
    h('div',{className:'km-layout'},h('div',{},h('div',{className:'km-map'+(unstarted?' km-map-empty':'')},
      h('svg',{className:'km-wires',viewBox:'0 0 1000 496',preserveAspectRatio:'none','aria-hidden':true},
        focus.materials.length>0&&h(React.Fragment,{},h('path',{d:'M 310 248 H 390'}),h('text',{x:345,y:235,textAnchor:'middle'},'linked')),
        focus.outputs.length>0&&h(React.Fragment,{},h('path',{className:'km-wire-output',d:'M 625 248 C 663 248 655 116 690 116'}),h('text',{x:655,y:182,textAnchor:'middle',transform:'rotate(-90 655 182)'},'derived')),
        focus.related.length>0&&h(React.Fragment,{},h('path',{className:'km-wire-relation',d:'M 625 248 C 663 248 655 380 690 380'}),h('text',{x:655,y:316,textAnchor:'middle',transform:'rotate(-90 655 316)'},'related'))),
      !unstarted&&group('Linked material',focus.materials,'km-materials','No material linked yet. Find related material, then review the suggestions you want to link.'),
      h('div',{className:'km-center'},h('button',{type:'button',onClick:()=>setSelected(focus.subject.id),'aria-pressed':detail?.id===focus.subject.id},h('div',{className:'km-center-mark','aria-hidden':true},'◎'),tag('Subject'),h('h3',{},focus.subject.title),h('small',{},focus.counts.materials+' material · '+focus.counts.outputs+' outputs'),h('div',{style:{marginTop:10}},tag(focus.subject.status)))),
      !unstarted&&group('Derived outputs',focus.outputs,'km-outputs','No synthesis yet. Use “Understand this subject” after linking material; its result will need your review.'),
      !unstarted&&group('Related subjects',focus.related,'km-related','No recorded relationship. Shared words or material do not create a link.')),
      focus.edges.length>0&&h('div',{className:'km-legend','aria-label':'Map legend'},h('span',{},h('i',{className:'km-line'}),'Material association'),h('span',{},h('i',{className:'km-line derived'}),'Derived output'),h('span',{},h('i',{className:'km-line related'}),'Recorded subject relation')),
      h('div',{className:'km-cues'},focus.counts.adopted>0&&tag(focus.counts.adopted+' adopted output'),focus.outputs.some(n=>n.status==='Proposed')&&tag('Proposals need your review'),focus.counts.withdrawn>0&&tag(focus.counts.withdrawn+' withdrawn material'),focus.revisit.length>0&&tag(focus.revisit.length+' recorded revisit cues')),
      focus.propositions.length>0&&h('details',{className:'km-list'},h('summary',{},focus.propositions.length+' recorded questions, decisions and actions'),h('ul',{},...focus.propositions.slice(0,expanded.propositions?focus.propositions.length:4).map(n=>h('li',{key:n.id},h('button',{type:'button',onClick:()=>setSelected(n.id)},n.category+' · '+n.title+' · '+n.status)))),focus.propositions.length>4&&button(expanded.propositions?'Show fewer':'Show all '+focus.propositions.length,()=>setExpanded(x=>({...x,propositions:!x.propositions}))))),pane),
      h('details',{className:'km-list'},h('summary',{},'List alternative: all linked items and relationships'),...[[focus.subject.title,[focus.subject]],['Material',focus.materials],['Outputs',focus.outputs],['Related subjects',focus.related],['Recorded propositions',focus.propositions]].filter(([,nodes])=>nodes.length).map(([label,nodes])=>h('div',{key:label},h('h3',{style:{fontSize:12,marginTop:12}},label),h('ul',{},...nodes.map(n=>h('li',{key:n.id},h('button',{type:'button',onClick:()=>setSelected(n.id)},n.title+' · '+n.category+' · '+n.status)))))))));
}
export default KnowledgeMap;
