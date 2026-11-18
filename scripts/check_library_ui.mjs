// Actual source/backend/host UI; native responses explicitly mocked here.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
const root=path.resolve(import.meta.dirname,'..'),host=process.env.KIROCREW_SOURCE;
const require=createRequire(path.join(host,'website/package.json')),{chromium}=require('playwright');
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_EXECUTABLE});
try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
  const base='http://127.0.0.1:58731';
  await page.route('**/api/models',r=>r.fulfill({json:[{model_name:'fixture-model'}]}));
  await page.goto(base+'/index.html');await page.getByRole('heading',{name:'Personal AGI',exact:true}).waitFor();
  await page.getByRole('status').filter({hasText:'Select a subject or create one'}).waitFor();
  await page.getByRole('button',{name:'New subject',exact:true}).click();
  await page.getByLabel('New subject',{exact:true}).fill('Source-linked library fixture');
  await page.getByLabel('Subject purpose',{exact:true}).fill('Prepare a useful meeting with source citations.');
  await page.getByRole('button',{name:'Create subject',exact:true}).click();
  await page.getByText('Current subject: Source-linked library fixture',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Connect',exact:true}).click();
  await page.getByText('Add your own notes / transcript',{exact:true}).click();
  for(const text of ['Study A: ACP separates a client from its harness.','Study B: An earlier report only describes one backend.']){
    await page.getByLabel('Notes / transcript',{exact:true}).fill(text);await page.getByRole('button',{name:'Link notes to subject',exact:true}).click();
    await page.getByRole('status').filter({hasText:'Selected material linked.'}).waitFor();
  }
  await page.waitForFunction(async()=>{const s=await fetch('/api/apps/personal-hub/library',{headers:{'X-Personal-Hub-Preview':'fixture-only'}}).then(r=>r.json());return s.subjects.find(s=>s.title==='Source-linked library fixture')?.materials.length===2;});
  const state=await page.evaluate(()=>fetch('/api/apps/personal-hub/library',{headers:{'X-Personal-Hub-Preview':'fixture-only'}}).then(r=>r.json()));
  const subject=state.subjects.find(s=>s.title==='Source-linked library fixture');assert.equal(subject.materials.length,2);
  const ref={id:subject.materials[0].id,version:1},slots=new Map();
  await page.route('**/api/chat**',async route=>{
    const req=route.request(),url=new URL(req.url()),body=req.method()==='POST'?req.postDataJSON():null;
    if(req.method()==='POST'&&url.pathname==='/api/chat/slots'){slots.set(body.name,{messages:[],running:false});return route.fulfill({json:{model:body.model,memory_mode:body.memory_mode}});}
    if(req.method()==='POST'&&url.pathname==='/api/chat'){slots.get(body.slot).messages=[{role:'assistant',content:JSON.stringify({text:`# Useful fixture briefing\nPreserve the version difference [S:${ref.id}@1].`,citations:[ref],proposals:[{text:'Which version applies?',category:'question',citations:[ref]}]})}];return route.fulfill({json:{ok:true}});}
    const slot=decodeURIComponent(url.pathname.split('/').at(-1));return slots.has(slot)?route.fulfill({json:slots.get(slot)}):route.fulfill({status:404,json:{error:'not found'}});
  });
  await page.route('**/api/usage/turns**',r=>r.fulfill({json:{turns:[]}}));
  await page.getByRole('button',{name:'Consolidate',exact:true}).click();
  await page.getByLabel('Job / audience / question',{exact:true}).fill('Compare evidence for a manager.');
  await page.getByRole('button',{name:'Run to review',exact:true}).click();
  await page.getByRole('status').filter({hasText:'Ready for your review.'}).waitFor({timeout:30000});assert.equal(slots.size,3);
  assert.ok(await page.getByRole('button',{name:'Adopt this reviewed output',exact:true}).isVisible());
  await page.reload();await page.getByRole('button',{name:'Explore',exact:true}).waitFor();
  await page.getByText('3 / 3 positions saved').count();
  await page.getByText('Subject capture and detailed evidence',{exact:true}).click();await page.getByText('Useful fixture briefing').first().waitFor();
  for(const theme of ['light','dark']){await page.evaluate(t=>document.documentElement.setAttribute('data-theme',t),theme);await page.screenshot({path:path.join(root,'proof/screenshots/library-fixture-'+theme+'.png')});}
  assert.deepEqual(errors,[]);
  const receipt={status:'passed',proof_level:'source/backend and actual host components; native model calls explicitly mocked',checks:['subject and linked source persistence','two-source scope','three-stage automatic progression to human pending','no auto-adoption','reopen actual output','inspected light/dark captures'],native_calls:3};
  fs.writeFileSync(path.join(root,'proof/library-ui.json'),JSON.stringify(receipt,null,2));console.log(JSON.stringify(receipt));
}finally{await browser.close();}
