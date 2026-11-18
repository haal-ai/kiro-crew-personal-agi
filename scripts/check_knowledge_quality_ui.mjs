// Real content-review component, explicit synthetic account and API fixture.
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const root=path.resolve(import.meta.dirname,'..'),canvas=process.env.CANVAS_SOURCE;
if(!canvas)throw Error('Set CANVAS_SOURCE; reuse installed dependencies.');
const require=createRequire(path.join(canvas,'package.json'));
const {build}=require('esbuild'),{chromium}=require('playwright');
const result=await build({stdin:{contents:`import React from 'react';import{createRoot}from'react-dom/client';import Quality from './ui/knowledge_quality.mjs';
let applied=false;const posts=[];window.posts=posts;const root=createRoot(document.getElementById('root'));
function render(){root.render(React.createElement(Quality,{state:{config:{economical:applied},quality:{captured:3,semantic_candidates:1,roles:{preference:1,repair:1,knowledge_and_history:1}},items:[{id:'one',title:'Deck awaiting content',status:'active',quality:{role:'repair',reason:'Only player controls were captured'}},{id:'two',title:'Experiment result',status:'active',quality:{role:'knowledge_and_history',reason:'Failure explained a useful constraint',ai_reviewed:true}}]},api:{post:async(url,data)=>{posts.push({url,data});applied=true;return{applied:true}}},refresh:async()=>render()}));}render();`,resolveDir:root,loader:'js'},bundle:true,write:false,format:'iife',nodePaths:[path.join(canvas,'node_modules')]});
const code=result.outputFiles[0].text;
const server=http.createServer((req,res)=>{res.setHeader('Content-Type',req.url==='/bundle.js'?'application/javascript':'text/html');res.end(req.url==='/bundle.js'?code:'<html><body><div id="root"></div><script src="/bundle.js"></script></body></html>');});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const cache=path.join(process.env.HOME,'Library/Caches/ms-playwright');
const revision=fs.readdirSync(cache).filter(n=>/^chromium-\d+$/.test(n)).sort((a,b)=>Number(b.split('-')[1])-Number(a.split('-')[1]))[0];
const browser=await chromium.launch({headless:true,executablePath:path.join(cache,revision,'chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing')});
try{
 const page=await browser.newPage({viewport:{width:1000,height:800}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('http://127.0.0.1:'+server.address().port);
 await page.getByRole('button',{name:'Apply economical AI organization'}).click();
 await page.getByText('Economical semantic organization is on.',{exact:false}).waitFor();
 assert.deepEqual(await page.evaluate(()=>window.posts),[{url:'/api/apps/personal-hub/brain_quality',data:{action:'apply'}}]);
 await page.getByText('Review content routing and omissions',{exact:true}).click();
 await page.getByText('Deck awaiting content',{exact:true}).waitFor();
 await page.getByLabel('Content role').selectOption('knowledge_and_history');
 await page.getByText('Experiment result',{exact:true}).waitFor();
 assert.equal(await page.getByText('Deck awaiting content',{exact:true}).count(),0);
 assert.deepEqual(errors,[]);
 console.log('PASS actual content-review component: apply, refresh, role disclosure, retained history and source filtering. Synthetic API; no live inference claim.');
}finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
