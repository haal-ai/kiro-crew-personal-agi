import React from 'react';
const h=React.createElement,n=value=>Number(value||0).toLocaleString('en-GB');

export function LibraryLocation({item}){
 if(item.kind!=='artifact'||!item.key?.startsWith('artifact:'))return null;
 const value=item.location;
 if(!value)return h('small',{className:'pb-muted'},'Library folder position has not been checked.');
 const label=Array.isArray(value.lineage)?value.lineage.map(r=>r.name).join(' / ')||'Unfiled':'Folder ancestry not confirmed';
 return h('div',{className:'pb-provenance','aria-label':'Artifact library location'},
  h('small',{},'Library folder: ',h('a',{href:value.folder_id?'/artifacts?folder='+encodeURIComponent(value.folder_id):'/artifacts',target:'_blank',rel:'noreferrer'},label)),
  item.location_history?.length>1&&h('details',{},h('summary',{},'Previous folder positions'),
   h('ul',{},...item.location_history.map((r,index)=>h('li',{key:index},r.observed_at+' / '+
    (r.location.lineage?.map(f=>f.name).join(' / ')||(r.location.folder_id?'Ancestry not confirmed':'Unfiled')))))));
}

export default function KnowledgeStatus({state,onReview}){
 const counts=state.evidence_counts,mapping=state.initiative_status;
 const linked=new Set((state.clusters||[]).filter(c=>c.source==='topic-pages'&&c.status!=='archived').flatMap(c=>c.item_ids||[]));
 const waiting=(state.items||[]).filter(i=>i.status!=='archived'&&['artifact','repository_excerpt'].includes(i.kind)&&!linked.has(i.id));
 const gaps=(state.coverage||[]).filter(c=>['partial','unavailable'].includes(c.status));
 if(!counts&&!mapping)return null;
 return h('section',{className:'pb-card','aria-label':'Knowledge coverage and review'},
  h('h3',{},'Coverage and review'),
  h('p',{className:'pb-muted'},'Available pages, source coverage and initiative mapping are different states.'),
  h('div',{className:'pb-grid'},
   counts&&h('div',{},h('h4',{},'Source coverage'),
    h('p',{},n(counts.in_topics)+' sources linked to topics.'),
    h('p',{},typeof counts.eligible_not_in_topics!=='number'?'Topic coverage has not loaded yet.':
     counts.eligible_not_in_topics?n(counts.eligible_not_in_topics)+' eligible sources are not linked to a topic.':'All currently eligible sources have a topic link.'),
    typeof counts.topics_needing_refresh==='number'&&h('p',{},n(counts.topics_needing_refresh)+' topic pages are marked for an update.'),
    typeof counts.artifact_locations_total==='number'&&h('p',{},n(counts.artifact_locations_known)+' of '+n(counts.artifact_locations_total)+' Crew artifact folder positions are saved.'),
    gaps.length>0&&h('details',{className:'pb-coverage'},h('summary',{},'Collection checks with gaps: '+n(gaps.length)),
     h('p',{className:'pb-muted'},'These are the last saved collection checks. A ready topic page does not mean that every source was captured.'),
     h('ul',{className:'pb-list',style:{overflowWrap:'anywhere'}},...gaps.map((c,index)=>h('li',{key:index},(c.source||'Source')+': '+(c.detail||c.status))))),
    waiting.length>0&&h('details',{},h('summary',{},n(waiting.length)+' documents waiting for a topic'),
     h('p',{className:'pb-muted'},'These saved documents have no topic yet. Update now checks for matches. Uncertain matches are not forced.'),
     h('ul',{className:'pb-list'},...waiting.slice(0,30).map(i=>h('li',{key:i.id},
      /^\/artifacts\//.test(i.url||'')?h('a',{href:i.url,target:'_blank',rel:'noreferrer'},i.title):h('span',{},i.title),
      h(LibraryLocation,{item:i})))),waiting.length>30&&h('small',{},'Showing the first 30 documents.')),
    h('small',{},'A topic link does not prove that the full source has been read or checked.')),
   mapping&&h('div',{},h('h4',{},'Initiative mapping'),
    h('p',{},n(mapping.total)+' initiatives; '+n(mapping.draft)+' still in draft.'),
    h('p',{},n(mapping.pending)+' candidate links await review.'),
    h('p',{},n(mapping.topic_links)+' saved topic links; '+n(mapping.folder_links)+' saved folder links.'),
    mapping.unmapped>0&&h('small',{style:{display:'block',marginBottom:10}},n(mapping.unmapped)+' initiatives have no current topic or folder link.'),
    h('button',{type:'button',onClick:onReview},'Review mappings'))));
}
