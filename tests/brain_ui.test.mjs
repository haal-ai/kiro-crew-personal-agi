import {hostStyles} from './host_styles.mjs';
// Optional browser integration: uses the existing host toolchain, never installs packages.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
const host=process.env.KIROCREW_SOURCE;
test('connected knowledge is usable across themes, narrow screens, evidence, questions and source settings', {skip:!host,timeout:60000},async()=>{
 const website=path.join(host,'website'),require=createRequire(path.join(website,'package.json'));
 const esbuild=require('esbuild'),{chromium}=require('playwright');
 const output=await fs.mkdtemp(path.join(os.tmpdir(),'personal-agi-brain-'));
 const proof=process.env.BRAIN_PREVIEW_DIR||output;await fs.mkdir(proof,{recursive:true});
 const brain=path.resolve(import.meta.dirname,'../ui/brain.mjs');
 await esbuild.build({stdin:{contents:`import React from 'react';import {createRoot} from 'react-dom/client';import Brain from ${JSON.stringify(brain)};createRoot(document.getElementById('root')).render(React.createElement(Brain,{onAdvanced:()=>{window.advancedOpened=true}}));`,resolveDir:website},outfile:path.join(output,'app.js'),bundle:true,format:'esm',nodePaths:[path.join(website,'node_modules')],define:{'process.env.NODE_ENV':'"development"'},plugins:[{name:'fixture-host-api',setup(build){build.onResolve({filter:/^@kirocrew\/app-sdk$/},()=>({path:'sdk',namespace:'fixture'}));build.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:`const api={};for(const method of ['get','post'])api[method]=async(path,bodyOrOpts,opts)=>{const r=await fetch(path,{...(method==='get'?bodyOrOpts:opts),method:method.toUpperCase(),...(method==='post'?{headers:{'Content-Type':'application/json'},body:JSON.stringify(bodyOrOpts)}:{})});if(!r.ok)throw Error(await r.text());return r.json();};export const useAppApi=()=>api;export const useNavigate=()=>()=>{};`,loader:'js'}));}}]});
 const cssText=await hostStyles(website);
 const state={config:{enabled:false,artifacts:true,sessions:true,memories:true,memory_cursor:{store_name:'crew_engineer',offset:40,refresh_offset:10},folders:[],daily_time:'02:00',timezone:'Europe/Paris',max_items_per_run:40},items:[{id:'i1',title:'Inference memory training',kind:'artifact',url:'/artifacts/inference-memory',status:'active',updated:'2026-11-06T09:00:00Z',revision:'3',text:'KV cache affects memory costs.',origin:{app:'presentation-forge',registry:{job_id:'job-77'}},version_count:2,fingerprint:'f1',analyzed_fingerprint:'f1',cluster_ids:['c1','c2']},{id:'i2',title:'Engineering roadmap',kind:'session',url:'/chat?sid=roadmap',status:'active',updated:'2026-11-05T09:00:00Z',revision:'2',text:'Capacity changes our platform roadmap.',fingerprint:'f2',analyzed_fingerprint:'f2',cluster_ids:['c3']},{id:'i3',title:'Remembered capacity decision',kind:'memory',status:'active',updated:'2026-11-06T08:00:00Z',revision:'4',text:'Keep the capacity decision linked to the originating discussion.',origin:{owner_member:'Engineering Mate',memory_store:'crew_engineer',memory_kind:'fact',source_session:'chat-capacity'},version_count:1,fingerprint:'f3',analyzed_fingerprint:'f3',cluster_ids:['c3']}],clusters:[{id:'c1',title:'LLM inference',summary:'How model execution uses compute and memory.',parent_id:null,item_ids:['i1']},{id:'c2',title:'Memory and KV cache',status:'needs_refresh',summary:'Evidence on memory use.',parent_id:'c1',item_ids:['i1']},{id:'c3',title:'Platform planning',summary:'Roadmap and capacity choices.',parent_id:null,item_ids:['i2','i3']}],links:[{id:'l1',from_id:'c2',to_id:'c3',type:'informs',score:.82,reason:'Inference memory needs inform platform capacity planning.',evidence_ids:['i1','i2']}],reports:[{id:'r1',at:'2026-11-06T09:05:00Z',status:'completed',counts:{new:2,updated:0,unchanged:0,archived:0,clusters:3,links:1},summary:'Connected inference learning to platform capacity planning.',gaps:['Only the captured source revisions were analysed.']}],runtime:{status:'idle',next_run:null,scope_notes:['Daily processing uses captured snapshots. Native refresh requires the app to be open.']},questions:[],coverage:[{source:'Artifacts',status:'ready',detail:'2 readable snapshots captured; 0 remaining in this pass.'},{source:'Session and Mate memories',status:'ready',read:1,remaining:0,detail:'One saved memory captured from permitted memory sources.'}]};
 state.clusters[0].subject_type='technical';state.clusters[1].subject_type='research';state.clusters[2].subject_type='process';state.items[0].origin.source_timestamp='2025-02-01T10:00:00Z';state.items[0].analyzed_at='2026-11-06T09:05:00Z';
 const calls=[];
 const handle=async(req,res)=>{try{
  const pathname=new URL(req.url,'http://localhost').pathname;let body={};if(req.method==='POST'){const chunks=[];for await(const chunk of req)chunks.push(chunk);body=JSON.parse(Buffer.concat(chunks).toString()||'{}');}calls.push({method:req.method,path:pathname,body});
  const json=value=>{res.setHeader('Content-Type','application/json');res.end(JSON.stringify(value));};
  if(pathname.endsWith('/brain_state'))return json(state);
  if(pathname.endsWith('/discovery')){assert.equal(body.action,'status');return json({plan:null,run:null,candidates:[],pending_count:0});}
  if(pathname.endsWith('/problem_analysis')){assert.equal(body.action,'status');return json({plan:null,run:null,reports:[],citations:[]});}
  if(pathname.endsWith('/brain_recover')){state.runtime.status='idle';return json({recovered:true,message:'The interrupted cycle is safe to resume.'});}
  if(pathname.endsWith('/brain_config')){Object.assign(state.config,body);return json(state.config);}
  if(pathname.endsWith('/brain_initialize')){
   if(body.action==='start'){assert.equal(body.budget_seconds,14400);state.initialization={id:'initial-fixture',status:'collecting',stage:'collecting',capture_complete:false,worker_active:true,capture_scope:{artifacts:true,sessions:true,memories:true},budget_seconds:14400,charged_seconds:0,remaining_seconds:14400,total:0,analyzed:0,pending:0,cursor:{},source_progress:{}};}
   if(body.action==='capture_progress'||body.action==='capture_complete'){assert.equal(typeof body.capture_owner,'string');assert.ok(body.capture_owner.length>=16);assert.ok(body.cursor.checkpoint>0);Object.assign(state.initialization,{cursor:body.cursor,source_progress:body.source_progress,capture_coverage:body.coverage});if(body.action==='capture_complete')Object.assign(state.initialization,{capture_complete:true,status:'running',stage:'organizing',total:3,pending:3});}
   if(body.action==='capture_claim')return json({acquired:true,initialization:state.initialization});
   if(body.action==='stop')Object.assign(state.initialization,{status:'stopped',worker_active:false});
   if(body.action==='resume')Object.assign(state.initialization,{status:state.initialization.capture_complete?'running':'collecting',worker_active:true});
   state.runtime.status=['collecting','running'].includes(state.initialization?.status)?'running':'idle';state.runtime.phase='Initial knowledge build';
   return json({initialization:state.initialization,runtime:state.runtime,stats:{total:3,analyzed:0,pending:3,clusters:3,links:1}});
  }
  if(pathname.endsWith('/brain_capture')){for(const item of body.items){assert.equal(body.initialization_id,'initial-fixture');assert.ok(body.capture_owner);state.items.push({...item,id:item.key,fingerprint:'f-'+item.key,cluster_ids:[]});}return json({counts:{new:body.items.length},items:body.items});}
  if(pathname==='/api/artifacts')return json([{slug:'initial-artifact'}]);
  if(pathname==='/api/artifacts/initial-artifact')return json({slug:'initial-artifact',name:'Initial artifact',kind:'text',content:'Initial readable evidence.',version:1});
  if(pathname==='/api/sessions')return json({sessions:[{key:'dashboard:initial-conversation',title:'Initial conversation'}],total:1,has_more:false});
  if(pathname==='/api/sessions/dashboard%3Ainitial-conversation')return json([{role:'user',content:'Initial question'},{role:'assistant',content:'Initial answer'}]);
  if(pathname==='/api/memory/stores')return json({stores:[{name:'default'}]});
  if(pathname==='/api/memory/records')return json({entries:[{id:'initial-memory',kind:'fact',key:'Initial memory',text:'Initial retained assertion',revision:'a'.repeat(64),metadata:{status:'active'}}],total:1,has_more:false});
  if(pathname.endsWith('/brain_ask')){const q={id:'q1',question:body.question,status:'pending'};state.questions.push(q);setTimeout(()=>Object.assign(q,{status:'completed',answer:'The captured training explains that KV cache affects inference memory, which informs platform capacity planning.',citations:[{id:'i1',title:'Inference memory training',url:'/artifacts/inference-memory',revision:'3'}],gaps:['No full cost model has been collected.']}),50);return json({pending:true,...q});}
  if(pathname==='/app.js'){res.setHeader('Content-Type','text/javascript');return res.end(await fs.readFile(path.join(output,'app.js')));}
  if(pathname==='/host.css'){res.setHeader('Content-Type','text/css');return res.end(cssText);}
  if(pathname==='/tokens.css'){res.setHeader('Content-Type','text/css');return res.end(await fs.readFile(path.join(website,'src/styles/design-tokens.css')));}
  if(pathname==='/'){res.setHeader('Content-Type','text/html');return res.end('<!doctype html><html data-theme="light"><head><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/host.css"><link rel="stylesheet" href="/tokens.css"><style>html,body,#root{height:100%;margin:0}body{background:var(--bg);color:var(--text)}</style></head><body><div id="root"></div><script type="module" src="/app.js"></script></body></html>');}
  res.writeHead(404).end('Fixture route unavailable');
 }catch(e){res.writeHead(500).end(String(e));}};
 let browser;
 try{
  browser=await chromium.launch({headless:true,channel:'chrome'});const page=await browser.newPage({viewport:{width:1360,height:980}});page.setDefaultTimeout(10000);const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://brain.localhost/**',async route=>{const request=route.request();const body=request.postData()||'';const req={url:request.url(),method:request.method(),async *[Symbol.asyncIterator](){yield Buffer.from(body);}};let status=200;const headers={};const res={setHeader:(key,value)=>{headers[key]=value;},writeHead:value=>{status=value;return res;},end:value=>route.fulfill({status,headers,body:value})};await handle(req,res);});
  await page.goto('http://brain.localhost/');await page.getByText('Connected inference learning to platform capacity planning.').waitFor();
  assert.equal(calls.some(c=>c.path.endsWith('/brain_run')),false,'paused app does not start a model on open');
  await page.screenshot({path:path.join(proof,'brain-today-light.png'),fullPage:true});
  await page.getByRole('navigation').getByRole('button',{name:'Sources',exact:true}).click();
  const memoryToggle=()=>page.getByRole('checkbox',{name:'Session and Mate memories',exact:false});
  assert.equal(await memoryToggle().isChecked(),true);
  await memoryToggle().uncheck();let saved=page.waitForResponse(response=>response.url().endsWith('/brain_config')&&response.request().method()==='POST');await page.getByRole('button',{name:'Save sources & automation',exact:true}).click();await saved;assert.equal(state.config.memories,false);assert.equal(Object.hasOwn(calls.findLast(call=>call.path.endsWith('/brain_config')).body,'memory_cursor'),false);
  await page.reload();await page.getByRole('navigation').getByRole('button',{name:'Sources',exact:true}).click();assert.equal(await memoryToggle().isChecked(),false);
  await memoryToggle().check();saved=page.waitForResponse(response=>response.url().endsWith('/brain_config')&&response.request().method()==='POST');await page.getByRole('button',{name:'Save sources & automation',exact:true}).click();await saved;assert.equal(state.config.memories,true);
  await page.locator('.pb-coverage summary').click();await page.getByText('One saved memory captured from permitted memory sources.',{exact:true}).waitFor();await page.locator('.pb-coverage summary').click();
  await page.locator('#root').evaluate(element=>element.style.width='600px');assert.ok(await page.locator('.pb-main').evaluate(element=>element.scrollWidth<=element.clientWidth),'source cards fit a narrow app panel inside a wide dashboard');await page.locator('#root').evaluate(element=>element.style.width='');
  await page.screenshot({path:path.join(proof,'brain-sources-light.png'),fullPage:true});
  await page.getByRole('navigation').getByRole('button',{name:'Knowledge',exact:true}).click();
  assert.equal(await page.locator('.pb-map-svg [role=button]').count(),3);
  await page.getByRole('button',{name:'Select LLM inference',exact:true}).click();
  const rootProfile=page.getByRole('region',{name:'Cluster profile',exact:true});await rootProfile.getByText('Technical',{exact:true}).waitFor();await rootProfile.getByText('How model execution uses compute and memory.',{exact:true}).waitFor();await rootProfile.getByText('Subclusters',{exact:true}).waitFor();
  assert.ok((await page.locator('[data-network-node="c1"] title').textContent()).includes('LLM inference · Technical'));assert.ok((await page.locator('[data-network-node="c1"] title').textContent()).includes('How model execution uses compute and memory.'));
  await rootProfile.locator('.pcp-children button').filter({hasText:'Memory and KV cache'}).click();await page.getByRole('region',{name:'Cluster profile',exact:true}).getByText('Research',{exact:true}).waitFor();assert.ok(await page.locator('.pb-map-svg [stroke-dasharray]').count()>=1);
  await page.getByRole('heading',{name:'Memory and KV cache · evidence'}).waitFor();
  await page.locator('.pb-map-svg').getByText('82%',{exact:true}).waitFor();await page.getByText('1 scored connection',{exact:true}).click();
  await page.getByText('Inference memory needs inform platform capacity planning.',{exact:true}).waitFor();
  assert.equal(await page.getByRole('link',{name:/Inference memory training/}).first().getAttribute('href'),'/artifacts/inference-memory');
  await page.getByLabel('Minimum connection strength').selectOption('0.8');await page.getByText('1 scored connection',{exact:true}).click();const evidence=page.locator('section').filter({has:page.getByRole('heading',{name:'Memory and KV cache · evidence',exact:true})});await evidence.locator('.pb-origin summary').click();assert.equal(await evidence.getByRole('link',{name:'Open owning app',exact:true}).getAttribute('href'),'/apps/presentation-forge');await evidence.getByText('Registry: job-77',{exact:true}).waitFor();await evidence.getByText('2 saved source snapshots',{exact:true}).waitFor();
  await page.screenshot({path:path.join(proof,'brain-knowledge-light.png'),fullPage:true});
  await page.evaluate(()=>document.documentElement.dataset.theme='dark');
  await page.screenshot({path:path.join(proof,'brain-knowledge-dark.png'),fullPage:true});
  await page.getByRole('button',{name:'Select Platform planning',exact:true}).click();
  const undatedProfile=page.getByRole('region',{name:'Cluster profile',exact:true});await undatedProfile.getByText('Process',{exact:true}).waitFor();await undatedProfile.getByText('Source dates unavailable',{exact:true}).waitFor();await undatedProfile.getByText('Undated · 2',{exact:true}).waitFor();
  const memoryEvidence=page.locator('li').filter({has:page.getByText('Remembered capacity decision',{exact:true})});await memoryEvidence.locator('.pb-origin summary').click();
  for(const text of ['Mate: Engineering Mate','Memory source: crew_engineer','Memory type: Saved fact','Originating conversation: chat-capacity'])await memoryEvidence.getByText(text,{exact:true}).waitFor();
  await memoryEvidence.getByText('Originating conversation: chat-capacity',{exact:true}).scrollIntoViewIfNeeded();
  await page.screenshot({path:path.join(proof,'brain-memory-provenance-dark.png'),fullPage:true});
  await page.getByRole('navigation').getByRole('button',{name:'Ask',exact:true}).click();await page.getByRole('button',{name:'Analyse a problem',exact:true}).click();await page.getByLabel('Problem to analyse',{exact:true}).waitFor();assert.equal(await page.getByLabel('Knowledge focus',{exact:true}).inputValue(),'','analysis starts with all knowledge rather than a previous map selection');await page.screenshot({path:path.join(proof,'brain-problem-analysis-dark.png'),fullPage:true});await page.getByRole('button',{name:'What do we know?',exact:true}).click();await page.getByLabel('Your question').fill('How does inference affect platform planning?');
  await page.getByRole('button',{name:'Ask my knowledge',exact:true}).click();
  await page.getByText('The captured training explains that KV cache affects inference memory, which informs platform capacity planning.',{exact:true}).waitFor();
  await page.getByRole('link',{name:/Inference memory training/}).waitFor();
  await page.getByText('No full cost model has been collected.').waitFor();
  await page.screenshot({path:path.join(proof,'brain-ask-dark.png'),fullPage:true});
  state.questions[0].status='needs_refresh';state.questions[0].at='2026-11-06T10:00:00Z';await page.getByRole('navigation').getByRole('button',{name:'Sources',exact:true}).click();
  await page.getByLabel('Folders to include · one absolute path per line').fill('/tmp/test-knowledge');
  await page.getByLabel('Source items per refresh').fill('30');await page.getByRole('button',{name:'Save sources & automation',exact:true}).click();
  await page.getByText('Source and automation settings saved.').waitFor();assert.deepEqual(state.config.folders,['/tmp/test-knowledge']);assert.equal(state.config.max_items_per_run,30);
  await page.screenshot({path:path.join(proof,'brain-sources-dark.png'),fullPage:true});
  await page.setViewportSize({width:320,height:800});
  for(const tab of ['Today','Knowledge','Ask','Sources']){await page.getByRole('navigation').getByRole('button',{name:tab,exact:true}).click();assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'no horizontal overflow on '+tab);assert.ok(await page.locator('.pb-main').evaluate(el=>el.scrollWidth<=el.clientWidth),'no clipped inner content on '+tab);}
  await page.getByRole('navigation').getByRole('button',{name:'Ask',exact:true}).click();await page.getByText('Sources changed. Ask again for an updated answer.').waitFor();await page.getByRole('navigation').getByRole('button',{name:'Sources',exact:true}).click();await page.screenshot({path:path.join(proof,'brain-sources-mobile-dark.png'),fullPage:true});await page.getByRole('navigation').getByRole('button',{name:'Knowledge',exact:true}).click();await page.screenshot({path:path.join(proof,'brain-knowledge-mobile-dark.png'),fullPage:true});await page.getByRole('navigation').getByRole('button',{name:'Today',exact:true}).click();await page.screenshot({path:path.join(proof,'brain-today-mobile-dark.png'),fullPage:true});
  await page.getByRole('button',{name:'Advanced',exact:true}).click();assert.equal(await page.evaluate(()=>window.advancedOpened),true);
  state.runtime.status='interrupted';await page.reload();await page.getByText('Stopped unexpectedly',{exact:true}).waitFor();assert.equal(await page.getByText('A previous run was interrupted. Check interrupted work before starting another cycle.').count(),0,'the Today panel replaces the duplicate interrupted banner');await page.getByRole('button',{name:/^Check and (clear|continue building)$/}).click();await page.getByText('The interrupted cycle is safe to resume.').waitFor();assert.equal(calls.filter(c=>c.path.endsWith('/brain_recover')).length,1);
  state.runtime.status='running';await page.reload();await page.getByRole('navigation').getByRole('button',{name:'Ask',exact:true}).click();await page.getByLabel('Your question').fill('Question while work is running');assert.equal(await page.getByRole('button',{name:'Ask my knowledge',exact:true}).isDisabled(),true);assert.equal(await page.getByLabel('Your question').getAttribute('maxlength'),'2000');
  state.reports[0]={...state.reports[0],status:'failed',summary:'AI paused: exhausted'};
  state.runtime.status='idle';state.initialization=null;await page.reload();await page.getByRole('navigation').getByRole('button',{name:'Today',exact:true}).click();
  assert.equal(await page.getByLabel('Initial AI allowance').inputValue(),'14400');
  await page.getByText('Not built yet',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Build my knowledge',exact:true}).click();
  await page.getByText('Building your knowledge',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Pause building',exact:true}).waitFor();
  await page.screenshot({path:path.join(proof,'brain-today-status-building.png'),fullPage:true});
  assert.equal(state.initialization.capture_complete,true);assert.equal(state.initialization.source_progress.read,3);assert.ok(state.items.some(item=>item.origin?.source_type==='native_memory'));
  const oldPause=page.getByText('AI paused: exhausted',{exact:true});assert.equal(await oldPause.isVisible(),false,'a historical failed report is not presented as current initialization activity');
  await page.getByText('Previous improvements',{exact:true}).click();await oldPause.waitFor();const historyRow=page.locator('li').filter({has:oldPause});assert.ok((await historyRow.innerText()).includes('failed'),'the original dated failure remains auditable in history');await page.getByText('Previous improvements',{exact:true}).click();
  state.runtime.error='Current initialization needs attention';await page.reload();await page.getByRole('alert').filter({hasText:'Current initialization needs attention'}).waitFor();assert.equal(await oldPause.isVisible(),false,'hiding history does not hide a real current error');state.runtime.error=null;await page.reload();await page.getByText('Building your knowledge',{exact:true}).waitFor();
  assert.equal(calls.filter(call=>call.path.endsWith('/brain_run')).length,0,'initial source collection never starts an ordinary model call');
  await page.screenshot({path:path.join(proof,'brain-initialization-mobile-dark.png'),fullPage:true});
  await page.getByRole('navigation').getByRole('button',{name:'Sources',exact:true}).click();assert.equal(await page.getByRole('button',{name:'Save sources & automation',exact:true}).isDisabled(),true);
  await page.getByRole('navigation').getByRole('button',{name:'Today',exact:true}).click();await page.getByRole('button',{name:'Pause building',exact:true}).click();
  await page.getByRole('button',{name:'Continue building',exact:true}).waitFor();assert.equal(state.initialization.status,'stopped');
  await page.getByRole('button',{name:'Continue building',exact:true}).click();assert.equal(state.initialization.status,'running');
  state.initialization.worker_active=false;state.runtime.status='running';await page.reload();
  const nowPanel=page.getByRole('region',{name:'What is happening now',exact:true});await nowPanel.getByText('Building is paused',{exact:true}).waitFor();
  assert.equal(await nowPanel.getByRole('button',{name:'Continue building',exact:true}).isEnabled(),true,'a saved active initialization can resume when its worker is inactive, even if runtime still says running');assert.equal(await nowPanel.getByText('Building your knowledge',{exact:true}).count(),0,'inactive saved work is not displayed as currently progressing');
  await nowPanel.getByRole('button',{name:'Continue building',exact:true}).click();await nowPanel.getByText('Building your knowledge',{exact:true}).waitFor();assert.equal(state.initialization.worker_active,true);assert.equal(await nowPanel.getByText('Building is paused',{exact:true}).count(),0);
  const dailySwitch=nowPanel.getByRole('button',{name:/^Daily care: (on · turn off|off · turn on)$/});const turningOn=/turn on/.test(await dailySwitch.innerText());await dailySwitch.click();
  await page.waitForFunction(()=>true);assert.ok(calls.some(c=>c.path.endsWith('/brain_config')&&c.body?.daily_enabled===turningOn&&!('dreaming' in c.body)&&!('cleaning' in c.body)),'the switch only changes the daily schedule, never what a build may do');
  await page.setViewportSize({width:1360,height:980});await page.screenshot({path:path.join(proof,'brain-initialization-dark.png'),fullPage:true});
  await page.evaluate(()=>document.documentElement.dataset.theme='light');await page.screenshot({path:path.join(proof,'brain-initialization-light.png'),fullPage:true});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'initialization controls have no horizontal overflow');
  assert.deepEqual(errors,[]);assert.equal(calls.filter(c=>c.path.endsWith('/brain_ask')).length,1);
  console.log('Browser proof: '+proof);
 }finally{await browser?.close();await fs.rm(output,{recursive:true,force:true});}
});
