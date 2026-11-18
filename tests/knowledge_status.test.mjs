import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import path from 'node:path';
const host=process.env.KIROCREW_SOURCE;

async function tools(){
 const require=createRequire(path.join(host,'website/package.json'));
 return {esbuild:require('esbuild'),chromium:require('playwright').chromium};
}

test('completed topic status uses current counts and is not a claim of full coverage',{skip:!host},async()=>{
 const {esbuild}=await tools(),build=await esbuild.build({entryPoints:[path.resolve(import.meta.dirname,'../ui/topic_pages.mjs')],
  bundle:true,write:false,format:'esm',platform:'node',nodePaths:[path.join(host,'website/node_modules')]});
 const {topicsView}=await import('data:text/javascript;base64,'+Buffer.from(build.outputFiles[0].text).toString('base64'));
 const saved={status:'completed',topics_total:134,topics_done:134,current_topics:137,pages_saved:140};
 const view=topicsView(saved);
 assert.match(view.text,/137 current topics/);
 assert.equal(view.percent,null,'an old completed build does not show 100% current coverage');
 assert.match(topicsView({...saved,current_topics:0}).title,/No current topic pages/);
 const interrupted=topicsView(saved,{interrupted:true});
 assert.equal(interrupted.tone,'warn');
 assert.equal(interrupted.action,null,'unsettled work cannot start another update');
 const stale=topicsView({...saved,topics_needing_refresh:4});
 assert.equal(stale.tone,'warn');assert.match(stale.text,/4 topic pages need a refresh/);
 for(const status of ['paused','failed','interrupted']){
  assert.equal(topicsView({status,mode:'daily'}).action,'update','resuming an update never regroups topics');
 }
});

test('status read failure is recoverable and never displays an empty successful build',{skip:!host,timeout:30000},async()=>{
 const {esbuild,chromium}=await tools(),root=path.resolve(import.meta.dirname,'..');
 const build=await esbuild.build({stdin:{resolveDir:root,contents:`
 import React from 'react';import {createRoot} from 'react-dom/client';
 import {TopicsPanel} from './ui/topic_pages.mjs';import Status from './ui/knowledge_status.mjs';
 const state={config:{enabled:true,daily_enabled:true},coverage:[{source:'Selected repository',status:'partial',detail:'One file is unreadable.'}],evidence_counts:{in_topics:2806,eligible_not_in_topics:583},
  initiative_status:{total:9,draft:9,topic_links:0,folder_links:0,pending:142,unmapped:9}};
 const api={get:async path=>{const r=await fetch(path);if(!r.ok)throw Error('Status service is unavailable');return r.json()},
  post:async()=>{throw Error('No writes permitted')}};
 createRoot(document.getElementById('root')).render(React.createElement(React.Fragment,null,
  React.createElement(TopicsPanel,{api,state}),React.createElement(Status,{state,onReview:()=>window.reviewOpened=true})));`},
  bundle:true,write:false,format:'esm',nodePaths:[path.join(host,'website/node_modules')],define:{'process.env.NODE_ENV':'"production"'}});
 let unavailable=true;const calls=[],errors=[],browser=await chromium.launch({headless:true,channel:'chrome'});let page;
 try{
  page=await browser.newPage();page.setDefaultTimeout(8000);page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://status.localhost/**',route=>{
   const url=new URL(route.request().url());calls.push(url.pathname);
   if(url.pathname==='/app.mjs')return route.fulfill({contentType:'text/javascript',body:build.outputFiles[0].text});
   if(url.pathname.endsWith('/topics_status'))return route.fulfill({status:unavailable?503:200,contentType:'application/json',
    body:JSON.stringify(unavailable?{error:'Unavailable'}:{status:'completed',topics_total:134,topics_done:134,current_topics:137,pages_saved:137})});
   if(url.pathname.startsWith('/api/'))return route.fulfill({status:500,body:'Unexpected fixture API'});
   return route.fulfill({contentType:'text/html',body:'<!doctype html><html><div id="root"></div><script type="module" src="/app.mjs"></script></html>'});
  });
  await page.goto('http://status.localhost/');
  const panel=page.getByRole('region',{name:'What is happening now',exact:true});
  await panel.getByRole('heading',{name:'Unable to read topic status',exact:true}).waitFor();
  assert.equal(await panel.getByRole('button',{name:'Build topic pages',exact:true}).count(),0);
  unavailable=false;
  await panel.getByRole('button',{name:'Retry topic status',exact:true}).click();
  await panel.getByText(/137 current topics/).waitFor();
  assert.equal(await panel.getByRole('alert').count(),0,'a successful read clears the old error');
  assert.equal(await panel.getByRole('progressbar').count(),0);
  await panel.getByRole('button',{name:'Daily update: on · turn off',exact:true}).waitFor();
  await page.getByText('583 eligible sources are not linked to a topic.',{exact:true}).waitFor();
  await page.getByText('Collection checks with gaps: 1',{exact:true}).click();
  await page.getByText('Selected repository: One file is unreadable.',{exact:true}).waitFor();
  await page.getByText('142 candidate links await review.',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Review mappings',exact:true}).click();
  assert.equal(await page.evaluate(()=>window.reviewOpened),true);
  assert.equal(calls.some(c=>c.endsWith('/brain_state')),false,'status reuses the already loaded parent configuration');
  assert.deepEqual(errors,[]);
 }catch(error){console.error('Status browser errors:',errors,'Body:',await page?.locator('body').innerText());throw error;}
 finally{await browser.close();}
});
