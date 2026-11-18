import {test} from 'node:test';
import assert from 'node:assert/strict';
import {buildKnowledgeMap,proposalReviewDetails} from '../ui/knowledge_map.mjs';

const source=(id,title,kind='artifact',media='text')=>({id,title,kind,withdrawn:false,versions:[{version:1,text:'Evidence from '+title,url:'/artifacts/'+id,artifact_version:4,native_id:'native-'+id,origin_session:'dashboard:source',source_timestamp:'2026-10-27',media_type:media,evidence_level:'text_extracted'}]});
const document=source('d','Protocol study'),video=source('v','Demo video','video','video'),memory=source('m','Authorized design recall','memory_excerpt');
const subjects=[{id:'a',title:'Agent architecture',purpose:'Understand the tool loop',sources:['d','v','m'],materials:[document,video,memory],
  relations:[{id:'r',from:'a',to:'b',reason:'Protocol study explains the selected interoperability boundary',state:'proposed',citations:[{id:'d',version:1}],created:'2026-10-28'}],
  runs:[{id:'out',subject_id:'a',workflow:{id:'consolidate',name:'Architecture synthesis'},sources:[{id:'d',version:1}],outputs:[{text:'Proposed understanding',slot:'personal-hub-output'}],decision:'proposed',stale:false,updated:'2026-10-28'}],
  propositions:[{id:'p',category:'question',state:'proposed',text:'Which boundary remains unverified?',citations:[{id:'d',version:1}]}],revisit:[{kind:'question',reason:'Boundary remains open',citations:[{id:'d',version:1}]}]},
  {id:'b',title:'Protocol interoperability',sources:['d'],materials:[document],runs:[],relations:[],propositions:[],revisit:[]}];
const state={subjects,sources:[document,video,memory],runs:[]};

