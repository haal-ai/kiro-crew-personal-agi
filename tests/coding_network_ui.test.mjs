import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
import {hostStyles} from './host_styles.mjs';
const host=process.env.KIROCREW_SOURCE;

test('initiative network and selected coding-history capture work without implicit writes',{skip:!host,timeout:60000},async()=>{
 const website=path.join(host,'website'),require=createRequire(path.join(website,'package.json')),
  {chromium}=require('playwright'),esbuild=require('esbuild'),root=path.resolve(import.meta.dirname,'..'),calls=[];
 const view={initiatives:[{id:'a',title:'Local AI',why:'Test a private AI stack.',topic_ids:['shared']},{id:'b',title:'Learning',why:'Explain what we learn.',topic_ids:['shared']}],
  topics:[{id:'shared',title:'KV cache'},{id:'candidate',title:'Routing'},{id:'orphan',title:'Other work'}],folders:[],
  mapping:{proposals:[{status:'proposed',kind:'topic',initiative_id:'a',target:{id:'candidate'}}]}};
 const build=await esbuild.build({stdin:{contents:`
  import React,{useState} from 'react';import {createRoot} from 'react-dom/client';
  import Network from './ui/initiative_network.mjs';import Coding from './ui/coding_history.mjs';
  const api={get:async url=>(await fetch(url)).json(),post:async(url,body)=>{const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});return r.json();}};
  function App(){const [selected,onSelect]=useState(''),[initiative,onInitiative]=useState(''),[ids,setIds]=useState([]);return React.createElement('main',{},
   React.createElement(Network,{api,selected,selectedInitiative:initiative,onSelect:id=>{onInitiative('');onSelect(id);},onSelectInitiative:id=>{onSelect('');onInitiative(id);},
    links:[{id:'topic-link',from_id:'shared',to_id:'orphan',score:.8,status:'active'}]}),
   React.createElement('output',{'data-testid':'selection'},initiative||selected),
   React.createElement(Coding,{api,query:'Personal AGI',onCaptured:setIds}),React.createElement('output',{'data-testid':'captured'},ids.join(',')));}
  createRoot(document.getElementById('root')).render(React.createElement(App));`,resolveDir:root},bundle:true,write:false,format:'esm',
  nodePaths:[path.join(website,'node_modules')],define:{'process.env.NODE_ENV':'"development"'}});
 const css=await hostStyles(website),tokens=await fs.readFile(path.join(website,'src/styles/design-tokens.css'),'utf8');
 const browser=await chromium.launch({headless:true,channel:'chrome'});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.setDefaultTimeout(10000);page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://work.test/**',async route=>{
   const request=route.request(),url=new URL(request.url());
   if(url.pathname==='/app.js')return route.fulfill({contentType:'text/javascript',body:build.outputFiles[0].text});
   if(url.pathname==='/host.css')return route.fulfill({contentType:'text/css',body:css+'\n'+tokens});
   if(url.pathname.endsWith('/initiatives'))return route.fulfill({json:view});
   if(url.pathname.endsWith('/coding_history')){
    const body=request.postDataJSON();calls.push(body);
    if(body.action==='capture')return route.fulfill({json:{evidence_ids:['saved-one']}});
    return route.fulfill({json:{query:body.query,providers:body.providers,items:[{id:'one',revision:'reviewed',provider:'codex',title:'Codex: Personal AGI history',path:'.codex/sessions/rollout-one.jsonl',
     source_date:null,text:'The user asks why. <script>window.injected=true</script> The agent records a decision.'}],
     coverage:{scanned_files:1,unsearched_files:2,bounded_files:0,unreadable_files:0,unavailable_providers:[],window_start:body.offset,next_offset:2},limits:['Only selected conversation excerpts are included.']}});
   }
   return route.fulfill({contentType:'text/html',body:'<!doctype html><html data-theme="light"><head><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/host.css"><style>body{margin:0;color:var(--text);background:var(--bg);font:14px sans-serif}main{max-width:1000px;margin:auto;padding:16px;box-sizing:border-box}.pb-card{margin:20px 0;padding:14px;border:1px solid var(--border);border-radius:10px}.pb-row{display:flex;gap:10px;flex-wrap:wrap}button,input,select{font:inherit;max-width:100%;box-sizing:border-box}button{padding:8px;color:var(--text);background:var(--card);border:1px solid var(--border)}input{padding:8px}pre{overflow-wrap:anywhere}output{display:block}</style></head><body><div id="root"></div><script type="module" src="/app.js"></script></body></html>'});
  });
  await page.goto('http://work.test/');
  const network=page.getByRole('region',{name:'Initiative and topic network',exact:true});
  await network.getByRole('group',{name:'Interactive initiative and topic network'}).waitFor();
  assert.equal(await network.locator('[data-source-id="shared"]').count(),1);
  assert.equal(await network.locator('[data-edge-type="membership"]').count(),3);
  await network.getByRole('button',{name:'Select initiative Local AI',exact:true}).focus();await page.keyboard.press('Enter');
  await page.getByTestId('selection').filter({hasText:'a'}).waitFor();
  await network.getByText('Network layers',{exact:true}).click();
  await network.getByRole('checkbox',{name:'Show unreviewed suggestions',exact:true}).uncheck();
  assert.equal(await network.locator('[data-edge-state="candidate"]').count(),0);
  await network.getByLabel('Choose an initiative or topic').selectOption(JSON.stringify(['topic','orphan']));
  await network.locator('[data-source-id="orphan"]').waitFor();
  assert.equal(await network.locator('[data-edge-type="membership"]').count(),2);
  await network.getByRole('checkbox',{name:'Show topic-to-topic connections',exact:true}).check();
  assert.equal(await network.locator('[data-edge-type="topic"]').count(),1);
  for(const theme of ['light','dark','high-contrast'])for(const width of [1440,390,320]){
   await page.setViewportSize({width,height:1000});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
   await network.getByRole('button',{name:'Fit initiative network',exact:true}).click();
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),theme+' '+width+' fits');
  }
  assert.equal(calls.length,0,'network controls never capture or approve evidence');
  const coding=page.getByRole('region',{name:'Coding conversation sources',exact:true});
  await coding.getByRole('checkbox',{name:'codex',exact:true}).check();
  await coding.getByRole('button',{name:'Search conversation exports',exact:true}).click();
  await coding.getByText('Codex: Personal AGI history',{exact:true}).click();
  assert.equal(await page.evaluate(()=>window.injected||false),false,'imported source text is never HTML');
  assert.equal(calls.some(c=>c.action==='capture'),false,'search does not capture');
  await coding.getByRole('checkbox',{name:'Include Codex: Personal AGI history',exact:true}).check();
  await coding.getByRole('button',{name:'Save 1 selected excerpts',exact:true}).click();
  await page.getByTestId('captured').filter({hasText:'saved-one'}).waitFor();
  assert.deepEqual(calls.find(c=>c.action==='capture').selected,[{id:'one',revision:'reviewed'}]);
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
