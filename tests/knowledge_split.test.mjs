// Optional browser integration: uses the existing host toolchain, never installs packages.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {hostStyles} from './host_styles.mjs';
const host=process.env.KIROCREW_SOURCE;
test('Knowledge shows selected subject details beside the tree and network', {skip:!host,timeout:60000},async()=>{
 const website=path.join(host,'website'),require=createRequire(path.join(website,'package.json'));
 const esbuild=require('esbuild'),{chromium}=require('playwright');
 const output=await fs.mkdtemp(path.join(os.tmpdir(),'personal-agi-brain-'));
 const proof=process.env.BRAIN_PREVIEW_DIR||output;await fs.mkdir(proof,{recursive:true});
 const brain=path.resolve(import.meta.dirname,'../ui/brain.mjs');
 await esbuild.build({stdin:{contents:`import React from 'react';import {createRoot} from 'react-dom/client';import Brain from ${JSON.stringify(brain)};createRoot(document.getElementById('root')).render(React.createElement(Brain,{onAdvanced:()=>{window.advancedOpened=true}}));`,resolveDir:website},outfile:path.join(output,'app.js'),bundle:true,format:'esm',nodePaths:[path.join(website,'node_modules')],define:{'process.env.NODE_ENV':'"development"'},plugins:[{name:'fixture-host-api',setup(build){build.onResolve({filter:/^@kirocrew\/app-sdk$/},()=>({path:'sdk',namespace:'fixture'}));build.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:`const api={};for(const method of ['get','post'])api[method]=async(path,bodyOrOpts,opts)=>{const r=await fetch(path,{...(method==='get'?bodyOrOpts:opts),method:method.toUpperCase(),...(method==='post'?{headers:{'Content-Type':'application/json'},body:JSON.stringify(bodyOrOpts)}:{})});if(!r.ok)throw Error(await r.text());return r.json();};export const useAppApi=()=>api;export const useNavigate=()=>to=>{window.__nav=to;};`,loader:'js'}));}}]});
 const css=await hostStyles(website);
 const state={config:{enabled:false,artifacts:true,sessions:true,memories:true,memory_cursor:{store_name:'crew_engineer',offset:40,refresh_offset:10},folders:[],daily_time:'02:00',timezone:'Europe/Paris',max_items_per_run:40},items:[{id:'i1',title:'Inference memory training',kind:'artifact',url:'/artifacts/inference-memory',status:'active',updated:'2026-11-06T09:00:00Z',revision:'3',text:'KV cache affects memory costs.',origin:{app:'presentation-forge',registry:{job_id:'job-77'}},version_count:2,fingerprint:'f1',analyzed_fingerprint:'f1',cluster_ids:['c1','c2']},{id:'i2',title:'Engineering roadmap',kind:'session',url:'/chat?sid=roadmap',status:'active',updated:'2026-11-05T09:00:00Z',revision:'2',text:'Capacity changes our platform roadmap.',fingerprint:'f2',analyzed_fingerprint:'f2',cluster_ids:['c3']},{id:'i3',title:'Remembered capacity decision',kind:'memory',status:'active',updated:'2026-11-06T08:00:00Z',revision:'4',text:'Keep the capacity decision linked to the originating discussion.',origin:{owner_member:'Engineering Mate',memory_store:'crew_engineer',memory_kind:'fact',source_session:'chat-capacity'},version_count:1,fingerprint:'f3',analyzed_fingerprint:'f3',cluster_ids:['c3']}],clusters:[{id:'c1',title:'LLM inference',summary:'How model execution uses compute and memory.',parent_id:null,item_ids:['i1']},{id:'c2',title:'Memory and KV cache',status:'needs_refresh',summary:'Evidence on memory use.',parent_id:'c1',item_ids:['i1']},{id:'c3',title:'Platform planning',summary:'Roadmap and capacity choices.',parent_id:null,item_ids:['i2','i3']}],links:[{id:'l1',from_id:'c2',to_id:'c3',type:'informs',score:.82,reason:'Inference memory needs inform platform capacity planning.',evidence_ids:['i1','i2']}],reports:[{id:'r1',at:'2026-11-06T09:05:00Z',status:'completed',counts:{new:2,updated:0,unchanged:0,archived:0,clusters:3,links:1},summary:'Connected inference learning to platform capacity planning.',gaps:['Only the captured source revisions were analysed.']}],runtime:{status:'idle',next_run:null,scope_notes:['Daily processing uses captured snapshots. Native refresh requires the app to be open.']},questions:[],coverage:[{source:'Artifacts',status:'ready',detail:'2 readable snapshots captured; 0 remaining in this pass.'},{source:'Session and Mate memories',status:'ready',read:1,remaining:0,detail:'One saved memory captured from permitted memory sources.'}]};
 state.clusters[0].subject_type='technical';state.clusters[1].subject_type='research';state.clusters[2].subject_type='process';state.items[0].origin.source_timestamp='2025-02-01T10:00:00Z';state.items[0].analyzed_at='2026-11-06T09:05:00Z';
 const calls=[];let sessionOpen=false;let topics={status:'not_built'};
 const handle=async(req,res)=>{try{
  const pathname=new URL(req.url,'http://localhost').pathname;let body={};if(req.method==='POST'){const chunks=[];for await(const chunk of req)chunks.push(chunk);body=JSON.parse(Buffer.concat(chunks).toString()||'{}');}calls.push({method:req.method,path:pathname,body});
  const json=value=>{res.setHeader('Content-Type','application/json');res.end(JSON.stringify(value));};
  if(pathname.endsWith('/topics_status'))return json(topics);
  if(pathname.endsWith('/topics_build')){topics={...topics,status:'running',phase:'Writing topic pages · 1 of 3',topics_done:0,topics_total:3};return json(topics);}
  if(pathname.endsWith('/topics_update')){topics={...topics,status:'running',mode:'daily',phase:'Checking topics · 1 of 2 · 0 pages rewritten',update_total:2,update_done:0};return json(topics);}
  if(pathname.endsWith('/topics_stop')){topics={...topics,status:'paused'};return json(topics);}
  if(pathname.endsWith('/topics_cleanup')){assert.equal(body.confirm,true);return json({removed:{'brain-cluster':2}});}
  if(pathname.endsWith('/brain_session_status')){assert.equal(body.key,'roadmap');return json({open:sessionOpen});}
  if(pathname.endsWith('/brain_state'))return json(state);
  if(pathname.endsWith('/initiatives'))return json({initiatives:[],topics:state.clusters,folders:[],mapping:{proposals:[]}});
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
  if(pathname==='/host.css'){res.setHeader('Content-Type','text/css');return res.end(css);}
  if(pathname==='/tokens.css'){res.setHeader('Content-Type','text/css');return res.end(await fs.readFile(path.join(website,'src/styles/design-tokens.css')));}
  if(pathname==='/'){res.setHeader('Content-Type','text/html');return res.end('<!doctype html><html data-theme="light"><head><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/host.css"><link rel="stylesheet" href="/tokens.css"><style>html,body,#root{height:100%;margin:0}body{background:var(--bg);color:var(--text)}</style></head><body><div id="root"></div><script type="module" src="/app.js"></script></body></html>');}
  res.writeHead(404).end('Fixture route unavailable');
 }catch(e){res.writeHead(500).end(String(e));}};
 let browser;
 try{
  browser=await chromium.launch({headless:true,channel:'chrome'});const page=await browser.newPage({viewport:{width:1360,height:980}});page.setDefaultTimeout(10000);const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://brain.localhost/**',async route=>{const request=route.request();const body=request.postData()||'';const req={url:request.url(),method:request.method(),async *[Symbol.asyncIterator](){yield Buffer.from(body);}};let status=200;const headers={};const res={setHeader:(key,value)=>{headers[key]=value;},writeHead:value=>{status=value;return res;},end:value=>route.fulfill({status,headers,body:value})};await handle(req,res);});
  await page.goto('http://brain.localhost/');await page.getByRole('region',{name:'What is happening now'}).waitFor();
  for(const old of ['Latest improvement','Previous improvements','Previous build (before topic pages)','Daily knowledge care is on','Daily knowledge care is paused','Build initial knowledge','Coverage & limits'])
   assert.equal(await page.getByText(old,{exact:true}).count(),0,'old design element removed from Today: '+old);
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
  await page.locator('#root').evaluate(element=>element.style.width='');await page.setViewportSize({width:1440,height:900});
  const map=page.locator('.pb-split-map'),aside=page.getByRole('complementary',{name:'Selected subject details'});
  await aside.getByText('Click a cluster or subcluster to see its summary, subclusters and evidence here.').waitFor();
  for(const view of ['Tree','Network']){
   await page.getByRole('group',{name:'Knowledge view'}).getByRole('button',{name:view,exact:true}).click();
   if(view==='Tree'){await map.getByRole('button',{name:'Expand all',exact:true}).click();}
   if(view==='Network'){await map.getByText('Choose a cluster',{exact:true}).click();}
   const pick=view==='Tree'?map.getByRole('button',{name:'Open LLM inference',exact:true}):map.locator('.pb-cluster-choices').getByRole('button',{name:'LLM inference',exact:true});await pick.click();
   await aside.getByText('How model execution uses compute and memory.',{exact:true}).waitFor();
   const a=await aside.boundingBox(),m=await map.boundingBox();
   assert.ok(a.x>=m.x+m.width-1,view+': details sit to the right of the map');
   assert.ok(a.y<300&&a.y+a.height>300,view+': details are on screen beside the map, no scrolling needed');
   assert.ok(a.y+80<900,view+': details heading visible without scrolling');
   await page.screenshot({path:path.join(proof,'knowledge-side-'+view.toLowerCase()+'.png')});
   await aside.getByRole('button',{name:'Close',exact:true}).click();await aside.getByText(/Click a cluster or subcluster|Select an initiative/).waitFor();
  }
  await page.setViewportSize({width:700,height:900});await page.getByRole('group',{name:'Knowledge view'}).getByRole('button',{name:'Tree',exact:true}).click();
  const expand=map.getByRole('button',{name:'Expand all',exact:true});if(await expand.count())await expand.click();
  await map.getByRole('button',{name:'Open LLM inference',exact:true}).click();const a=await aside.boundingBox(),m=await map.boundingBox();
  assert.ok(a.y>=m.y+m.height-1,'narrow screens stack details under the map');
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'no horizontal overflow');
  await page.setViewportSize({width:1440,height:900});await page.getByRole('group',{name:'Knowledge view'}).getByRole('button',{name:'Tree',exact:true}).click();
  {const ex=map.getByRole('button',{name:'Expand all',exact:true});if(await ex.count())await ex.click();}
  await map.getByRole('button',{name:'Open Platform planning',exact:true}).click();
  const pagesBefore=page.context().pages().length;
  await aside.getByRole('link',{name:'Engineering roadmap',exact:true}).click();
  await aside.getByText(/This conversation is closed, so it cannot be opened/).waitFor();
  assert.equal(await page.evaluate(()=>window.__nav||null),null,'a closed conversation is not opened');
  sessionOpen=true;await aside.getByRole('link',{name:'Engineering roadmap',exact:true}).click();
  await page.waitForFunction(()=>window.__nav==='/chat?sid=roadmap');
  assert.equal(page.context().pages().length,pagesBefore,'links open in the dashboard, not a new window');
  // Topic pages: Today panel and page reader in the Knowledge pane.
  state.clusters[0]={...state.clusters[0],page:'## Results\n- KV cache drives memory cost [D1]\n## Lessons\n- Measure first [D1, D2]',citations:{D1:'i1',D2:'i3'},page_written:'2026-11-10T08:00:00Z'};
  await page.reload();await page.getByRole('navigation').getByRole('button',{name:'Today',exact:true}).click();
  const now=page.getByRole('region',{name:'What is happening now'});await now.getByText('Not built yet',{exact:true}).waitFor();
  await now.getByRole('button',{name:'Build topic pages',exact:true}).click();await now.getByText('Building your topic pages',{exact:true}).waitFor();
  await now.getByRole('button',{name:'Pause',exact:true}).click();await now.getByText('Building is paused',{exact:true}).waitFor();
  topics={status:'completed',topics_total:3,topics_done:3,sources:{used:42},finished:'2026-11-10T09:00:00Z',previous_data:0};await page.reload();
  await now.getByText('Topic pages are ready',{exact:true}).waitFor();
  assert.equal(await now.getByRole('button',{name:'Remove previous data',exact:true}).count(),0,'no cleanup button when there is no old data');
  assert.equal(await now.getByRole('button',{name:'Regroup everything',exact:true}).isVisible(),false,'regroup is tucked under More options');
  await now.getByText('More options',{exact:true}).click();assert.equal(await now.getByRole('button',{name:'Regroup everything',exact:true}).isVisible(),true);
  topics={...topics,previous_data:5};await page.reload();
  await now.getByText('Topic pages are ready',{exact:true}).waitFor();page.once('dialog',d=>d.accept());
  await now.getByRole('button',{name:'Remove previous data',exact:true}).click();await now.getByText('Previous clusters and reports removed.').waitFor();
  state.runtime.status='interrupted';await page.reload();
  await now.getByText(/A previous run was cut off/).waitFor();await now.getByRole('button',{name:'Check interrupted work',exact:true}).click();
  await page.waitForFunction(()=>true);assert.ok(calls.some(c=>c.path.endsWith('/brain_recover')),'Today offers the interrupted-work check');
  state.runtime.status='idle';await page.reload();assert.equal(await now.getByText(/A previous run was cut off/).count(),0);
  topics={...topics,last_daily:'2026-11-11T02:00:00Z',last_report:{attached:4,created:1,pages_rewritten:5,merged:0,split:1,outdated:2}};await page.reload();
  await now.getByText(/4 new sources added, 1 new topics, 5 pages rewritten, 0 merged, 1 split, 2 possibly outdated/).waitFor();
  const dsw=now.getByRole('button',{name:/^Daily update: (on · turn off|off · turn on)$/});const on=/turn on/.test(await dsw.innerText());await dsw.click();
  await page.waitForFunction(()=>true);assert.ok(calls.some(c=>c.path.endsWith('/brain_config')&&c.body?.daily_enabled===on&&Object.keys(c.body).length===1),'daily switch only sets the schedule');
  await now.getByRole('button',{name:'Update now',exact:true}).click();await now.getByText('Updating your topic pages',{exact:true}).waitFor();
  await now.getByText(/Checking topics · 1 of 2 · 0 pages rewritten\. Unchanged topics are kept as they are\./).waitFor();
  assert.equal(await now.getByText(/topic pages written/).count(),0,'the first-build count is not mixed in');
  assert.ok(calls.some(c=>c.path.endsWith('/topics_update')));
  await page.getByRole('navigation').getByRole('button',{name:'Knowledge',exact:true}).click();
  await page.getByRole('group',{name:'Knowledge view'}).getByRole('button',{name:'Tree',exact:true}).click();
  {const ex=map.getByRole('button',{name:'Expand all',exact:true});if(await ex.count())await ex.click();}
  await map.getByRole('button',{name:'Open LLM inference',exact:true}).click();
  const tp=aside.getByRole('region',{name:'Topic page'});await tp.getByText('KV cache drives memory cost',{exact:false}).waitFor();
  assert.equal(await tp.getByRole('link',{name:'D1',exact:true}).count(),2,'citation tags render as links');
  await tp.getByText(/Sources cited \(2\)/).click();await tp.getByText('Inference memory training',{exact:true}).waitFor();
  await page.screenshot({path:path.join(proof,'knowledge-topic-page.png')});
  assert.deepEqual(errors,[]);
  console.log('Browser proof: '+proof);
 }finally{await browser?.close();await fs.rm(output,{recursive:true,force:true});}
});
