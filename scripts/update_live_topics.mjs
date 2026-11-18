// Explicitly authorised live update through the installed UI. No regroup or approvals.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
import {artifactInFocus,artifactLocation} from '../ui/brain_sources.mjs';

assert.ok(process.argv.includes('--run-update'),'Pass --run-update only for an authorised live topic update');
assert.ok(process.env.PERSONAL_AGI_BACKUP,'Back up the account database first and set PERSONAL_AGI_BACKUP');
await fs.stat(process.env.PERSONAL_AGI_BACKUP);
const host=process.env.KIROCREW_SOURCE;
assert.ok(host,'Set KIROCREW_SOURCE');
const require=createRequire(path.join(host,'website/package.json')),{chromium}=require('playwright');
const proof=path.resolve(import.meta.dirname,'../proof/live-folder-refresh');
await fs.mkdir(proof,{recursive:true,mode:0o700});
const text=execFileSync('kirocrew',['token','--ttl','45m'],{encoding:'utf8',stdio:['ignore','pipe','pipe']});
const auth=(text.match(/https?:\/\/[^\s\x1b<>]+/g)||[]).find(u=>['localhost','127.0.0.1','::1'].includes(new URL(u).hostname));
assert.ok(auth,'Normal local sign-in URL is unavailable');
const base=new URL(auth).origin,api=base+'/api/apps/personal-hub/';
const browser=await chromium.launch({headless:true,channel:'chrome'});
const report={fixtureAPIs:false,blockedWrites:[],pageErrors:[],apiFailures:[],phases:[],capturePasses:0,updateRequests:0};
let page,timer;
try{
 const context=await browser.newContext({viewport:{width:1440,height:1100}});
 await context.request.get(auth);
 async function read(url){const r=await context.request.get(url);assert.equal(r.status(),200,new URL(url).pathname);return r.json();}
 const original=await read(api+'brain_state');
 assert.ok('artifact_locations_known' in original.evidence_counts,'Reload the new installed Python lifecycle first');
 const originalTopics=await read(api+'topics_status');
 assert.notEqual(originalTopics.status,'running','Do not compete with an active topic job');
 await fs.writeFile(path.join(proof,'before.json'),JSON.stringify({state:original,topics:originalTopics}));
 page=await context.newPage();page.setDefaultTimeout(30000);
 page.on('pageerror',error=>report.pageErrors.push(error.message));
 page.on('response',r=>{if(r.url().startsWith(api)&&r.status()>=400)report.apiFailures.push({path:new URL(r.url()).pathname,status:r.status()});});
 let updateAllowed=false;
 await page.route('**/api/**',route=>{
  const r=route.request(),url=new URL(r.url());if(['GET','HEAD','OPTIONS'].includes(r.method()))return route.continue();
  let body;try{body=r.postDataJSON();}catch{}
  if(url.pathname==='/api/auth/refresh'||url.pathname==='/api/memory/records/refresh'||
     url.pathname==='/api/apps/personal-hub/brain_capture'||
     url.pathname==='/api/apps/personal-hub/brain_config'&&Object.keys(body||{}).every(k=>['native_cursor','memory_cursor'].includes(k)))
   return route.continue();
  if(url.pathname==='/api/apps/personal-hub/topics_update'&&updateAllowed&&report.updateRequests===0){
   report.updateRequests++;return route.continue();
  }
  report.blockedWrites.push({path:url.pathname,method:r.method()});return route.abort('blockedbyclient');
 });
 await page.goto(base+'/apps/personal-hub',{waitUntil:'domcontentloaded'});
 const app=page.locator('.pb'),refresh=app.getByRole('button',{name:'Refresh sources',exact:true});
 await app.getByRole('heading',{name:'Personal AGI',exact:true}).waitFor();
 await page.waitForFunction(()=>/Sources checked|new or changed sources saved|Folder positions updated|Daily AI processing resumes|could not finish/.test(document.querySelector('.pb-foot')?.textContent||''),{},{timeout:90000});
 await refresh.waitFor();
 let state;
 for(let pass=0;pass<10;pass++){
  state=await read(api+'brain_state');
  const pending=(state.coverage||[]).filter(c=>['Artifacts','Artifact folders'].includes(c.source)).reduce((n,c)=>n+Number(c.remaining||0),0);
  if(!pending)break;
  const captured=page.waitForResponse(r=>r.url().split('?')[0]===api+'brain_capture'&&r.request().method()==='POST');
  await refresh.click();await captured;await refresh.waitFor();report.capturePasses++;
 }
 state=await read(api+'brain_state');
 const catalogValue=await read(base+'/api/artifacts'),folderValue=await read(base+'/api/artifact-folders');
 const catalog=catalogValue.artifacts||catalogValue,folders=folderValue.folders||folderValue;
 const known=new Map(state.items.filter(i=>i.status!=='archived').map(i=>[i.key,i]));
 const selected=catalog.filter(a=>!a.archived&&!a.deleted&&artifactInFocus(a,state.config)&&['markdown','text','json','html','widget','svg'].includes(a.kind));
 report.locationMismatches=[];
 for(const a of selected){
  const saved=known.get('artifact:'+a.slug);
  if(!saved||String(saved.revision)!==String(a.version)||JSON.stringify(saved.location)!==JSON.stringify(artifactLocation(a,folders)))
   report.locationMismatches.push(a.slug);
 }
 assert.deepEqual(report.locationMismatches,[],'Every selected current artifact version and library position is captured before AI');
 assert.deepEqual(report.apiFailures,[],'Do not continue past permission or source-read failures');
 report.selectedArtifacts=selected.length;
 report.beforeCoverage=state.evidence_counts;
 const parents=new Map(state.clusters.filter(c=>c.source==='topic-pages'&&c.status!=='archived').map(c=>[c.id,c.parent_id]));
 await page.screenshot({path:path.join(proof,'before-update.png'),fullPage:true});
 let latest,finish;
 const complete=new Promise(resolve=>{finish=resolve;});
 timer=setTimeout(()=>finish({timed_out:true,...latest}),30*60*1000);
 const observe=async response=>{
  if(response.url().split('?')[0]!==api+'topics_status'||response.status()!==200)return;
  try{
   const value=await response.json();latest=value;
   const phase=value.status+' / '+value.phase;
   if(report.phases.at(-1)!==phase){report.phases.push(phase);console.log(phase);}
   if(value.status==='running')assert.equal(value.preserve_structure,true,'Manual update cannot run a tidy');
   if(['failed','paused','interrupted'].includes(value.status)||value.status==='completed'&&value.last_daily!==originalTopics.last_daily)finish(value);
  }catch(error){finish({status:'verification_failed',error:error.message});}
 };
 page.on('response',observe);
 const started=page.waitForResponse(r=>r.url().split('?')[0]===api+'topics_update'&&r.request().method()==='POST');
 updateAllowed=true;
 await app.getByRole('region',{name:'What is happening now',exact:true}).getByRole('button',{name:'Update now',exact:true}).click();
 assert.equal((await started).status(),200);
 const result=await complete;clearTimeout(timer);page.off('response',observe);
 report.result=result;
 const after=await read(api+'brain_state');
 await fs.writeFile(path.join(proof,'after.json'),JSON.stringify({state:after,topics:result}));
 report.afterCoverage=after.evidence_counts;
 const current=new Map(after.clusters.map(c=>[c.id,c]));
 report.changedParents=[...parents].filter(([id,parent])=>!current.has(id)||current.get(id).parent_id!==parent).map(([id])=>id);
 assert.deepEqual(report.changedParents,[],'Existing topic IDs and parents remain intact');
 assert.deepEqual(after.initiatives,original.initiatives,'No initiative review is applied');
 assert.equal(result.status,'completed',result.error||'Update is still running; a timeout is not a stop receipt');
 assert.equal(result.last_report?.structure_changed,false);
 assert.equal(result.topics_needing_refresh,0);
 await app.getByRole('region',{name:'What is happening now',exact:true}).getByRole('button',{name:'Update now',exact:true}).waitFor();
 await page.screenshot({path:path.join(proof,'after-update.png'),fullPage:true});
 assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.apiFailures,[]);assert.deepEqual(report.blockedWrites,[]);
 report.pass=true;
}catch(error){report.pass=false;report.error=error.message;console.error(error.message);}
finally{
 clearTimeout(timer);
 await fs.writeFile(path.join(proof,'report.json'),JSON.stringify(report,null,2));
 await browser.close();
}
console.log(JSON.stringify({pass:report.pass,selectedArtifacts:report.selectedArtifacts,before:report.beforeCoverage,after:report.afterCoverage,
 result:report.result?.status,summary:report.result?.last_report,changedParents:report.changedParents,error:report.error,proof},null,2));
if(!report.pass)process.exitCode=1;
