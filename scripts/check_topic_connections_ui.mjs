// Explicit mock transport, source-only fixture. No installed app, native data or models.
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const root=path.resolve(import.meta.dirname,'..'),host=process.env.KIROCREW_SOURCE;
if(!host)throw Error('Set KIROCREW_SOURCE to an existing checkout; no dependencies are installed.');
const require=createRequire(path.join(host,'website/package.json')),{chromium}=require('playwright'),esbuild=require('esbuild');
const requests=[],errors=[],screenshots=[],previews=new Map();let count=0,blockNext=false;
const make=(id,title,sources=[])=>({id,title,sources,materials:sources.map(id=>({id,title:'Fixture original '+id,versions:[{text:'Fixture excerpt'}]})),references:[],runs:[]});
const subjects=[make('a','HBM memory',['s1']),make('b','Scality HBM',['s1','s2']),make('c','Scality architecture',['s3']),make('d','RAG experiments',['s4']),make('e','Training'),make('f','Tools'),{...make('old','Earlier bundled topic'),merged_into:'a'}];
const relations=[{id:'accepted',from:'a',to:'b',state:'approved',reason:'Fixture reviewed common memory source.'},{id:'proposed',from:'b',to:'c',state:'proposed',reason:'Fixture recorded architecture hypothesis.'}];
const state=()=>({subjects,relations});
const entry=`import React from 'react';import {createRoot} from 'react-dom/client';import TopicConnections from './ui/topic_connections.mjs';const h=React.createElement;const api={get:async path=>{const r=await fetch(path);return r.json();},post:async(path,body)=>{const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const value=await r.json();if(!r.ok)throw Error(value.error);return value;}};function Fixture(){const [state,setState]=React.useState({subjects:[],relations:[]});async function refresh(){setState(await api.get('/api/apps/personal-hub/library'));}React.useEffect(()=>{refresh()},[]);return h(React.Fragment,null,h('p',{className:'fixture-banner'},'SOURCE-ONLY MOCK FIXTURE · No native data, models or automatic merges'),h(TopicConnections,{api,...state,onChanged:refresh,onOpen:id=>{window.fixtureOpened=id},onCombined:id=>{window.fixtureCombined=id}}));}createRoot(document.getElementById('root')).render(h(Fixture));`;
const build=await esbuild.build({stdin:{contents:entry,resolveDir:root,sourcefile:'topic-connections-fixture.mjs'},bundle:true,write:false,format:'esm',nodePaths:[path.join(host,'website/node_modules')],define:{'process.env.NODE_ENV':'"production"'}});
const css=fs.readFileSync(path.join(host,'website/src/styles/design-tokens.css'),'utf8');
const html=`<!doctype html><html data-theme="light"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/tokens.css"><style>html,body{margin:0;background:var(--bg);color:var(--text);font-family:var(--font-body,system-ui)}*{box-sizing:border-box}#root{max-width:1250px;margin:auto;padding:24px}.fixture-banner,.ph-muted{color:var(--muted)}.fixture-banner{font-size:11px}.ph-card{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:20px}.ph-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.ph-chip{font-size:12px;color:var(--muted)}button{font:inherit;min-height:44px;border:1px solid var(--border);border-radius:8px;background:var(--card);color:var(--text);padding:8px 12px;cursor:pointer}button:disabled{opacity:.5;cursor:default}summary{padding:10px 0;cursor:pointer}li{margin:8px 0;overflow-wrap:anywhere}@media(max-width:600px){#root{padding:12px}.ph-card{padding:12px}}</style><div id="root"></div><script type="module" src="/fixture.mjs"></script></html>`;
const server=http.createServer(async(req,res)=>{
  const pathname=new URL(req.url,'http://fixture').pathname;
  if(pathname.startsWith('/api/')){
    let raw='';for await(const chunk of req)raw+=chunk;const body=raw?JSON.parse(raw):{};requests.push({path:pathname,method:req.method,body});res.setHeader('Content-Type','application/json');
    const reply=(value,status=200)=>{res.writeHead(status);res.end(JSON.stringify(value));};
    if(pathname.endsWith('/library')&&req.method==='GET')return reply(state());
    if(pathname.endsWith('/topic_group_preview')){
      const topics=body.subject_ids.map(id=>subjects.find(subject=>subject.id===id));
      if(topics.some(topic=>!topic)||topics.length<2||topics.length>5)return reply({error:'Invalid fixture topic set'},400);
      const sourceIds=[...new Set(topics.flatMap(topic=>topic.sources))],preview={id:'preview-'+(++count),...body,topics:topics.map(topic=>({id:topic.id,title:topic.title,source_count:topic.sources.length,reference_count:topic.references.length})),sources:sourceIds.map(id=>({id,title:'Fixture original '+id,version:1,included:true})),references:[],counts:{topics:topics.length,sources:sourceIds.length,references:0},warnings:['Fixture inventory contains bounded excerpts only.'],blockers:blockNext?['Fixture changed evidence blocks applying this preview.']:[],can_apply:!blockNext};blockNext=false;previews.set(preview.id,preview);return reply(preview);
    }
    if(pathname.endsWith('/topic_group_apply')){
      const preview=previews.get(body.preview_id);if(!preview?.can_apply||!body.rationale?.trim())return reply({error:'Fixture requires an applicable preview and explicit rationale'},400);
      const topic=make('combined-'+count,preview.title,preview.sources.map(source=>source.id)),group={id:'group-'+count,mode:preview.mode,status:'applied',subject_ids:preview.subject_ids,parent_ids:preview.subject_ids,topic_id:topic.id,can_undo:preview.mode==='merge'};
      topic.parent_topic_ids=preview.subject_ids;topic.group_id=group.id;topic.topic_group=group;subjects.push(topic);
      if(group.mode==='merge')for(const id of group.parent_ids){const parent=subjects.find(subject=>subject.id===id);parent.merged_into=topic.id;parent.merged_group_id=group.id;}
      return reply({topic,group});
    }
    if(pathname.endsWith('/topic_group_undo')){
      const topic=subjects.find(subject=>subject.group_id===body.group_id),group=topic?.topic_group;if(!group?.can_undo||!body.rationale?.trim())return reply({error:'Fixture undo unavailable'},409);
      group.status='undone';group.can_undo=false;for(const id of group.parent_ids){const parent=subjects.find(subject=>subject.id===id);delete parent.merged_into;delete parent.merged_group_id;}return reply({topic,group});
    }
    return reply({error:'Fixture forbids unlisted endpoints'},403);
  }
  if(pathname==='/fixture.mjs'){res.setHeader('Content-Type','text/javascript');res.end(build.outputFiles[0].contents);}
  else if(pathname==='/tokens.css'){res.setHeader('Content-Type','text/css');res.end(css);}
  else {res.setHeader('Content-Type','text/html');res.end(html);}
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));let browser;
try{
  browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_EXECUTABLE}:{channel:'chrome'})});const page=await browser.newPage({viewport:{width:1280,height:1000}});page.on('pageerror',error=>errors.push(error.message));
  await page.goto('http://127.0.0.1:'+server.address().port);const panel=page.getByRole('region',{name:'Topic connections and groups',exact:true}),checkbox=title=>panel.getByRole('checkbox',{name:'Choose topic '+title,exact:true});
  await checkbox('HBM memory').waitFor();assert.equal(await panel.getByRole('checkbox',{checked:true}).count(),0,'no initial topic selection');assert.equal(requests.some(request=>request.method==='POST'),false,'opening graph never mutates');
  assert.equal(await panel.locator('line[data-status=accepted]').count(),1);assert.equal(await panel.locator('line[data-status=recorded_proposal]').count(),1);
  await panel.getByText('Why topics connect · 2',{exact:true}).click();await panel.getByText('Fixture reviewed common memory source.',{exact:true}).waitFor();await panel.getByText('Why topics connect · 2',{exact:true}).click();
  for(const title of ['HBM memory','Scality HBM','Scality architecture','RAG experiments','Training'])await checkbox(title).check();assert.equal(await checkbox('Tools').isDisabled(),true,'selection is capped at five');
  for(const title of ['HBM memory','Scality HBM','Scality architecture','RAG experiments','Training'])await checkbox(title).uncheck();
  await checkbox('HBM memory').check();await checkbox('Scality HBM').check();assert.equal(await panel.getByLabel('Combined topic title').inputValue(),'HBM memory + Scality HBM');await panel.getByLabel('Combined topic title').fill('Fixture combined learning');
  blockNext=true;await panel.getByRole('button',{name:'Consolidate together',exact:true}).click();const preview=page.getByRole('region',{name:'Topic group preview',exact:true});await preview.getByRole('alert').filter({hasText:'Fixture changed evidence'}).waitFor();assert.equal(await preview.getByRole('button',{name:'Create combined topic',exact:true}).isDisabled(),true);assert.equal(requests.some(request=>request.path.endsWith('/topic_group_apply')),false);
  await preview.getByRole('button',{name:'Cancel preview',exact:true}).click();await panel.getByRole('button',{name:'Consolidate together',exact:true}).click();await preview.getByText('2 topics · 2 distinct sources · 0 references',{exact:true}).waitFor();await preview.getByRole('button',{name:'Create combined topic',exact:true}).click();await checkbox('Fixture combined learning').waitFor();
  assert.equal(subjects.find(topic=>topic.id==='a').merged_into,undefined,'consolidation keeps parents visible');assert.equal(await page.evaluate(()=>window.fixtureCombined),'combined-2');assert.equal(await panel.getByRole('checkbox',{checked:true}).count(),0);
  await checkbox('Scality architecture').check();await checkbox('RAG experiments').check();await panel.getByRole('button',{name:'Merge topics',exact:true}).click();await preview.getByRole('button',{name:'Merge chosen topics',exact:true}).waitFor();await preview.getByRole('button',{name:'Merge chosen topics',exact:true}).click();await panel.getByRole('button',{name:'Undo merge',exact:true}).waitFor();await panel.getByText('Grouped topics · 3',{exact:true}).waitFor();
  assert.equal(await checkbox('Scality architecture').count(),0,'merge hides bundled parents from default graph');assert.equal(subjects.find(topic=>topic.id==='c').merged_into,'combined-3');
  const beforeReload=requests.filter(request=>request.method==='POST').length;await page.reload();await panel.getByRole('button',{name:'Undo merge',exact:true}).waitFor();assert.equal(requests.filter(request=>request.method==='POST').length,beforeReload,'reload restores known group without reapplying');assert.equal(await panel.getByRole('checkbox',{checked:true}).count(),0);
  await panel.getByRole('button',{name:'Undo merge',exact:true}).click();await checkbox('Scality architecture').waitFor();await checkbox('RAG experiments').waitFor();await checkbox('Scality architecture + RAG experiments').waitFor();assert.equal(subjects.find(topic=>topic.id==='c').merged_into,undefined);assert.equal(subjects.find(topic=>topic.id==='combined-3').topic_group.status,'undone');assert.equal(await panel.getByRole('button',{name:'Undo merge',exact:true}).count(),0,'undo is not repeated');
  const mutations=requests.filter(request=>request.path.endsWith('/topic_group_apply')||request.path.endsWith('/topic_group_undo'));assert.equal(mutations.length,3);assert.ok(mutations.every(request=>request.body.rationale.trim()));
  fs.mkdirSync(path.join(root,'proof'),{recursive:true});for(const width of [1280,320])for(const theme of ['light','dark']){await page.setViewportSize({width,height:1000});await page.evaluate(value=>document.documentElement.dataset.theme=value,theme);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'no overflow '+width+' '+theme);if(width===320)assert.equal(await panel.locator('.ph-connections-wires').evaluate(element=>getComputedStyle(element).display),'none');const file='proof/topic-connections-'+width+'-'+theme+'.png';await page.screenshot({path:path.join(root,file),fullPage:true});screenshots.push(file);}
  await checkbox('HBM memory').focus();assert.equal(await checkbox('HBM memory').evaluate(element=>element===document.activeElement),true);assert.deepEqual(errors,[]);assert.equal(requests.every(request=>/\/(?:library|topic_group_preview|topic_group_apply|topic_group_undo)$/.test(request.path)),true,'no model or native-source APIs');
  const receipt={status:'passed',mode:'SOURCE-ONLY labelled mocked fixture; not installed acceptance',checks:['no auto selection or mutation','accepted versus recorded-proposal graph and why','two-to-five explicit topic selection','editable derived title','exact preview inventory and blockers','explicit consolidation keeps parent topics','explicit merge hides parents preserving combined group','reload restores undo from group metadata without mutation replay','undo restores parents and keeps combined topic','nonempty explicit apply/undo rationale','mobile keyboard and light/dark without overflow','no model/source APIs or uncaught errors'],screenshots,requests};fs.writeFileSync(path.join(root,'proof/topic-connections-ui.json'),JSON.stringify(receipt,null,2)+'\n');console.log(JSON.stringify(receipt,null,2));
}finally{if(browser)await browser.close();server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}
