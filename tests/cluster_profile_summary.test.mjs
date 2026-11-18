import test from 'node:test';
import assert from 'node:assert/strict';
import {clusterProfile,clusterTooltip,conciseSummary} from '../ui/cluster_profile_state.mjs';
test('long legacy cluster summaries stay concise while preserving the full text for review',()=>{
 const summary='This cluster connects measured inference results with memory capacity and operational planning. '.repeat(30),cluster={id:'r',title:'Inference',summary,subject_type:'technical'},profile=clusterProfile(cluster,[cluster],[]);
 assert.ok(profile.summary.length<=360);assert.ok(profile.summary.endsWith('…'));assert.equal(profile.fullSummary,summary.trim());assert.ok(clusterTooltip(cluster,profile).length<500);assert.equal(conciseSummary('  A short\n summary. '),'A short summary.');assert.equal(conciseSummary('x'.repeat(1000)).length,360);
});
