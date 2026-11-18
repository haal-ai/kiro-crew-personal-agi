// Read-only evidence audit. Never prepare a new history or start an AI turn.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
const host=process.env.KIROCREW_SOURCE;
assert.ok(host,'Set KIROCREW_SOURCE');
const require=createRequire(path.join(host,'website/package.json')),{chromium}=require('playwright');
const output=execFileSync('kirocrew',['token','--ttl','5m'],{encoding:'utf8',stdio:['ignore','pipe','pipe']});
const auth=(output.match(/https?:\/\/[^\s\x1b<>]+/g)||[]).find(v=>['127.0.0.1','localhost','::1'].includes(new URL(v).hostname));
assert.ok(auth,'Use the normal local dashboard sign-in');
const base=new URL(auth).origin,browser=await chromium.launch({headless:true,channel:'chrome'});
const count=rows=>rows.reduce((all,key)=>(all[key||'unknown']=(all[key||'unknown']||0)+1,all),{});
try{
 const context=await browser.newContext();await context.request.get(auth);
 const api=base+'/api/apps/personal-hub/';
 async function read(action,body){const response=body?await context.request.post(api+action,{data:body}):await context.request.get(api+action);assert.equal(response.status(),200,action);return response.json();}
 const state=await read('brain_state'),histories=await read('lifecycle_history',{action:'status'});
 const report={at:new Date().toISOString(),runtime:state.runtime?.status,sourceKinds:count(state.items.map(i=>i.kind)),
  sourceTypes:count(state.items.map(i=>i.origin?.source_type)),evidenceCounts:state.evidence_counts,
  directlyTaggedCodingClients:state.items.filter(i=>/^(?:codex|devin)$/i.test(i.origin?.source_app||'')).length,
  topicCount:state.clusters.filter(i=>i.status!=='archived').length,histories:[]};
 for(const history of histories.histories.filter(h=>/personal.*(?:agi|hub)/i.test(h.target.title+' '+h.target.id))){
  const status=await read('lifecycle_history',{action:'status',history_id:history.id}),revision=status.revision;
  report.histories.push({target:history.target,revisionCount:history.revision_ids.length,latest:revision&&{
   number:revision.number,created:revision.created,items:revision.packet.items.length,kinds:count(revision.packet.items.map(i=>i.kind)),
   sourceTypes:count(revision.packet.items.map(i=>i.origin?.source_type)),coverage:revision.packet.coverage,
   summary:revision.report.summary,sectionCounts:Object.fromEntries(['original_intent','milestones','decisions','issues','knowledge_changes','contradictions'].map(k=>[k,revision.report[k].length])),
   titles:revision.packet.items.map(i=>({title:i.title,kind:i.kind,sourceDate:i.source_date}))}});
 }
 const proof=path.resolve(import.meta.dirname,'../proof/live-history-audit');await fs.mkdir(proof,{recursive:true,mode:0o700});
 await fs.writeFile(path.join(proof,'report.json'),JSON.stringify(report,null,2),{mode:0o600});
 console.log(JSON.stringify({runtime:report.runtime,sourceKinds:report.sourceKinds,directlyTaggedCodingClients:report.directlyTaggedCodingClients,
  histories:report.histories.map(h=>({target:h.target.title,revisions:h.revisionCount,latestKinds:h.latest?.kinds,latestItems:h.latest?.items,sections:h.latest?.sectionCounts}))}));
}finally{await browser.close();}
