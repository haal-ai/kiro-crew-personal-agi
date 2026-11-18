import test from 'node:test';import assert from 'node:assert/strict';
import {createRequire} from 'node:module';import fs from 'node:fs/promises';import path from 'node:path';import os from 'node:os';
import {createProgressReader,PROGRESS_READ_MESSAGE,transientProgressRead} from '../ui/progress_polling.mjs';
const deferred=()=>{let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};};
test('slow state and initialization status reads are deduplicated and serialized',async()=>{
 const first=deferred(),second=deferred(),calls=[];let active=0,peak=0;
 const enter=()=>{active++;peak=Math.max(peak,active);};const api={get:async(path)=>{enter();calls.push(path);try{return await first.promise;}finally{active--;}},post:async(path,body)=>{enter();calls.push({path,body});try{return await second.promise;}finally{active--;}}};
 const reads=createProgressReader(api),state=reads.state(),duplicate=reads.state(),status=reads.initializationStatus('initial-a'),duplicateStatus=reads.initializationStatus('initial-a');assert.equal(state,duplicate);assert.equal(status,duplicateStatus);
 await Promise.resolve();assert.equal(calls.length,1);first.resolve({items:[]});assert.deepEqual(await state,{items:[]});await Promise.resolve();assert.equal(calls.length,2);assert.deepEqual(calls[1].body,{action:'status',id:'initial-a'});second.resolve({initialization:{status:'running'}});assert.equal((await status).initialization.status,'running');assert.equal(peak,1);
});

