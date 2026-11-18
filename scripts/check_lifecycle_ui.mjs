// Actual source UI and both apps' HTTP routes. Synthetic identities/evidence and
// fake native inference are explicit; no install or live-model claim is made.
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import vm from 'node:vm';
import {spawn} from 'node:child_process';
const root=path.resolve(import.meta.dirname,'..'),canvas=process.env.CANVAS_SOURCE,host=process.env.KIROCREW_SOURCE;
if(!canvas||!host)throw Error('Set existing CANVAS_SOURCE and KIROCREW_SOURCE; no dependencies are downloaded.');
const require=createRequire(path.join(canvas,'package.json')),{chromium}=require('playwright'),{build}=require('esbuild');
const {loaderSurface}=await import(pathToFileURL(path.join(canvas,'scripts/export.mjs')));
const proof=path.join(root,'test-results/lifecycle');fs.mkdirSync(proof,{recursive:true});
const origin=process.env.LIFECYCLE_PREVIEW_ORIGIN||'http://127.0.0.1:18973';
if(!/^http:\/\/127\.0\.0\.1:\d+$/.test(origin))throw Error('Use an explicit loopback preview origin.');
const cache=path.join(process.env.HOME,'Library/Caches/ms-playwright');
const revision=fs.readdirSync(cache).filter(n=>/^chromium-\d+$/.test(n)).sort((a,b)=>Number(b.split('-')[1])-Number(a.split('-')[1]))[0];
const browser=await chromium.launch({executablePath:path.join(cache,revision,'chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'),headless:true});
const server=spawn(process.env.KIROCREW_PYTHON||path.join(host,'.venv/bin/python'),['scripts/lifecycle_preview.py','--data-dir',path.join(proof,'fixture-'+Date.now()),'--canvas-source',canvas,'--port',new URL(origin).port],{cwd:root,stdio:['ignore','pipe','pipe']});
let serverLog='';server.stderr.on('data',chunk=>{serverLog+=String(chunk);});
const results=[];
try{
 const context=await browser.newContext({extraHTTPHeaders:{'X-Preview-User':'alpha'},viewport:{width:1280,height:850}}),page=await context.newPage(),errors=[];
 page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(12000);
 const post=async data=>{const response=await context.request.post(origin+'/api/apps/personal-hub/lifecycle_history',{data});assert.equal(response.status(),200,await response.text());return response.json();};
 for(let attempt=0;attempt<80;attempt++){try{await context.request.get(origin,{timeout:500});break;}catch(error){if(attempt===79)throw Error('Preview did not start: '+serverLog);await new Promise(resolve=>setTimeout(resolve,100));}}
 await page.goto(origin);
 await page.getByRole('heading',{name:'Lifecycle history',exact:true}).waitFor();
 const create=async(kind,id,title)=>{
  await page.getByLabel('Lifecycle subject type').selectOption(kind);
  if(kind==='application')await page.getByLabel('Application for lifecycle history').fill(id);
  else await page.getByLabel('Knowledge subject for lifecycle history').selectOption(id);
  await page.getByRole('button',{name:'Prepare evidence',exact:true}).click();
  await page.getByRole('region',{name:'Lifecycle evidence preview'}).waitFor();
  await page.getByRole('button',{name:'Generate history',exact:true}).click();
  await page.getByRole('heading',{name:title+' · revision 1',exact:true}).waitFor();
  const status=await post({action:'status'}),history=status.histories.find(h=>h.target.id===id&&h.target.type===kind);
  assert.ok(history);return history;
 };
 const app=await create('application','sample-app','sample-app');
 const before=(await post({action:'status',history_id:app.id})).revision;
 assert.equal(before.number,1);
 await page.getByRole('button',{name:'Issues',exact:true}).click();
 await page.getByText('Unresolved issue',{exact:true}).click();
 await page.getByText('No verified fix was supplied.',{exact:true}).waitFor();
 await page.getByRole('button',{name:'Evidence',exact:true}).click();
 await page.getByText('S1 · Sample app original · version 1',{exact:true}).click();
 await page.getByText(/On 2026-01-01 the user requested/,{exact:false}).waitFor();
 await context.request.post(origin+'/fixture/change');
 await page.getByRole('button',{name:'Refresh history status',exact:true}).click();
 await page.getByText('Supporting knowledge changed. This revision remains historical; prepare an update.',{exact:true}).waitFor();
 await page.getByRole('button',{name:'Prepare update',exact:true}).click();
 await page.getByRole('button',{name:'Generate history',exact:true}).click();
 await page.getByRole('heading',{name:'sample-app · revision 2',exact:true}).waitFor();
 const after=await post({action:'status',history_id:app.id});assert.equal(after.revisions.length,2);
 const earlier=(await post({action:'status',history_id:app.id,revision_id:before.id})).revision;
 assert.deepEqual(earlier,before,'earlier revision remains byte-equivalent logical JSON');
 await page.getByLabel('Lifecycle revision').selectOption(before.id);
 await page.getByRole('heading',{name:'sample-app · revision 1',exact:true}).waitFor();
 await page.reload();await page.getByLabel('Saved lifecycle history').selectOption(app.id);
 await page.getByRole('heading',{name:'sample-app · revision 2',exact:true}).waitFor();
 results.push({check:'application create/reopen/update/earlier-revision',passed:true});
 const cluster=await create('cluster','root','Sample root'),subcluster=await create('subcluster','child','Sample child');
 results.push({check:'cluster and subcluster source UI creation',passed:true});
 for(const theme of ['light','dark']){
  await page.evaluate(t=>document.documentElement.setAttribute('data-theme',t),theme);
  await page.screenshot({path:path.join(proof,'app-'+theme+'.png'),fullPage:true});
 }
 const beta=await browser.newContext({extraHTTPHeaders:{'X-Preview-User':'beta'}});
 const betaStatus=await beta.request.post(origin+'/api/apps/personal-hub/lifecycle_history',{data:{action:'status'}});
 assert.equal(betaStatus.status(),200);assert.deepEqual((await betaStatus.json()).histories,[]);
 const forbidden=await beta.request.post(origin+'/api/apps/personal-hub/lifecycle_history',{data:{action:'status',history_id:app.id}});
 assert.equal(forbidden.status(),400);await beta.close();
 const anonymous=await browser.newContext();assert.equal((await anonymous.request.post(origin+'/api/apps/personal-hub/lifecycle_history',{data:{action:'status'}})).status(),401);await anonymous.close();
 results.push({check:'authenticated HTTP isolation and anonymous refusal',passed:true});

 const publications=[];
 for(const history of [app,cluster,subcluster]){
  await page.getByLabel('Saved lifecycle history').selectOption(history.id);
  const saved=(await post({action:'status',history_id:history.id})).revision;
  await page.getByRole('heading',{name:history.target.title+' · revision '+saved.number,exact:true}).waitFor();
  const value=await post({action:'canvas_source',history_id:history.id,revision_id:saved.id});
  await page.evaluate(()=>{globalThis.__previewNavigation=null;});
  await page.getByRole('button',{name:'Open in Canvas',exact:true}).click();
  await page.waitForFunction(()=>typeof globalThis.__previewNavigation==='string');
  const navigation=await page.evaluate(()=>globalThis.__previewNavigation);
  const name=new URL(navigation,origin).searchParams.get('canvas');assert.ok(name);
  const endpoint=origin+'/api/apps/canvas/canvas/'+encodeURIComponent(name);
  const read=await context.request.get(endpoint);assert.equal(read.status(),200,await read.text());
  const published=await read.json();assert.equal(published.source,value.source);
  const body={scope:'account',name:value.name,source:value.source,prompt:value.prompt,canvasType:value.canvasType,sources:value.sources,managed:value.managed};
  const retry=await context.request.post(origin+'/api/apps/canvas/canvas',{data:body});assert.equal(retry.status(),200);assert.equal((await retry.json()).idempotent,true);
  const conflict=await context.request.post(origin+'/api/apps/canvas/canvas',{data:{...body,managed:{...body.managed,reportDigest:'0'.repeat(64)}}});assert.equal(conflict.status(),409);
  const stranger=await browser.newContext({extraHTTPHeaders:{'X-Preview-User':'beta'}});
  for(const suffix of ['','/export'])assert.equal((await stranger.request.get(endpoint+suffix)).status(),404);
  for(const suffix of ['/meta','/data','/refresh'])assert.equal((await stranger.request.post(endpoint+suffix,{data:{}})).status(),404);
  const foreignList=await stranger.request.get(origin+'/api/apps/canvas/canvases');assert.equal(foreignList.status(),200);assert.ok(!(await foreignList.text()).includes(name));await stranger.close();
  const file=path.join(proof,history.target.type+'.canvas.tsx');fs.writeFileSync(file,value.source);publications.push(value);
  const exported=await context.request.get(endpoint+'/export?theme=light',{timeout:30000});assert.equal(exported.status(),200,await exported.text());
  fs.writeFileSync(path.join(proof,history.target.type+'.html'),await exported.body());
 }
 results.push({check:'source UI publishes exact revision into account-owned Canvas; idempotent retry, immutable conflict, foreign read/export/meta/data/list protection, Canvas HTTP export',passed:true});
 const installed=path.join(process.env.HOME,'.kiro/crew/apps/canvas/ui/index.mjs');
 const loader=fs.readFileSync(installed,'utf8'),frameFunction=loader.slice(loader.indexOf('function buildFrameDoc('),loader.indexOf('\nfunction CanvasFrame(')),{palette}=loaderSurface(loader);
 const reactURL='https://esm.sh/react@18.3.1';
 async function module(contents,externalReact=false){const out=await build({stdin:{contents,resolveDir:canvas},bundle:true,write:false,format:'esm',platform:'browser',define:{'process.env.NODE_ENV':'"production"'},banner:externalReact?{js:`import React from '${reactURL}'; const require=id=>{if(id==='${reactURL}')return React;throw Error(id)}`}:undefined,plugins:externalReact?[{name:'shared-react',setup(b){b.onResolve({filter:/^react$/},()=>({path:reactURL,external:true}))}}]:[]});return out.outputFiles[0].text;}
 const modules={
  [reactURL]:await module('import React from "react";export default React;export const {useState,useEffect,useRef,useMemo,useCallback,createContext,useContext,createElement,Fragment}=React;'),
  'https://esm.sh/react-dom@18.3.1/client':await module('import * as Client from "react-dom/client";export const {createRoot,hydrateRoot}=Client;export default Client;',true),
  'https://esm.sh/react@18.3.1/jsx-runtime':await module('import * as Runtime from "react/jsx-runtime";export const {jsx,jsxs,Fragment}=Runtime;export default Runtime;',true),
  'https://cdn.jsdelivr.net/npm/esbuild-wasm@0.24.0/esm/browser.min.js':fs.readFileSync(path.join(canvas,'node_modules/esbuild-wasm/esm/browser.min.js'),'utf8')
 };
 modules['https://esm.sh/react@18.3.1/es2022/react.mjs']=modules[reactURL];
 modules['https://esm.sh/react@18.3.1/es2022/jsx-runtime.mjs']=modules['https://esm.sh/react@18.3.1/jsx-runtime'];
 modules['https://esm.sh/react-dom@18.3.1/es2022/client.mjs']=modules['https://esm.sh/react-dom@18.3.1/client'];
 modules['https://esm.sh/react-dom@18.3.1/es2022/react-dom.mjs']=await module('import ReactDOM from "react-dom";export default ReactDOM;export const {createRoot,hydrateRoot,createPortal,flushSync,__SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED}=ReactDOM;',true);
 async function exercise(page){
  const f=page.frameLocator('iframe');await f.getByRole('heading',{level:1,name:/^(sample-app|Sample root|Sample child)$/}).waitFor();
  await f.getByRole('button',{name:'Issues',exact:true}).click();await f.getByText('Unresolved issue',{exact:false}).click();await f.getByRole('heading',{name:'Attempted fixes',exact:true}).waitFor();
  await f.getByRole('button',{name:'Changes',exact:true}).click();assert.equal(await f.getByRole('table').count(),1);
  await f.getByRole('button',{name:'Evidence',exact:true}).click();assert.equal(await f.getByRole('table').count(),1);
  await f.getByRole('textbox',{name:'Search this history',exact:true}).fill('not-in-any-source');assert.equal(await f.locator('section details').count(),0);
  await f.getByRole('textbox',{name:'Search this history',exact:true}).fill('');
  const source=f.getByRole('button',{name:/^S1 · /});await source.click({position:{x:15,y:15}});
  await f.getByText('Origin metadata',{exact:true}).first().waitFor({state:'visible'});
  assert.equal(await source.getAttribute('aria-expanded'),'true','first click opens evidence');
  await source.click({position:{x:15,y:15}});
  assert.equal(await source.getAttribute('aria-expanded'),'false','second click closes evidence');
  await f.getByRole('button',{name:'History',exact:true}).click();
  await f.getByRole('button',{name:'S1',exact:true}).first().click();await f.getByRole('heading',{name:'Coverage and omissions',exact:true}).waitFor();
  await f.getByText('Origin metadata',{exact:true}).first().waitFor({state:'visible'});
 }
 for(let index=0;index<publications.length;index++){
  const value=publications[index];
  for(const theme of ['light','dark']){
   const doc=vm.runInNewContext(`const BUILTIN=${palette};${frameFunction};buildFrameDoc(source,{},BUILTIN[theme])`,{source:value.source,theme});
   const c=await browser.newContext({viewport:{width:1280,height:900}});const unmapped=[];
   await c.route('**/*',async route=>{const url=route.request().url();if(modules[url])return route.fulfill({body:modules[url],contentType:'text/javascript',headers:{'Access-Control-Allow-Origin':'*'}});if(url==='https://esm.sh/esbuild-wasm@0.24.0/esbuild.wasm')return route.fulfill({body:fs.readFileSync(path.join(canvas,'node_modules/esbuild-wasm/esbuild.wasm')),contentType:'application/wasm',headers:{'Access-Control-Allow-Origin':'*'}});unmapped.push(url);return route.abort();});
   const p=await c.newPage();p.setDefaultTimeout(10000);const failures=[];p.on('pageerror',e=>failures.push(e.message));
   await p.setContent('<iframe sandbox="allow-scripts" style="width:100%;height:850px;border:0"></iframe>');await p.locator('iframe').evaluate((f,doc)=>{f.srcdoc=doc},doc);
   try{await exercise(p);}catch(error){console.error('Installed loader body:',await p.frames()[1].locator('body').innerText());console.error('Page errors:',failures,'unmapped requests:',unmapped);throw error;}assert.deepEqual(failures,[]);assert.deepEqual(unmapped,[]);
   await p.screenshot({path:path.join(proof,'canvas-'+index+'-'+theme+'.png'),fullPage:true});await c.close();
  }
  const offline=await browser.newContext({offline:true}),p=await offline.newPage(),network=[];
  p.on('request',r=>{if(/^https?:/.test(r.url()))network.push(r.url());});await p.goto(pathToFileURL(path.join(proof,['application','cluster','subcluster'][index]+'.html')).href);
  await exercise(p);assert.deepEqual(network,[]);await offline.close();
 }
 results.push({check:'all three generated reports: four tabs, tables, search, citations, evidence expansion, light/dark through unchanged installed Canvas loader',passed:true});
 results.push({check:'all three Canvas-owned standalone exports render interactively offline',passed:true});
 assert.deepEqual(errors,[]);
 fs.writeFileSync(path.join(proof,'validation.json'),JSON.stringify({mode:'isolated source UI + real HTTP routes + fake model; installed loader unchanged; no app installation',results,pageErrors:errors.length},null,2));
 console.log(JSON.stringify(results,null,2));await context.close();
}finally{server.kill('SIGINT');await browser.close();}
