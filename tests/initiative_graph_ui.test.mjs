import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
const host=process.env.KIROCREW_SOURCE;

test('initiative map distinguishes saved and candidate links, explains overlap and stays read-only',{skip:!host,timeout:60000},async()=>{
 const root=path.resolve(import.meta.dirname,'..'),require=createRequire(path.join(host,'website/package.json'));
 const {chromium}=require('playwright'),esbuild=require('esbuild');
 const entry=`
 import React from 'react';import {createRoot} from 'react-dom/client';import Map from './ui/knowledge_initiatives.mjs';
 const view={initiatives:[{id:'a',title:'Local AI',why:'Measure private inference.',status:'draft',topic_ids:['t']},
 {id:'b',title:'Training',why:'Teach measured findings.',status:'active',topic_ids:['t']}],
 topics:[{id:'t',title:'KV cache'},{id:'u',title:'Routing'}],folders:[],
 mapping:{proposals:[{id:'pa',status:'proposed',kind:'topic',initiative_id:'a',target:{id:'u'}},
 {id:'pb',status:'proposed',kind:'topic',initiative_id:'b',target:{id:'u'}},
 {id:'stale',status:'proposed',stale:true,kind:'topic',initiative_id:'a',target:{id:'hidden'}}]}};
 window.calls=[];let fail=true;
 const api={get:async path=>{window.calls.push({method:'GET',path});if(fail){fail=false;throw Error('Fixture read unavailable');}return view;},
 post:async()=>{throw Error('Writes are forbidden');}};
 function Fixture(){const [selected,setSelected]=React.useState('');return React.createElement('div',{style:{maxWidth:900,margin:'auto'}},
 React.createElement('p',{},'Selected topic: '+selected),React.createElement(Map,{api,selectedTopic:selected,onSelectTopic:setSelected,onManage:id=>window.managed=id}));}
 createRoot(document.getElementById('root')).render(React.createElement(Fixture));`;
 const build=await esbuild.build({stdin:{contents:entry,resolveDir:root},bundle:true,write:false,format:'esm',
  nodePaths:[path.join(host,'website/node_modules')],define:{'process.env.NODE_ENV':'"production"'}});
 const browser=await chromium.launch({headless:true,channel:'chrome'}),errors=[];
 try{
  const page=await browser.newPage({viewport:{width:1200,height:1000}});page.setDefaultTimeout(10000);page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://initiative-map.localhost/**',route=>new URL(route.request().url()).pathname==='/app.mjs'
   ?route.fulfill({contentType:'text/javascript',body:build.outputFiles[0].text})
   :route.fulfill({contentType:'text/html',body:`<!doctype html><html><meta name="viewport" content="width=device-width,initial-scale=1">
   <style>*{box-sizing:border-box}body{margin:0;padding:12px;font:15px Georgia;color:var(--text);background:var(--bg)}
   :root{--bg:#fff;--text:#123;--muted:#465;--border:#789;--accent:#175;--bg-hover:#eee}.pb-row{display:flex;gap:8px}.pb-list{padding-left:20px}
   [data-theme=dark]{--bg:#152625;--text:#fff;--muted:#ccd;--border:#789;--accent:#bfe;--bg-hover:#234}</style>
   <div id="root"></div><script type="module" src="/app.mjs"></script></html>`}));
  await page.goto('http://initiative-map.localhost/');
  await page.getByRole('alert').getByText('Fixture read unavailable',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Retry initiative map',exact:true}).click();
  const map=page.getByRole('region',{name:'Initiative knowledge map',exact:true});
  await map.getByRole('button',{name:'Open topic KV cache',exact:true}).waitFor();
  assert.equal(await map.locator('.pim-edge[stroke-dasharray]').count(),1);
  assert.equal(await map.locator('.pim-edge:not([stroke-dasharray])').count(),1);
  await map.getByRole('button',{name:'Open topic KV cache',exact:true}).focus();await page.keyboard.press('Enter');
  await page.getByText('Selected topic: t',{exact:true}).waitFor();
  await map.getByRole('checkbox',{name:'Show unreviewed suggestions',exact:true}).uncheck();
  assert.equal(await map.getByRole('button',{name:'Open topic Routing',exact:true}).count(),0);
  await map.getByRole('button',{name:'Between initiatives',exact:true}).click();
  await map.getByRole('button',{name:'Focus initiative Training',exact:true}).waitFor();
  await map.getByText('Why these initiatives connect',{exact:true}).click();
  await map.getByText('Saved topic: KV cache',{exact:true}).waitFor();
  assert.equal(await map.locator('.pim-edge[stroke-dasharray]').count(),0);
  await map.getByRole('checkbox',{name:'Show unreviewed suggestions',exact:true}).check();
  await map.getByText('Suggested topic: Routing',{exact:true}).waitFor();
  const proof=path.join(root,'proof/initiative-graph');await fs.mkdir(proof,{recursive:true});
  for(const width of [1200,390,320])for(const theme of ['light','dark','contrast']){
   await page.setViewportSize({width,height:950});
   await page.emulateMedia({forcedColors:theme==='contrast'?'active':'none',colorScheme:theme==='light'?'light':'dark'});
   await page.evaluate(t=>document.documentElement.dataset.theme=t,theme);
   await page.waitForFunction(()=>{const e=document.querySelector('.pim-viewport'),s=e?.querySelector('svg');return e&&s&&Math.abs(Number(s.getAttribute('width'))-Math.floor(e.getBoundingClientRect().width-2))<=2;});
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'no overflow '+width+' '+theme);
   assert.ok(await map.locator('.pim-node text').evaluateAll(nodes=>nodes.every(n=>parseFloat(getComputedStyle(n).fontSize)>=10)));
   await page.screenshot({path:path.join(proof,'map-'+width+'-'+theme+'.png'),fullPage:true});
  }
  await map.getByRole('button',{name:'Review links for this initiative',exact:true}).click();
  assert.equal(await page.evaluate(()=>window.managed),'a');
  assert.deepEqual(await page.evaluate(()=>window.calls.map(c=>c.method)),['GET','GET']);
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
