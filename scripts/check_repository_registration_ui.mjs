// Current repository form, isolated synthetic API, existing host dependencies.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import {createRequire} from 'node:module';
const root=path.resolve(import.meta.dirname,'..'),host=process.env.KIROCREW_SOURCE;
if(!host)throw Error('Set KIROCREW_SOURCE to an existing host checkout.');
const require=createRequire(path.join(host,'website/package.json')),{build}=require('esbuild'),{chromium}=require('playwright');
const output=path.join(root,'test-results/repository-registration');fs.mkdirSync(output,{recursive:true});
const contents=`import React,{useState} from 'react';import{createRoot}from'react-dom/client';import Panel from '${root}/ui/repository_sources_panel.mjs';
window.requests=[];const api={get:async()=>[],post:async(url,body)=>{window.requests.push({url,body});if(body.op==='preview')return{preview:{eligible_count:2,excluded_count:0,types:{'.md':2},git_revision:'fixture'}};if(body.op==='add')return{collection:{id:'fixture'}};return{collections:[]};}};
function Fixture(){const[status,setStatus]=useState('');return React.createElement('main',{},React.createElement('p',{role:'status'},status),React.createElement(Panel,{api,report:setStatus}));}createRoot(document.getElementById('root')).render(React.createElement(Fixture));`;
await build({stdin:{contents,resolveDir:root},bundle:true,format:'esm',outfile:path.join(output,'app.js'),nodePaths:[path.join(host,'website/node_modules')],define:{'process.env.NODE_ENV':'"production"'}});
const server=http.createServer((req,res)=>{if(req.url==='/app.js'){res.setHeader('Content-Type','text/javascript');return res.end(fs.readFileSync(path.join(output,'app.js')));}res.setHeader('Content-Type','text/html');res.end('<!doctype html><html><body><div id="root"></div><script type="module" src="/app.js"></script></body></html>');});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
let browser;
try{
 browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_EXECUTABLE});
 const page=await browser.newPage({viewport:{width:1280,height:900}}),errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.goto('http://127.0.0.1:'+server.address().port);
 assert.equal(await page.getByRole('button',{name:'Use verified Confluence pages repository'}).count(),0);
 await page.getByText('Add a named repository / documentation folder',{exact:true}).click();
 await page.getByLabel('Repository name',{exact:true}).fill('Project documentation');
 await page.getByLabel('Repository documentation folder',{exact:true}).fill('/fixture/repository');
 await page.getByLabel('Documentation subfolder',{exact:true}).fill('/fixture/repository/pages');
 await page.getByRole('button',{name:'Preview selected tracked documentation',exact:true}).click();
 await page.getByText(/Eligible: 2/).waitFor();
 await page.getByRole('button',{name:'Register repository — no import',exact:true}).click();
 await page.getByRole('status').filter({hasText:'Repository registered.'}).waitFor();
 const requests=await page.evaluate(()=>window.requests),add=requests.find(row=>row.body.op==='add');
 assert.equal(add.body.name,'Project documentation');assert.equal(add.body.repository_root,'/fixture/repository');assert.deepEqual(add.body.docroots,['pages']);
 assert.equal(requests.some(row=>row.url==='/api/knowledge/sources'),false);assert.deepEqual(errors,[]);
 fs.writeFileSync(path.join(output,'validation.json'),JSON.stringify({manual_registration:true,personal_shortcut_absent:true,semantic_import_started:false,page_errors:errors},null,2));
 console.log('Current repository form: explicit root/subfolder registration passes; no personal shortcut or automatic import.');
}finally{if(browser)await browser.close();await new Promise(resolve=>server.close(resolve));}
