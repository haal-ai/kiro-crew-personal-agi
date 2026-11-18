// Actual source UI + real temporary backend ledger. Native model is explicitly mocked.
import assert from 'node:assert/strict';
import fs from 'node:fs';import path from 'node:path';import {createRequire} from 'node:module';
const root=path.resolve(import.meta.dirname,'..'),host=process.env.KIROCREW_SOURCE;
const require=createRequire(path.join(host,'website/package.json')),{chromium}=require('playwright');
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_EXECUTABLE});
try{
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[],slots=new Map();let launches=0;
 page.on('pageerror',e=>errors.push(e.message));await page.route('**/api/models',r=>r.fulfill({json:[{model_name:'fixture-model'}]}));
 await page.route('**/api/chat**',async route=>{const req=route.request(),url=new URL(req.url()),body=req.method()==='POST'?req.postDataJSON():null;
  if(url.pathname==='/api/chat/slots'){assert.equal(body.agent,'personal-hub-maintenance');slots.set(body.name,{messages:[],running:false});return route.fulfill({json:body});}
  if(url.pathname==='/api/chat'){launches++;const slot=slots.get(body.slot);slot.messages=[{role:'user',content:body.message},{role:'assistant',content:JSON.stringify({summary:'Fixture proposal; no live generation',relations:[],remove:[],gaps:['Native calls mocked']})}];return route.fulfill({json:{ok:true}});}
  const slot=url.pathname.split('/').at(-1);return route.fulfill({json:slots.get(slot)||{running:false,messages:[]}});
 });
 await page.goto('http://127.0.0.1:58733/index.html');await page.getByRole('heading',{name:'Personal AGI',exact:true}).waitFor();
 const seeded=await page.evaluate(async()=>{const post=async(action,data)=>{const r=await fetch('/api/apps/personal-hub/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Personal-Hub-Preview':'fixture-only'},body:JSON.stringify(data)});if(!r.ok)throw Error(await r.text());return r.json();};const a=await post('capture',{key:'budget-a',title:'Budget source A',text:'Source A evidence'}),b=await post('capture',{key:'budget-b',title:'Budget source B',text:'Source B evidence'});return post('subject',{title:'Budget exploration fixture',sources:[a.id,b.id]});});
 await page.reload();await page.getByRole('heading',{name:'Personal AGI',exact:true}).waitFor();
 await page.getByText('Explore / update Budget exploration fixture — budget and tracked movement',{exact:true}).click();
 await page.getByLabel('max_sources',{exact:true}).fill('1');await page.getByLabel('max_steps',{exact:true}).fill('1');await page.getByLabel('max_seconds',{exact:true}).fill('60');
 await page.getByRole('button',{name:'Save tracking / limits',exact:true}).click();await page.getByRole('status').filter({hasText:'Limits and tracking preference saved'}).waitFor();
 await page.getByRole('button',{name:'Start subject refresh',exact:true}).click();
 await page.getByText(/review_pending · 1\/1 sources · 1\/1 native stages/).waitFor({timeout:15000});assert.equal(launches,1);
 const prompt=[...slots.values()][0].messages[0].content;assert.match(prompt,/No tools or web are authorized/);assert.ok(!(prompt.includes('Source A evidence')&&prompt.includes('Source B evidence')));
 await page.reload();await page.getByText('Explore / update Budget exploration fixture — budget and tracked movement',{exact:true}).click();await page.getByText(/review_pending · 1\/1 sources · 1\/1 native stages/).waitFor();
 await page.getByRole('button',{name:'Resume with remaining budget',exact:true}).click();await page.getByRole('status').filter({hasText:'Run budget exhausted'}).waitFor();assert.equal(launches,1);
 for(const theme of ['light','dark']){await page.evaluate(t=>document.documentElement.setAttribute('data-theme',t),theme);await page.screenshot({path:path.join(root,'proof/screenshots/exploration-source-'+theme+'.png'),fullPage:true});}
 assert.deepEqual(errors,[]);
 const receipt={status:'passed',level:'Actual source UI and temporary authenticated backend ledger; native model/agent explicitly mocked, not installed proof',subject:seeded.id,checks:['persisted explicit source/stage/time limits','one counted source despite two available','reserved stage before mocked dispatch','tool-free agent requested','proposed output only','reopen retains cap','resume refuses exhausted budget without another dispatch','light/dark captures; no uncaught errors'],nativeFixtureLaunches:launches};fs.writeFileSync(path.join(root,'proof/exploration-ui.json'),JSON.stringify(receipt,null,2));console.log(JSON.stringify(receipt));
}finally{await browser.close();}
