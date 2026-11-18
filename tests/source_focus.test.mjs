import test from 'node:test';import assert from 'node:assert/strict';
import{artifactInFocus,artifactProvenance,captureNativeSources,isInternalKnowledgeSession}from'../ui/brain_sources.mjs';
import{initialCaptureStep}from'../ui/initialization.mjs';
const cfg={focus_supporting:true,excluded_artifacts:['preview'],artifacts:true,sessions:false,memories:false};
const catalog=[{slug:'preview',kind:'image',name:'Slide preview'},{slug:'board',kind:'widget',name:'Task board',auto_registered:true},
 {slug:'paper',kind:'markdown',name:'Task board',auto_registered:true}];
test('focus excludes only selected artifacts and automatic task widgets',()=>{
 assert.equal(artifactInFocus(catalog[0],cfg),false);assert.equal(artifactInFocus(catalog[1],cfg),false);
 assert.equal(artifactInFocus(catalog[2],cfg),true);assert.equal(artifactInFocus(catalog[1],{}),true);
 assert.equal(artifactProvenance(catalog[1]).supporting_material,'ephemeral-task-board');
 assert.equal(artifactProvenance(catalog[2]).supporting_material,undefined);
});
test('focused capture skips exact worker histories, including an older saved cursor',async()=>{
 const config={artifacts:false,sessions:true,memories:false,focus_supporting:true};
 const worker={key:'dashboard:personal-hub-question-123',title:'Internal work'},user={key:'dashboard:chat-123',title:'Useful conversation'};
 assert.equal(isInternalKnowledgeSession(worker.key,config),true);assert.equal(isInternalKnowledgeSession(worker.key,{}),false);
 const reads=[],api={get:async url=>{reads.push(url);return url.startsWith('/api/sessions?')?{sessions:[worker,user],total:2,has_more:false}:[{role:'user',content:'A useful subject'}];}};
 const daily=await captureNativeSources(api,config);assert.deepEqual(daily.items.map(i=>i.key),['session:dashboard:chat-123']);
 assert.equal(reads.some(url=>url.includes('question-123')),false);reads.length=0;
 let step=await initialCaptureStep(api,config);assert.deepEqual(step.cursor.session_rows,[{...user,memory_mode:''}]);
 step.cursor.session_rows.push(worker);step=await initialCaptureStep(api,config,step.cursor);
 assert.equal(step.done,true);assert.equal(step.items.length,1);assert.equal(step.cursor.counts.skipped,1);
 assert.equal(reads.some(url=>url.includes('question-123')),false);
});
test('daily and initial collectors do not fetch excluded supporting content',async()=>{
 const reads=[];const api={get:async url=>{reads.push(url);return url==='/api/artifacts'?catalog:{...catalog[2],content:'Useful material',version:1};}};
 const daily=await captureNativeSources(api,cfg,{limit:10});assert.equal(daily.items.length,1);
 assert.deepEqual(reads,['/api/artifacts','/api/artifacts/paper']);reads.length=0;
 let step=await initialCaptureStep(api,cfg,null);assert.deepEqual(step.cursor.artifact_slugs,['paper']);
 step=await initialCaptureStep(api,cfg,step.cursor);assert.equal(step.items[0].key,'artifact:paper');
 assert.deepEqual(reads,['/api/artifacts','/api/artifacts/paper']);
});
