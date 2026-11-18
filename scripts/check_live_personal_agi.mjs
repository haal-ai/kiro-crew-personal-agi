// Tests the installed app. No fixture APIs, automatic approvals or AI starts.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';

const host=process.env.KIROCREW_SOURCE;
assert.ok(host,'Set KIROCREW_SOURCE to the existing host checkout');
const require=createRequire(path.join(host,'website/package.json')),{chromium}=require('playwright');
const root=path.resolve(import.meta.dirname,'..'),proof=path.join(root,'proof/live-personal-agi');
await fs.mkdir(proof,{recursive:true,mode:0o700});
const output=execFileSync('kirocrew',['token','--ttl','5m'],{encoding:'utf8',stdio:['ignore','pipe','pipe']}),
 auth=(output.match(/https?:\/\/[^\s\x1b<>]+/g)||[]).find(value=>['127.0.0.1','localhost','::1'].includes(new URL(value).hostname));
assert.ok(auth,'The CLI must provide its normal local dashboard sign-in URL');
const base=new URL(auth).origin,token=new URL(auth).searchParams.get('token');
const clean=value=>String(value).replaceAll(token||'token-not-present','[redacted]').replace(/([?&]token=)[^&\s]+/g,'$1[redacted]');
const browser=await chromium.launch({headless:true,channel:'chrome'});
const allowCapture=process.argv.includes('--allow-configured-capture');
const report={installed:true,fixtureAPIs:false,allowConfiguredCapture:allowCapture,pages:[],screens:[],pageErrors:[],consoleErrors:[],apiFailures:[],resourceFailures:[],blockedWrites:[],configuredCaptures:[]};
let page;
try{
 const context=await browser.newContext({viewport:{width:1440,height:1050}});
 await context.request.get(auth);
 const api=base+'/api/apps/personal-hub/';
 const initial=await context.request.get(api+'brain_state');
 assert.equal(initial.status(),200,'Authenticated installed brain state');
 const state=await initial.json();
 assert.ok(state.initiative_status,'The installed API exposes initiative review status');
 report.before={runtime:state.runtime?.status,counts:state.evidence_counts,topicCount:state.clusters?.filter(c=>c.source==='topic-pages'&&c.status!=='archived').length};
 const initialMapping=await context.request.get(api+'initiatives');
 assert.equal(initialMapping.status(),200);
 const saved=await initialMapping.json();
 report.before.initiatives=saved.initiatives.length;
 report.before.pendingMappings=saved.mapping?.pending;
 page=await context.newPage();page.setDefaultTimeout(20000);
 page.on('pageerror',error=>report.pageErrors.push(clean(error.message)));
 page.on('console',message=>{if(message.type()==='error')report.consoleErrors.push(clean(message.text()));});
 page.on('response',response=>{
  const url=new URL(response.url());
  if(url.pathname.startsWith('/api/apps/personal-hub/')&&response.status()>=400)
   report.apiFailures.push({path:url.pathname,status:response.status()});
  if(response.status()>=400)report.resourceFailures.push({path:url.pathname,status:response.status()});
 });
 await page.route('**/api/**',async route=>{
  const request=route.request(),url=new URL(request.url());
  if(['GET','HEAD','OPTIONS'].includes(request.method()))return route.continue();
  if(url.pathname==='/api/auth/refresh')return route.continue();
  let body;try{body=request.postDataJSON();}catch{}
  if(url.pathname.startsWith('/api/apps/personal-hub/')&&
     ((['/discovery','/problem_analysis','/lifecycle_history'].some(s=>url.pathname.endsWith(s))&&body?.action==='status')||
      (url.pathname.endsWith('/lifecycle_history')&&body?.action==='targets')))
   return route.continue();
  if(allowCapture&&state.config?.enabled&&
     (url.pathname==='/api/memory/records/refresh'||url.pathname==='/api/apps/personal-hub/brain_capture'||
      (url.pathname==='/api/apps/personal-hub/brain_config'&&Object.keys(body||{}).every(k=>['native_cursor','memory_cursor'].includes(k))))){
   report.configuredCaptures.push({path:url.pathname,method:request.method()});
   return route.continue();
  }
  // Aborts reveal unintended writes on navigation without changing real records.
  report.blockedWrites.push({path:url.pathname,method:request.method()});
  return route.abort('blockedbyclient');
 });
 const topicsRead=page.waitForResponse(r=>r.url().split('?')[0]===api+'topics_status');
 topicsRead.catch(()=>{});
 await page.goto(base+'/apps/personal-hub',{waitUntil:'domcontentloaded'});
 const app=page.locator('.pb');
 await app.getByRole('heading',{name:'Personal AGI',exact:true}).waitFor();
 await app.getByRole('heading',{name:'Your knowledge. Connected.',exact:true}).waitFor();
 await topicsRead;
 await app.getByRole('region',{name:'What is happening now',exact:true}).locator('h3').filter({hasText:/ready|paused|stopped|unavailable|Building|Checking|Updating|Refreshing|Not built/}).waitFor();
 if(allowCapture&&state.config?.enabled){
  await page.waitForFunction(()=>/Sources checked|new or changed sources saved|Folder positions updated|Daily AI processing resumes|could not finish/.test(document.querySelector('.pb-foot')?.textContent||''),{},{timeout:60000});
 }
 const overview=app.getByRole('region',{name:'Knowledge coverage and review',exact:true});
 await overview.getByText(state.initiative_status.pending.toLocaleString('en-GB')+' candidate links await review.',{exact:true}).waitFor();
 assert.equal(await app.getByRole('progressbar',{name:'Topic pages progress',exact:true}).count(),0,
  'An old completed build must not show a current 100% coverage bar');
 await page.screenshot({path:path.join(proof,'today-desktop-before.png'),fullPage:true});
 const nav=app.getByRole('navigation',{name:'Personal knowledge',exact:true});
 for(const tab of ['Today','Initiatives','Knowledge','Ask','History','Sources']){
  const historyRead=tab==='History'?page.waitForResponse(r=>r.url().split('?')[0]===api+'lifecycle_history'&&r.request().postDataJSON()?.action==='targets'):null;
  historyRead?.catch(()=>{});
  await nav.getByRole('button',{name:tab,exact:true}).click();
  if(tab==='Initiatives')await app.getByRole('button',{name:saved.initiatives[0]?.title||'New initiative',exact:true}).waitFor();
  if(tab==='Knowledge')await app.getByRole('heading',{name:'Connected knowledge',exact:true}).waitFor();
  if(tab==='History')await app.getByRole('heading',{name:'Lifecycle history',exact:true}).waitFor();
  if(tab==='Ask')await app.getByRole('heading',{name:'What do we know?',exact:true}).waitFor();
  if(tab==='Sources')await app.getByRole('heading',{name:'Choose your sources',exact:true}).waitFor();
  if(tab==='History'){
   const response=await historyRead,value=await response.json();
   assert.equal(response.status(),200,'History target catalogue loads without creating a history');
   await page.waitForFunction(n=>document.querySelectorAll('#lifecycle-apps option').length===n,(value.applications||[]).length);
  }
  report.pages.push({tab,text:clean(await app.innerText()),alerts:await app.getByRole('alert').allTextContents()});
  await page.screenshot({path:path.join(proof,tab.toLowerCase()+'-desktop.png'),fullPage:true});
 }
 await nav.getByRole('button',{name:'Initiatives',exact:true}).click();
 const reviewButtons=app.getByRole('button',{name:'Review candidate',exact:true});
 if(await reviewButtons.count()){
  await reviewButtons.first().click();
  const form=app.getByRole('form',{name:'Review candidate',exact:true});
  await form.getByLabel('Reason for this link',{exact:true}).fill('Temporary browser check. Do not save.');
  page.once('dialog',dialog=>dialog.dismiss());
  await nav.getByRole('button',{name:'Today',exact:true}).click();
  assert.equal(await form.count(),1,'Declining discard keeps the review form');
  await form.getByRole('button',{name:'Keep for later',exact:true}).click();
  report.unsavedReviewProtected=true;
 }
 for(const width of [1440,390,320]){
  await page.setViewportSize({width,height:950});
  for(const tab of ['Today','Initiatives']){
   await nav.getByRole('button',{name:tab,exact:true}).click();
   if(tab==='Today')await app.getByRole('region',{name:'What is happening now',exact:true}).getByText(report.before.topicCount+' current topics.',{exact:false}).waitFor();
   else await app.getByRole('heading',{name:'Map initiatives to topics and folders',exact:true}).waitFor();
   for(const theme of ['light','dark','high-contrast']){
    await page.emulateMedia({forcedColors:theme==='high-contrast'?'active':'none',colorScheme:theme==='light'?'light':'dark'});
    await page.evaluate(value=>document.documentElement.dataset.theme=value,theme==='high-contrast'?'dark':theme);
    const layout=await app.evaluate(el=>({
     documentOverflow:document.documentElement.scrollWidth>innerWidth,
     contentOverflow:el.querySelector('.pb-main').scrollWidth>el.querySelector('.pb-main').clientWidth+1,
     navReachable:el.querySelector('.pb-nav').scrollWidth>=el.querySelector('.pb-nav').clientWidth,
     background:getComputedStyle(el).backgroundColor,text:getComputedStyle(el).color,forcedColors:matchMedia('(forced-colors: active)').matches
    }));
    report.screens.push({tab,width,theme,...layout});
    await page.screenshot({path:path.join(proof,tab.toLowerCase()+'-'+width+'-'+theme+'.png'),fullPage:true});
   }
  }
 }
 const afterResponse=await context.request.get(api+'initiatives'),after=await afterResponse.json();
 report.after={initiatives:after.initiatives.length,pendingMappings:after.mapping?.pending};
 assert.deepEqual(report.after,{initiatives:report.before.initiatives,pendingMappings:report.before.pendingMappings},
  'Navigation does not accept proposals or change initiatives');
 report.applicationResourceFailures=report.resourceFailures.filter(r=>r.path.includes('/personal-hub/'));
 report.unexpectedConsoleErrors=report.consoleErrors.filter(message=>!/^Failed to load resource: the server responded with a status of 404 \(Not Found\)$/.test(message));
 report.pass=!report.pageErrors.length&&!report.apiFailures.length&&!report.blockedWrites.length
  &&!report.applicationResourceFailures.length&&!report.unexpectedConsoleErrors.length
  &&report.pages.every(p=>!p.alerts.length)&&report.screens.every(s=>!s.documentOverflow&&!s.contentOverflow);
}catch(error){
 report.fatal=clean(error.message);report.pass=false;
 if(page&&!page.isClosed()){
  await page.screenshot({path:path.join(proof,'failure.png'),fullPage:true}).catch(()=>{});
  await fs.writeFile(path.join(proof,'failure-text.txt'),clean(await page.locator('body').innerText())).catch(()=>{});
 }
}finally{
 await fs.writeFile(path.join(proof,'report.json'),JSON.stringify(report,null,2));
 await browser.close();
}
console.log(JSON.stringify({pass:report.pass,pages:report.pages.map(p=>({tab:p.tab,alerts:p.alerts})),
 pageErrors:report.pageErrors,apiFailures:report.apiFailures,blockedWrites:report.blockedWrites,
 unexpectedConsoleErrors:report.unexpectedConsoleErrors,applicationResourceFailures:report.applicationResourceFailures,
 resourceFailures:report.resourceFailures,overflow:report.screens.filter(s=>s.documentOverflow||s.contentOverflow),fatal:report.fatal,proof},null,2));
if(!report.pass&&!process.argv.includes('--explore'))process.exitCode=1;
