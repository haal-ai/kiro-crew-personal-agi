// Source-only browser fixture. It does not access installed data or call models.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
const host=process.env.KIROCREW_SOURCE;

test('initiatives keep topic and shared folder links separate across edits and reloads',{skip:!host,timeout:60000},async()=>{
 const root=path.resolve(import.meta.dirname,'..'),website=path.join(host,'website'),
  require=createRequire(path.join(website,'package.json')),{chromium}=require('playwright'),esbuild=require('esbuild');
 const build=await esbuild.build({stdin:{contents:`
  import React from 'react';import {createRoot} from 'react-dom/client';
  import Initiatives,{EvidenceInventory} from './ui/initiatives.mjs';
  const api={};for(const method of ['get','post'])api[method]=async(path,body)=>{
   const r=await fetch(path,{method:method.toUpperCase(),...(method==='post'?{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
   const value=await r.json();if(!r.ok)throw Error(value.error);return value;
  };
  createRoot(document.getElementById('root')).render(React.createElement('div',{className:'pb'},
   React.createElement('p',{},'SOURCE-ONLY MOCK FIXTURE / No installed data or model calls'),
   React.createElement(Initiatives,{api,onOpenTopic:id=>window.openedTopic=id}),
   React.createElement(EvidenceInventory,{counts:{stored:7000,active:6800,archived:200,in_topics:2300,documents_in_topics:500,lessons_in_topics:1800,eligible_for_topics:2500,eligible_not_in_topics:200}})
  ));`,resolveDir:root},bundle:true,write:false,format:'esm',nodePaths:[path.join(website,'node_modules')],define:{'process.env.NODE_ENV':'"production"'}});
 const tokens=await fs.readFile(path.join(website,'src/styles/design-tokens.css'),'utf8');
 const html=`<!doctype html><html data-theme="light"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
 <link rel="stylesheet" href="/tokens.css"><style>
 body{margin:0;background:var(--bg);color:var(--text);font:16px/1.5 Georgia,serif}.pb{max-width:1200px;margin:auto;padding:20px;box-sizing:border-box}
 .pb-card{background:var(--card,var(--bg));border:1px solid var(--border);padding:20px;border-radius:12px;margin:16px 0;min-width:0}
 .pb-row{display:flex;flex-wrap:wrap;gap:10px;align-items:center}.pb-between{justify-content:space-between}.pb-muted{color:var(--muted)}
 button{font:inherit;padding:8px 12px;background:var(--card,var(--bg));color:var(--text);border:1px solid var(--border);border-radius:7px;cursor:pointer}
 button:focus-visible,input:focus-visible{outline:2px solid var(--accent)}.pb-error{color:var(--danger)}.pb-list{list-style:none;padding:0}
 input,textarea,select{font:inherit;box-sizing:border-box}h2,h3{margin-top:0}@media(max-width:600px){.pb{padding:10px}}
 </style><div id="root"></div><script type="module" src="/app.mjs"></script></html>`;
 const topics=[{id:'t1',title:'KV cache',status:'active',source:'topic-pages',item_ids:['i1']},
  {id:'t2',title:'Inference models',status:'active',source:'topic-pages',item_ids:[]}];
 const initiatives=[],folders=[],requests=[],errors=[];let failNext=false,next=0;
 const view=()=>({initiatives:initiatives.map(i=>({...i,folder_ids:folders.filter(f=>f.all_initiatives||f.initiative_ids.includes(i.id)).map(f=>f.id),item_count:0,unavailable_topic_ids:[]})),folders:folders.map(f=>({...f,item_count:0})),topics,coverage_note:'Saved locations only. This does not scan source folders.'});
 const browser=await chromium.launch({headless:true,channel:'chrome'});let page;
 try{
  page=await browser.newPage({viewport:{width:1280,height:1000}});page.setDefaultTimeout(10000);page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://initiatives.localhost/**',async route=>{
   const request=route.request(),pathname=new URL(request.url()).pathname,body=request.postDataJSON();
   if(pathname==='/app.mjs')return route.fulfill({contentType:'text/javascript',body:build.outputFiles[0].text});
   if(pathname==='/tokens.css')return route.fulfill({contentType:'text/css',body:tokens});
   if(pathname==='/')return route.fulfill({contentType:'text/html',body:html});
   requests.push({method:request.method(),pathname,body});
   const json=(value,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(value)});
   if(pathname.endsWith('/initiatives')&&request.method()==='GET')return json(view());
   if(['/initiative_save','/initiative_folder_save'].some(s=>pathname.endsWith(s))){
    if(failNext){failNext=false;return json({error:'Fixture save refused. Keep your draft.'},400);}
    const rows=pathname.endsWith('/initiative_save')?initiatives:folders,
     value={...body,id:body.id||'fixture-'+(++next),revision:(body.revision||0)+1},index=rows.findIndex(r=>r.id===value.id);
    if(index<0)rows.push(value);else rows[index]=value;
    return json(value);
   }
   return json({error:'Fixture forbids this API'},403);
  });
  await page.goto('http://initiatives.localhost/');await page.getByText('No initiatives yet. Create one with a clear reason.').waitFor();
  assert.equal(requests.some(r=>r.method==='POST'),false,'opening the feature makes no writes');
  async function add(name,topic){
   await page.getByRole('button',{name:'New initiative',exact:true}).click();
   const form=page.getByRole('form',{name:'Edit initiative'});
   await form.getByLabel('Initiative name',{exact:true}).fill(name);
   await form.getByLabel('Why do I do this work?',{exact:true}).fill('Prove '+name+' with measured work.');
   if(topic)await form.getByRole('checkbox',{name:topic,exact:true}).check();
   await form.getByRole('button',{name:'Save initiative',exact:true}).click();
   await page.getByRole('article',{name:'Initiative details'}).getByRole('heading',{name,exact:true}).waitFor();
  }
  await add('Local AI','KV cache');await add('Training','KV cache');
  assert.deepEqual(initiatives.map(i=>i.topic_ids),[['t1'],['t1']],'same topic directly joins two initiatives');
  await page.getByRole('button',{name:'Link a folder',exact:true}).click();
  let form=page.getByRole('form',{name:'Edit folder link'});
  await form.getByLabel('Folder label',{exact:true}).fill('Inference studies');
  await form.getByLabel('Folder location',{exact:true}).fill('/work/inference');
  await form.getByRole('checkbox',{name:'Local AI',exact:true}).check();
  await form.getByRole('checkbox',{name:'Training',exact:true}).check();
  await form.getByRole('button',{name:'Save folder link',exact:true}).click();
  await page.getByRole('region',{name:'Shared folder links'}).getByText('Local AI, Training',{exact:true}).waitFor();
  assert.deepEqual(folders[0].initiative_ids,initiatives.map(i=>i.id));
  assert.deepEqual(initiatives.map(i=>i.topic_ids),[['t1'],['t1']],'folder links do not replace topic links');
  await page.getByRole('button',{name:'Edit folder Inference studies',exact:true}).click();
  form=page.getByRole('form',{name:'Edit folder link'});
  await form.getByRole('checkbox',{name:'All initiatives, including future ones',exact:true}).check();
  await form.getByRole('checkbox',{name:'Include subfolders',exact:true}).uncheck();
  await form.getByRole('button',{name:'Save folder link',exact:true}).click();
  await page.getByRole('region',{name:'Shared folder links'}).getByText('All initiatives, including future ones',{exact:true}).waitFor();
  await add('Platform');
  assert.deepEqual(initiatives[2].topic_ids,[],'all-initiative folder membership never creates a topic link');
  await page.reload();await page.getByRole('button',{name:'Platform',exact:true}).click();
  const details=page.getByRole('article',{name:'Initiative details'});
  await details.getByText('No direct topic links yet.',{exact:true}).waitFor();
  await details.getByText('Inference studies',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Local AI',exact:true}).click();
  await details.getByRole('button',{name:'Open topic',exact:true}).click();
  assert.equal(await page.evaluate(()=>window.openedTopic),'t1');
  await page.getByRole('button',{name:'Edit initiative',exact:true}).click();
  form=page.getByRole('form',{name:'Edit initiative'});
  await form.getByLabel('Why do I do this work?',{exact:true}).fill('An unsaved corrected purpose.');
  failNext=true;await form.getByRole('button',{name:'Save initiative',exact:true}).click();
  await page.getByRole('alert').filter({hasText:'Fixture save refused.'}).waitFor();
  assert.equal(await form.getByLabel('Why do I do this work?',{exact:true}).inputValue(),'An unsaved corrected purpose.');
  page.once('dialog',dialog=>dialog.dismiss());
  await page.getByRole('button',{name:'Training',exact:true}).click();
  assert.equal(await form.count(),1,'declining to discard keeps the edited form');
  await form.getByRole('button',{name:'Save initiative',exact:true}).click();
  await details.getByText('An unsaved corrected purpose.',{exact:true}).waitFor();
  await page.getByLabel('Source count details',{exact:true}).locator('summary').click();
  await page.getByText(/2300 distinct sources linked to current topic pages/).waitFor();
  await page.getByText(/7000 source records retained in total/).waitFor();
  const proof=path.join(root,'proof');await fs.mkdir(proof,{recursive:true});
  for(const width of [1280,320])for(const theme of ['light','dark','contrast']){
   await page.setViewportSize({width,height:1000});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'no overflow '+width+' '+theme);
   await page.screenshot({path:path.join(proof,'initiatives-'+width+'-'+theme+'.png'),fullPage:true});
  }
  assert.deepEqual(errors,[]);
  assert.ok(requests.every(r=>/\/(?:initiatives|initiative_save|initiative_folder_save)$/.test(r.pathname)),'no model or source capture APIs');
 }catch(error){console.error('Browser errors:',errors);console.error('Visible text:',await page?.locator('body').innerText());throw error;}
 finally{await browser.close();}
});

