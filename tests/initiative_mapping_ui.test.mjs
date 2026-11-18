import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import path from 'node:path';
const host=process.env.KIROCREW_SOURCE;

test('mapping review requires explicit per-link decisions and supports correction',{skip:!host,timeout:30000},async()=>{
 const root=path.resolve(import.meta.dirname,'..'),website=path.join(host,'website'),
  require=createRequire(path.join(website,'package.json')),{chromium}=require('playwright'),esbuild=require('esbuild');
 const entry=`
 import React from 'react';import {createRoot} from 'react-dom/client';import Mapping from './ui/initiative_mapping.mjs';
 const initiatives=[{id:'i1',title:'Local AI',status:'draft'},{id:'i2',title:'Training',status:'draft'}];
 let mapping={proposals:[],pending:0};window.calls=[];
 const api={post:async(path,body)=>{
  window.calls.push({path,body});
  if(path.endsWith('_suggest')){mapping={pending:2,proposals:[
   {id:'p1',revision:1,status:'proposed',kind:'topic',initiative_id:'i1',initiative_title:'Local AI',reason:'Candidate based on saved text.',target:{id:'t1',title:'KV cache'},score:.8,sources:[]},
   {id:'p2',revision:1,status:'proposed',kind:'folder',initiative_id:'i1',initiative_title:'Local AI',reason:'Captured source location.',target:{label:'Inference',locator:'/work/inference'},score:.7,sources:[]}]};return {added:2};}
  const p=mapping.proposals.find(p=>p.id===body.id);p.status=body.action==='accept'?'accepted':'rejected';p.review_reason=body.reason;mapping.pending--;return p;
 }};
 function Fixture(){const [value,setValue]=React.useState(mapping);return React.createElement(React.Fragment,null,
  React.createElement('p',{},'SOURCE-ONLY FIXTURE / No model or installed data'),
  React.createElement(Mapping,{api,mapping:value,initiatives,onChanged:()=>setValue(structuredClone(mapping))}));}
 createRoot(document.getElementById('root')).render(React.createElement(Fixture));`;
 const build=await esbuild.build({stdin:{contents:entry,resolveDir:root},bundle:true,write:false,format:'esm',
  nodePaths:[path.join(website,'node_modules')],define:{'process.env.NODE_ENV':'"production"'}});
 const browser=await chromium.launch({headless:true,channel:'chrome'});
 try{
  const page=await browser.newPage();page.setDefaultTimeout(8000);const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://mapping.localhost/**',route=>new URL(route.request().url()).pathname==='/app.mjs'
   ?route.fulfill({contentType:'text/javascript',body:build.outputFiles[0].text})
   :route.fulfill({contentType:'text/html',body:'<!doctype html><html><meta name="viewport" content="width=device-width,initial-scale=1"><div id="root"></div><script type="module" src="/app.mjs"></script></html>'}));
  await page.goto('http://mapping.localhost/');
  await page.getByRole('button',{name:'Find mapping candidates',exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>window.calls.length),0);
  await page.getByRole('button',{name:'Find mapping candidates',exact:true}).click();
  await page.getByText('KV cache',{exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>window.calls.length),1,'search applies no links');
  await page.getByRole('button',{name:'Review candidate',exact:true}).first().click();
  const form=page.getByRole('form',{name:'Review candidate',exact:true});
  await form.getByLabel('Assign to initiative',{exact:true}).selectOption('i2');
  await form.getByLabel('Reason for this link',{exact:true}).fill('This topic supports training.');
  await form.getByRole('button',{name:'Accept this link',exact:true}).click();
  await page.getByText('One link accepted. All other candidate links stay separate.',{exact:true}).waitFor();
  const accepted=await page.evaluate(()=>window.calls[1]);
  assert.equal(accepted.body.id,'p1');assert.equal(accepted.body.initiative_id,'i2');
  assert.equal(accepted.body.reason,'This topic supports training.');
  await page.getByRole('button',{name:'Review candidate',exact:true}).click();
  await form.getByRole('button',{name:'Keep for later',exact:true}).click();
  assert.equal(await page.evaluate(()=>window.calls.length),2,'later does not approve anything');
  await page.getByRole('button',{name:'Review candidate',exact:true}).click();
  await form.getByRole('button',{name:'Reject candidate',exact:true}).click();
  await page.getByText('Candidate rejected. Repeating the same search does not restore it.',{exact:true}).waitFor();
  await page.getByRole('checkbox',{name:'Show previous candidates',exact:true}).check();
  await page.getByText('Your review: This topic supports training.',{exact:true}).waitFor();
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