test('empty and unknown focus return a usable overview without fabricated nodes or edges',()=>{
  assert.deepEqual(buildKnowledgeMap(),{mode:'overview',overview:[],relations:[],focus:null,empty:true});
  const model=buildKnowledgeMap(state,'missing');assert.equal(model.mode,'overview');assert.equal(model.focus,null);assert.equal(model.overview.length,2);
});
test('overview counts actual subject material, types, outputs and revisit cues',()=>{
  const model=buildKnowledgeMap(state);
  assert.deepEqual(model.overview[0].counts,{materials:3,types:{Document:1,Video:1,Memory:1},outputs:1,adopted:0,revisit:1,withdrawn:0});
  assert.equal(model.relations.length,1);assert.equal(model.relations[0].status,'Proposed');
});
test('focus links are explicit associations, derivations and recorded cited relations',()=>{
  const f=buildKnowledgeMap(state,'a').focus;
  assert.equal(f.materials.length,3);assert.equal(f.outputs.length,1);assert.equal(f.related.length,1);
  assert.equal(f.edges.filter(e=>e.type==='association').length,3);assert.equal(f.edges.filter(e=>e.type==='derivation').length,1);
  assert.equal(f.related[0].why,subjects[0].relations[0].reason);assert.equal(f.related[0].evidenceBacked,true);
  assert.equal(f.related[0].citations[0].title,'Protocol study');assert.match(f.materials[0].why,/association does not prove/);
  assert.equal(f.propositions[0].category,'question');assert.equal(f.revisit[0].kind,'question');
});
test('single subject and shared material never infer semantic relations or code changes',()=>{
  const stripped={...state,subjects:subjects.map(s=>({...s,relations:[]}))};
  assert.equal(buildKnowledgeMap(stripped,'a').focus.related.length,0);
  assert.equal(buildKnowledgeMap({...stripped,subjects:[stripped.subjects[0]]},'a').focus.related.length,0);
  assert.equal(buildKnowledgeMap(stripped).relations.length,0);
  assert.ok(buildKnowledgeMap(stripped,'a').focus.edges.every(e=>e.type!=='cited-relation'));
});
test('withdrawn sources, old citations and stale adopted outputs remain visibly untrusted',()=>{
  const withdrawn={...document,withdrawn:true};
  const changed={...subjects[0],materials:[withdrawn,video,memory],runs:[{...subjects[0].runs[0],decision:'approved',stale:true}]};
  const f=buildKnowledgeMap({...state,sources:[withdrawn,video,memory],subjects:[changed,subjects[1]]},'a').focus;
  assert.equal(f.materials[0].status,'Withdrawn');assert.equal(f.materials[0].excerpt,'');assert.equal(f.outputs[0].status,'Needs refresh');
  assert.equal(f.related[0].status,'Needs refresh');assert.equal(f.related[0].evidenceBacked,false);
  assert.equal(f.related[0].citations[0].available,false);
});
test('source provenance stays exact and raw media never becomes understood text',()=>{
  const nodes=buildKnowledgeMap(state,'a').focus.materials;
  const d=nodes[0];assert.equal(d.nativeVersion,4);assert.equal(d.version,1);assert.equal(d.nativeSourceId,'native-d');assert.equal(d.originSession,'dashboard:source');assert.equal(d.date,'2026-10-27');
  assert.equal(nodes[1].status,'Reference only');assert.equal(nodes[2].category,'Memory');
  const bad=source('bad','Unsafe locator');bad.versions[0].url='javascript:alert(1)';
  const f=buildKnowledgeMap({subjects:[{id:'s',title:'Safe',materials:[bad]}]},'s').focus;assert.equal(f.materials[0].url,null);
});
test('actual source-linked run fallback is labeled overlap and outputless work is not a derived result',()=>{
  const s={id:'a',title:'API boundary',sources:['d']};
  const globalRuns=[{...subjects[0].runs[0],subject_id:'elsewhere'}, {...subjects[0].runs[0],id:'pending',outputs:[]}];
  const f=buildKnowledgeMap({subjects:[s],sources:[document],runs:globalRuns},'a').focus;
  assert.equal(f.materials.length,1);assert.equal(f.outputs.length,1);assert.match(f.outputs[0].why,/source overlap/);assert.equal(f.edges.find(e=>e.type==='derivation').label,'Shared input');
});
test('mapping does not mutate inputs and missing source citations remain unresolved',()=>{
  const copy=structuredClone(state);const before=JSON.stringify(copy);
  copy.subjects[0].relations.push({id:'unknown',from:'a',to:'b',reason:'Recorded but unresolved',state:'proposed',citations:[{id:'missing',version:9}]});
  const snapshot=JSON.stringify(copy);const f=buildKnowledgeMap(copy,'a').focus;
  assert.equal(JSON.stringify(copy),snapshot);assert.notEqual(snapshot,before);
  assert.equal(f.related.find(r=>r.id==='relation:unknown').evidenceBacked,false);
  assert.equal(f.related.find(r=>r.id==='relation:unknown').citations[0].title,'Unavailable source');
});
test('proposal review explains the stored direction, change and user decision without adopting',()=>{
  const f=buildKnowledgeMap(state,'b').focus;
  // The actual stored A -> B direction survives focus on B.
  const review=proposalReviewDetails(f.related[0]);
  assert.equal(review.proposal,'Agent architecture → Protocol interoperability');
  assert.equal(review.proposed,true);assert.equal(review.adopted,false);assert.equal(review.adoptionBlocked,false);
  assert.match(review.whatWouldChange,/record your acceptance/);assert.match(review.expectedFromYou,/keep it for later/);
  assert.equal(state.subjects[0].relations[0].state,'proposed');
  assert.equal(proposalReviewDetails(f.materials[0]),null);
  const overview=buildKnowledgeMap(state).overview[0];assert.equal(overview.reviewCount,3);assert.equal(overview.nextStep,'Review 3 suggestions');
});
test('review refuses stale/missing evidence and explains that action acceptance does not execute it',()=>{
  const relation=buildKnowledgeMap(state,'a').focus.related[0];
  assert.equal(proposalReviewDetails({...relation,stale:true}).adoptionBlocked,true);
  assert.equal(proposalReviewDetails({...relation,evidenceBacked:false}).adoptionBlocked,true);
  const action=proposalReviewDetails({type:'proposition',category:'action',title:'Review source',status:'Proposed',raw:{id:'p'},citations:[]});
  assert.match(action.whatWouldChange,/would not execute the action/);
});
test('a created empty subject gives bounded discovery as its next action without fabricating linked candidates',()=>{
  const subject={id:'new',title:'New study',sources:[],materials:[],runs:[],relations:[]};
  const state={subjects:[subject],sources:[document],runs:[]};
  const model=buildKnowledgeMap(state,'new');
  assert.equal(model.focus.nextAction.kind,'discover');assert.equal(model.focus.nextAction.label,'Find related material');
  assert.match(model.focus.nextAction.description,/Suggested; not linked yet/);
  assert.equal(model.focus.materials.length,0);assert.equal(model.focus.edges.length,0);assert.deepEqual(subject.sources,[]);
  assert.equal(model.overview[0].nextStep,'Find related material');
});
test('linked material without a current subject synthesis gives understand, while withdrawn material gives discover',()=>{
  const subject={id:'new',title:'New study',sources:['d'],materials:[document],runs:[],relations:[]};
  const map=s=>buildKnowledgeMap({subjects:[s],sources:[document]},'new').focus;
  assert.equal(map(subject).nextAction.kind,'understand');assert.match(map(subject).nextAction.description,/proposed for your review/);
  const synthesis={...subjects[0].runs[0],subject_id:'new'};
  assert.equal(map({...subject,runs:[synthesis]}).nextAction,null);
  assert.equal(map({...subject,runs:[{...synthesis,stale:true}]}).nextAction.kind,'understand');
  assert.equal(map({...subject,materials:[{...document,withdrawn:true}]}).nextAction.kind,'discover');
});
test('persisted accepted/dismissed relation states are not shown as new proposals',()=>{
  for(const [stateValue,label] of [['accepted','Adopted'],['dismissed','Dismissed']]){
    const changed=structuredClone(state);changed.subjects[0].relations[0].state=stateValue;
    assert.equal(buildKnowledgeMap(changed,'a').focus.related[0].status,label);
  }
});