test('the main app navigates between initiatives and existing topics and guards unsaved edits',{skip:!host,timeout:30000},async()=>{
 const root=path.resolve(import.meta.dirname,'..'),website=path.join(host,'website'),
  require=createRequire(path.join(website,'package.json')),{chromium}=require('playwright'),esbuild=require('esbuild');
 const sdk=`const api={};for(const method of ['get','post'])api[method]=async(path,body)=>{
  const r=await fetch(path,{method:method.toUpperCase(),...(method==='post'?{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
  const value=await r.json();if(!r.ok)throw Error(value.error);return value;
 };export const useAppApi=()=>api;export const useNavigate=()=>()=>{};`;
 const build=await esbuild.build({stdin:{contents:`import React from 'react';import {createRoot} from 'react-dom/client';import Brain from './ui/brain.mjs';createRoot(document.getElementById('root')).render(React.createElement(Brain,{onAdvanced:()=>{}}));`,resolveDir:root},
  bundle:true,write:false,format:'esm',nodePaths:[path.join(website,'node_modules')],define:{'process.env.NODE_ENV':'"production"'},
  plugins:[{name:'fixture-sdk',setup(build){
   build.onResolve({filter:/^@kirocrew\/app-sdk$/},()=>({path:'sdk',namespace:'fixture'}));
   build.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:sdk,loader:'js'}));
  }}]});
 const initiative={id:'init-one',title:'Private inference',why:'Measure local model limits.',status:'draft',topic_ids:['topic-one'],revision:1},
  topic={id:'topic-one',title:'KV cache',summary:'Inference memory findings.',status:'active',source:'topic-pages',item_ids:['item-one'],parent_id:null},
  state={config:{enabled:false,daily_enabled:false,folders:[]},items:[{id:'item-one',title:'Memory study',text:'Captured result',kind:'artifact',status:'active',cluster_ids:['topic-one']}],
   clusters:[topic],domains:[],initiatives:[initiative],links:[],reports:[],questions:[],runtime:{status:'idle'},budget:{},initialization:null};
 const errors=[],calls=[],browser=await chromium.launch({headless:true,channel:'chrome'});
 try{
  const page=await browser.newPage({viewport:{width:1280,height:1000}});page.setDefaultTimeout(10000);page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://initiatives-main.localhost/**',async route=>{
   const request=route.request(),pathname=new URL(request.url()).pathname;
   if(pathname==='/app.mjs')return route.fulfill({contentType:'text/javascript',body:build.outputFiles[0].text});
   if(pathname==='/')return route.fulfill({contentType:'text/html',body:'<!doctype html><html><meta name="viewport" content="width=device-width,initial-scale=1"><style>html,body,#root{margin:0;height:100%}:root{--bg:#fff;--text:#222;--muted:#555;--border:#aaa;--card:#fff;--accent:#17624a;--accent-fg:#fff}</style><div id="root"></div><script type="module" src="/app.mjs"></script></html>'});
   const body=request.postDataJSON()||{};calls.push({method:request.method(),pathname,body});
   let value;
   if(pathname.endsWith('/brain_state'))value=state;
   else if(pathname.endsWith('/topics_status'))value={status:'completed',topics_total:1,topics_done:1,finished:'2026-11-17T00:00:00Z'};
   else if(pathname.endsWith('/initiatives'))value={initiatives:[{...initiative,folder_ids:[],item_count:1,unavailable_topic_ids:[]}],folders:[],topics:[topic],coverage_note:'Fixture only.'};
   else if(pathname.endsWith('/discovery')&&body.action==='status')value={plan:null,run:null,candidates:[],pending_count:0};
   else return route.fulfill({status:403,contentType:'application/json',body:JSON.stringify({error:'Fixture forbids this API'})});
   return route.fulfill({contentType:'application/json',body:JSON.stringify(value)});
  });
  await page.goto('http://initiatives-main.localhost/');
  await page.getByRole('heading',{name:'Your knowledge. Connected.',exact:true}).waitFor();
  const nav=page.getByRole('navigation',{name:'Personal knowledge',exact:true});
  await nav.getByRole('button',{name:'Initiatives',exact:true}).click();
  await page.getByRole('button',{name:'Private inference',exact:true}).click();
  await page.getByRole('article',{name:'Initiative details',exact:true}).getByRole('button',{name:'Open topic',exact:true}).click();
  const backlinks=page.getByRole('region',{name:'Topic initiatives',exact:true});
  await backlinks.getByText('Private inference',{exact:true}).waitFor();
  await backlinks.getByText('Measure local model limits.',{exact:false}).waitFor();
  await backlinks.getByRole('button',{name:'Manage initiative links',exact:true}).click();
  await page.getByRole('button',{name:'Private inference',exact:true}).click();
  await page.getByRole('button',{name:'Edit initiative',exact:true}).click();
  const why=page.getByRole('form',{name:'Edit initiative',exact:true}).getByLabel('Why do I do this work?',{exact:true});
  await why.fill('Keep this unsaved purpose.');
  page.once('dialog',dialog=>dialog.dismiss());
  await nav.getByRole('button',{name:'Knowledge',exact:true}).click();
  assert.equal(await why.inputValue(),'Keep this unsaved purpose.');
  page.once('dialog',dialog=>dialog.accept());
  await nav.getByRole('button',{name:'Knowledge',exact:true}).click();
  await backlinks.getByText('Private inference',{exact:true}).waitFor();
  await page.getByRole('group',{name:'Knowledge view',exact:true}).getByRole('button',{name:'Network',exact:true}).click();
  const map=page.getByRole('region',{name:'Initiative and topic network',exact:true});
  await map.getByRole('button',{name:'Select topic KV cache',exact:true}).click();
  await backlinks.getByText('Private inference',{exact:true}).waitFor();
  const activeMode=page.getByRole('group',{name:'Knowledge view',exact:true}).getByRole('button',{name:'Network',exact:true});
  const normalBackground=await activeMode.evaluate(el=>getComputedStyle(el).backgroundColor);
  await activeMode.hover();
  assert.equal(await activeMode.evaluate(el=>getComputedStyle(el).backgroundColor),normalBackground,'hover preserves the selected button contrast');
  await map.getByRole('button',{name:'Select initiative Private inference',exact:true}).click();
  await page.getByRole('region',{name:'Selected initiative',exact:true}).getByRole('button',{name:'Review links for this initiative',exact:true}).click();
  await page.getByRole('article',{name:'Initiative details',exact:true}).getByText('Measure local model limits.',{exact:true}).waitFor();
  assert.ok(calls.every(c=>c.method==='GET'||(c.pathname.endsWith('/discovery')&&c.body.action==='status')),'navigation and cancelled drafts never write or run a model');
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
