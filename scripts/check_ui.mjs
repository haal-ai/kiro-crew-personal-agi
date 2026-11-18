// Real app backend + actual host Btn/CSS. Native services are explicit fixtures.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
const host=process.env.KIROCREW_SOURCE;
if(!host)throw Error('Set KIROCREW_SOURCE to use existing Playwright; no downloads.');
const require=createRequire(path.join(host,'website/package.json'));
const {chromium}=require('playwright');
const root=path.resolve(import.meta.dirname,'..'),shots=path.join(root,'proof/screenshots');fs.mkdirSync(shots,{recursive:true});
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_EXECUTABLE}:{})});
try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}}), errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const base='http://127.0.0.1:58731';
  await page.route('**/api/models',route=>route.fulfill({json:[{model_name:'browser-fixture-a'},{model_name:'browser-fixture-b'}]}));
  async function advanced(){await page.getByRole('button',{name:'Advanced routines / legacy sources',exact:true}).click();}
  await page.goto(base+'/index.html');await page.getByRole('heading',{name:'Personal AGI',exact:true}).waitFor();await advanced();
  await page.getByRole('button',{name:'Subjects / Sources',exact:true}).click();
  await page.getByRole('button',{name:'New capture',exact:true}).click();
  await page.getByLabel('Source title',{exact:true}).fill('Preview fixture — API continuity');
  await page.getByLabel('Subject',{exact:true}).fill('Platform');
  await page.getByLabel('Notes / transcript',{exact:true}).fill('Constraint: preserve source originals. Proposed SQLite metadata. Assumption: 100 sources. Question: retention. Sam checks API. This is an isolated browser fixture.');
  await page.getByRole('status').filter({hasText:'Capture autosaved'}).waitFor();
  await page.reload();await advanced();await page.getByRole('button',{name:'Subjects / Sources',exact:true}).click();
  await page.getByLabel('Notes / transcript',{exact:true}).waitFor();
  assert.match(await page.getByLabel('Notes / transcript',{exact:true}).inputValue(),/preserve source originals/);
  await page.getByRole('button',{name:'Add to Sources',exact:true}).click();
  await page.getByRole('status').filter({hasText:'Source captured'}).waitFor();
  await page.getByRole('checkbox').first().check();
  const state=await page.evaluate(async()=>fetch('/api/apps/personal-hub/state',{headers:{'X-Personal-Hub-Preview':'fixture-only'}}).then(r=>r.json()));
  const source=state.sources[0],ref={id:source.id,version:1},cite=`[S:${source.id}@1]`;
  const slots=new Map(),requests=[];
  await page.route('**/api/chat**',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(req.method()==='POST'&&url.pathname==='/api/chat/slots'){
      const body=req.postDataJSON();requests.push(body);if(body.name.startsWith('personal-hub-pr-')){assert.equal(body.agent,'kirocrew-worker');assert.equal(body.agent_kind,'template');}slots.set(body.name,{messages:[],running:false,model:body.model});return route.fulfill({json:{key:body.name,ok:true,agent:body.agent,model:body.model}});
    }
    if(req.method()==='POST'&&url.pathname==='/api/chat'){
      const body=req.postDataJSON(),entry=slots.get(body.slot);assert.ok(entry);
      if(body.slot.startsWith('personal-hub-pr-')){
        assert.match(body.message,/https:\/\/github.com\/example\/review-target/);assert.match(body.message,/DRAFT PR/);assert.match(body.message,/Never merge/);
        entry.messages=[{role:'assistant',content:'{"status":"blocked","summary":"Mock host only; no external PR created"}'}];
        return route.fulfill({json:{ok:true}});
      }
      assert.match(body.message,/sources_UNTRUSTED/);
      entry.messages=[{role:'assistant',content:JSON.stringify({text:`# Browser fixture result\nProposed only. Preserve originals ${cite}.\n## Design\nPin source revisions ${cite}.\n## Dissent\nRetention remains unresolved ${cite}.\n## Diagram\n\`\`\`mermaid\nflowchart LR\nSources-->Review\n\`\`\``,citations:[ref],proposals:[{text:'SQLite remains a proposal; fixture service only',category:'decision',citations:[ref]}]})}];
      return route.fulfill({json:{ok:true}});
    }
    if(req.method()==='GET'&&url.pathname.startsWith('/api/chat/slots/')){
      const key=decodeURIComponent(url.pathname.split('/').at(-1));return slots.has(key)?route.fulfill({json:slots.get(key)}):route.fulfill({status:404,json:{error:'not found'}});
    }
    return route.continue();
  });
  await page.getByRole('button',{name:'Routines',exact:true}).click();
  await page.getByLabel('Principles',{exact:true}).fill('Preserve originals. No additional model runtime. Human approves decisions.');
  await page.getByRole('button',{name:'Start routine',exact:true}).click();
  await page.getByRole('status').filter({hasText:'Routine started'}).waitFor();
  for(let i=0;i<6;i++){
    await page.getByRole('button',{name:'Execute next stage',exact:true}).click();
    await page.getByRole('status').filter({hasText:'stage launched'}).waitFor();
    await page.getByRole('button',{name:'Collect native response',exact:true}).click();
    await page.getByRole('status').filter({hasText:'Cited stage result saved'}).waitFor();
  }
  await page.getByText('Human decision pending.',{exact:false}).first().waitFor();
  for(const theme of ['light','dark']){
    await page.evaluate(t=>document.documentElement.dataset.theme=t,theme);
    await page.screenshot({path:path.join(shots,`routine-${theme}.png`),fullPage:true});
  }
  const download=page.waitForEvent('download');await page.getByRole('button',{name:'Export review bundle',exact:true}).click();
  const exported=await download;await exported.saveAs(path.join(root,'proof/browser-fixture-review.zip'));
  await page.getByLabel('Selected repository',{exact:true}).fill('example/review-target');
  await page.getByRole('button',{name:'Prepare repo files and patch',exact:true}).click();
  await page.getByRole('status').filter({hasText:'Exact repository files and patch prepared'}).waitFor();
  const repoDownload=page.waitForEvent('download');await page.getByRole('button',{name:'Download repo files and patch',exact:true}).click();
  await (await repoDownload).saveAs(path.join(root,'proof/browser-repository-fixture.zip'));
  await page.getByRole('button',{name:'Request draft PR',exact:true}).click();
  await page.getByRole('status').filter({hasText:'Native draft-PR request sent'}).waitFor();
  await page.getByRole('button',{name:'Subjects / Sources',exact:true}).click();
  await page.getByRole('button',{name:'Correct source',exact:true}).click();
  await page.getByLabel('Notes / transcript',{exact:true}).fill('Correction: SQLite is only an option. No decision approved. Retention is 7 days.');
  await page.getByRole('button',{name:'Save source revision',exact:true}).click();
  await page.getByRole('status').filter({hasText:'Source captured'}).waitFor();
  await page.getByRole('button',{name:'Continue',exact:true}).click();await page.getByText('Needs refresh: source corrected').first().waitFor();
  await page.reload();await advanced();await page.getByRole('button',{name:'Continue',exact:true}).click();await page.getByText('Needs refresh: source corrected').first().waitFor();
  await page.getByRole('button',{name:'Subjects / Sources',exact:true}).click();
  assert.match(await page.getByLabel('Notes / transcript',{exact:true}).inputValue(),/Retention is 7 days/);
  await page.getByRole('button',{name:'Evidence details',exact:true}).first().click();
  assert.ok((await page.getByText('decision · superseded',{exact:true}).count())>0);
  // Service failures preserve capture text, including wording optimization.
  const before=await page.getByLabel('Notes / transcript',{exact:true}).inputValue();
  await page.getByRole('button',{name:'Improve wording',exact:true}).click();await page.getByRole('status').filter({hasText:'Your text is preserved'}).waitFor();
  assert.equal(await page.getByLabel('Notes / transcript',{exact:true}).inputValue(),before);
  for(const theme of ['light','dark']){
    await page.evaluate(t=>document.documentElement.dataset.theme=t,theme);
    await page.screenshot({path:path.join(shots,`sources-${theme}.png`),fullPage:true});
  }
  await page.setViewportSize({width:390,height:844});
  await page.screenshot({path:path.join(shots,'sources-mobile-dark.png'),fullPage:true});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth),false);
  assert.deepEqual(errors,[]);
  assert.equal(requests.filter(r=>!r.name.startsWith('personal-hub-pr-')).length,6);
  assert.equal(requests.filter(r=>r.name.startsWith('personal-hub-pr-')).length,1);
  assert.equal(requests.filter(r=>r.memory_mode==='temporary').length,2);
  assert.equal(new Set(requests.filter(r=>r.memory_mode==='temporary').map(r=>r.model)).size,2);
  if(fs.existsSync(path.join(shots,'failure.png')))fs.unlinkSync(path.join(shots,'failure.png'));
  const receipt={status:'passed',checks:['capture autosave/reload','source capture and selection','six native-chat adapter stages with explicit mocked host service','two distinct requested review models and temporary conversations','cited output collection','human decision pending','export download','selected repository files and patch download','native draft-PR action dispatch with scoped target (mocked)','source correction/reload invalidation','proposal supersession','wording failure preserves text','live light/dark theme switch','mobile viewport has no horizontal overflow','no uncaught browser errors'],native_services:'mocked; NOT installed/live integration proof or actual PR creation',host_ui:'actual shared Btn and existing compiled CSS/design tokens',screenshots:fs.readdirSync(shots).filter(n=>!n.startsWith('native-'))};
  fs.writeFileSync(path.join(root,'proof/ui-receipt.json'),JSON.stringify(receipt,null,2));console.log(JSON.stringify(receipt,null,2));
}catch(error){
  const page=browser.contexts()[0]?.pages()[0];
  if(page){await page.screenshot({path:path.join(shots,'failure.png'),fullPage:true});console.error((await page.locator('body').innerText()).slice(-1600));}
  throw error;
}finally{await browser.close();}