const host=process.env.KIROCREW_SOURCE;
test('large snapshot and compact status reads use independent deadlines',async()=>{
 const seen=[],snapshot={signal:'snapshot'},compact={signal:'compact'};
 const api={get:async(path,options)=>{seen.push(options);return {};},post:async(path,body,options)=>{seen.push(options);return {};}};
 const reads=createProgressReader(api,{stateOptions:()=>snapshot,options:()=>compact});
 await reads.state();await reads.initializationStatus('initial-a');assert.deepEqual(seen,[snapshot,compact]);
});
test('a transient progress banner clears after recovery while the real worker error stays visible',{skip:!host,timeout:40000},async()=>{
 const website=path.join(host,'website'),require=createRequire(path.join(website,'package.json')),{chromium}=require('playwright'),esbuild=require('esbuild'),tmp=await fs.mkdtemp(path.join(os.tmpdir(),'progress-polling-')),brain=path.resolve(import.meta.dirname,'../ui/brain.mjs');
 await esbuild.build({stdin:{contents:`import React from 'react';import{createRoot}from'react-dom/client';import Brain from ${JSON.stringify(brain)};createRoot(document.getElementById('root')).render(React.createElement(Brain,{onAdvanced:()=>{}}));`,resolveDir:website},bundle:true,outfile:path.join(tmp,'app.js'),format:'esm',nodePaths:[path.join(website,'node_modules')],define:{'process.env.NODE_ENV':'"development"'},plugins:[{name:'progress-fixture-api',setup(build){build.onResolve({filter:/^@kirocrew\/app-sdk$/},()=>({path:'sdk',namespace:'fixture'}));build.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:`const api={};for(const method of ['get','post'])api[method]=async(path,bodyOrOpts,opts)=>{const r=await fetch(path,{...(method==='get'?bodyOrOpts:opts),method:method.toUpperCase(),...(method==='post'?{headers:{'Content-Type':'application/json'},body:JSON.stringify(bodyOrOpts)}:{})});if(!r.ok)throw Object.assign(Error(await r.text()),{status:r.status});return r.json();};export const useAppApi=()=>api;export const useNavigate=()=>()=>{};`,loader:'js'}));}}]});
 const state={config:{enabled:false},items:[],clusters:[],links:[],reports:[],questions:[],runtime:{status:'running',phase:'Building initial knowledge',error:'The actual worker needs attention.'},budget:{remaining_seconds:1800},stats:{total:20,analyzed:3,pending:17,clusters:0,links:0},initialization:{id:'initial-read-fixture',status:'running',capture_complete:true,worker_active:true,total:20,analyzed:3,pending:17,budget_seconds:14400,charged_seconds:200,remaining_seconds:14200,source_progress:{read:20}}};
 let browser,statusCount=0,active=0,peak=0;const release=deferred(),firstLoad=deferred(),calls=[];
 try{browser=await chromium.launch({headless:true,channel:'chrome',timeout:20000});const page=await browser.newPage({viewport:{width:1100,height:900}});page.setDefaultTimeout(10000);const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.addInitScript(()=>{const interval=window.setInterval;window.setInterval=(fn,delay,...args)=>interval(fn,delay===10000?150:delay===2000?100:delay,...args);});
  await page.route('http://progress.test/**',async route=>{
   const req=route.request(),name=new URL(req.url()).pathname;
   if(name==='/app.js')return route.fulfill({contentType:'text/javascript',body:await fs.readFile(path.join(tmp,'app.js'))});
   if(name==='/'){return route.fulfill({contentType:'text/html',body:'<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><style>:root{--bg:#fff;--text:#17222d;--card:#fff;--muted:#65727b;--accent:#087f68;--accent-fg:#fff;--border:#dce1e4;--bg-hover:#f2f5f4;--danger:#a42233}html,body,#root{height:100%;margin:0}</style></head><body><div id="root"></div><script type="module" src="/app.js"></script></body></html>'});}
   const body=req.method()==='POST'?JSON.parse(req.postData()||'{}'):null;calls.push({name,body});active++;peak=Math.max(peak,active);
   try{
    if(name.endsWith('/brain_state')){await firstLoad.promise;return await route.fulfill({json:state});}
    if(name.endsWith('/brain_initialize')&&body.action==='status'){
     statusCount++;if(statusCount<=3)return await route.fulfill({status:502,contentType:'text/html',body:'<html>Bad gateway: '+('database is locked; '.repeat(500))+'</html>'});
     if(statusCount===4)await release.promise;
     return await route.fulfill({json:{initialization:state.initialization,runtime:state.runtime,stats:state.stats}});
    }
    return await route.fulfill({status:400,body:'Unexpected fixture mutation'});
   }finally{active--;}
  });
  await page.goto('http://progress.test/');await page.locator('main').getByText('Loading your knowledge…',{exact:true}).waitFor();assert.equal(await page.getByRole('button',{name:'Build initial knowledge',exact:true}).count(),0,'pending first read must not show the empty setup action');assert.equal((await page.locator('main').innerText()).includes('undefined'),false);firstLoad.resolve();await page.getByRole('alert').filter({hasText:'The actual worker needs attention.'}).waitFor();const warning=page.getByRole('alert').filter({hasText:PROGRESS_READ_MESSAGE});await warning.waitFor();assert.equal((await warning.innerText()).includes('<html>'),false);
  await new Promise(resolve=>setTimeout(resolve,650));assert.equal(statusCount,4,'interval ticks cannot start another status request while the slow recovery read is outstanding');assert.equal(peak,1,'state and initialization status requests never overlap');
  release.resolve();await warning.waitFor({state:'detached'});await page.getByRole('alert').filter({hasText:'The actual worker needs attention.'}).waitFor();assert.equal(calls.filter(call=>call.body&&call.body.action!=='status').length,0,'read failures never issue start, stop or capture commands');assert.equal(calls.some(call=>call.name.endsWith('/brain_stop')),false);assert.deepEqual(errors,[]);
 }finally{firstLoad.resolve();release.resolve();await browser?.close();await fs.rm(tmp,{recursive:true,force:true});}
});
test('only transient reads retry, within a fixed allowance; recovered reads clear the transient signal',async()=>{
 let count=0;const events=[],delays=[],api={get:async()=>{count++;if(count<=3)throw Object.assign(Error('<html>gateway body</html>'),{status:502});return {runtime:{error:'A real worker error remains in state'}};}};
 const reads=createProgressReader(api,{sleep:async ms=>delays.push(ms),onFailure:error=>events.push(error.message),onRecovered:()=>events.push('recovered')});
 await assert.rejects(reads.state(),error=>error.progressRead&&error.transient&&error.message===PROGRESS_READ_MESSAGE);assert.equal(count,3);assert.deepEqual(delays,[500,1500]);assert.equal(events[0],PROGRESS_READ_MESSAGE);assert.equal(events[0].includes('html'),false);
 const state=await reads.state();assert.equal(state.runtime.error,'A real worker error remains in state');assert.deepEqual(events,[PROGRESS_READ_MESSAGE,'recovered']);
});
test('read timeouts retry but access errors do not; no command can be replayed through the reader',async()=>{
 const calls=[];let statuses=0;const api={get:async()=>{calls.push('state');throw Object.assign(Error('Forbidden'),{status:403});},post:async(path,body)=>{calls.push(body.action);statuses++;if(statuses===1)throw Object.assign(Error('Read timed out'),{name:'TimeoutError'});return {ok:true};}};
 const reads=createProgressReader(api,{sleep:async()=>{}});await assert.rejects(reads.state(),error=>error.progressRead&&!error.transient);assert.equal(calls.filter(c=>c==='state').length,1);assert.deepEqual(await reads.initializationStatus('initial-a'),{ok:true});assert.deepEqual(calls,['state','status','status']);assert.deepEqual(Object.keys(reads).sort(),['initializationStatus','state']);
 for(const status of [502,503,504])assert.equal(transientProgressRead({status}),true);for(const status of [400,401,403,409,500])assert.equal(transientProgressRead({status,message:'Request failed'}),false);
 assert.equal(transientProgressRead({status:403,message:'A log entry mentions 502'}),false,'an actual access-denied status is authoritative over response text');
});
