// Live read-only check: local export search is allowed; capture and AI starts are not.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
const host=process.env.KIROCREW_SOURCE;
assert.ok(host,'Set KIROCREW_SOURCE');
const require=createRequire(path.join(host,'website/package.json')),{chromium}=require('playwright');
const output=execFileSync('kirocrew',['token','--ttl','5m'],{encoding:'utf8',stdio:['ignore','pipe','pipe']});
const auth=(output.match(/https?:\/\/[^\s\x1b<>]+/g)||[]).find(v=>['127.0.0.1','localhost','::1'].includes(new URL(v).hostname));
assert.ok(auth);
const base=new URL(auth).origin,proof=path.resolve(import.meta.dirname,'../proof/live-network-history');
await fs.mkdir(proof,{recursive:true,mode:0o700});
const browser=await chromium.launch({headless:true,channel:'chrome'}),report={screens:[],errors:[],apiFailures:[],blocked:[]};
try{
 const context=await browser.newContext({viewport:{width:1440,height:1000}});await context.request.get(auth);
 const api=base+'/api/apps/personal-hub/',info=await (await context.request.get(base+'/api/apps/personal-hub')).json();
 report.version=info.manifest?.version||info.version;assert.equal(report.version,'0.14.5');
 const search=await context.request.post(api+'coding_history',{data:{action:'search',providers:['codex','devin'],query:'Personal AGI'}});
 assert.equal(search.status(),200,'New owner-only local history route: '+await search.text().then(t=>t.slice(0,180)));
 const results=await search.json();report.localSearch={matches:results.items.length,providers:results.providers,coverage:results.coverage};
 const page=await context.newPage();page.setDefaultTimeout(20000);
 page.on('pageerror',e=>report.errors.push(e.message));
 page.on('response',r=>{if(new URL(r.url()).pathname.startsWith('/api/apps/personal-hub/')&&r.status()>=400)report.apiFailures.push({path:new URL(r.url()).pathname,status:r.status()});});
 await page.route('**/api/**',async route=>{
  const req=route.request(),url=new URL(req.url());if(['GET','HEAD','OPTIONS'].includes(req.method()))return route.continue();
  let body;try{body=req.postDataJSON();}catch{}
  if(url.pathname==='/api/auth/refresh')return route.continue();
  if(url.pathname.startsWith('/api/apps/personal-hub/')&&['status','targets'].includes(body?.action))return route.continue();
  // Existing, configured source refreshes remain bounded by the app's source selections.
  if(url.pathname==='/api/memory/records/refresh'||url.pathname===new URL(api+'brain_capture').pathname||
   url.pathname===new URL(api+'brain_config').pathname&&Object.keys(body||{}).every(k=>['native_cursor','memory_cursor'].includes(k)))return route.continue();
  report.blocked.push(url.pathname);return route.abort('blockedbyclient');
 });
 await page.goto(base+'/apps/personal-hub');const app=page.locator('.pb'),nav=app.getByRole('navigation',{name:'Personal knowledge',exact:true});
 await nav.getByRole('button',{name:'Knowledge',exact:true}).click();
 await app.getByRole('group',{name:'Knowledge view',exact:true}).getByRole('button',{name:'Network',exact:true}).click();
 const network=app.getByRole('region',{name:'Initiative and topic network',exact:true});
 await network.getByRole('group',{name:'Interactive initiative and topic network',exact:true}).waitFor();
 report.initiatives=await network.locator('[data-node-kind="initiative"]').count();
 report.shownTopics=await network.locator('[data-node-kind="topic"]').count();
 assert.equal(report.initiatives,9);
 assert.ok(!(await network.locator('[data-node-kind="initiative"] text').allTextContents()).every(t=>/^I\d+$/.test(t)),
  'Desktop overview shows initiative names, not only numbered placeholders');
 const first=network.getByRole('button',{name:/^Select initiative /}).first();await first.focus();await page.keyboard.press('Enter');
 await app.getByRole('region',{name:'Selected initiative',exact:true}).waitFor();
 await network.getByRole('button',{name:'Fit initiative network',exact:true}).click();
 for(const width of [1440,390,320])for(const theme of ['light','dark','contrast']){
  await page.setViewportSize({width,height:1000});await page.emulateMedia({forcedColors:theme==='contrast'?'active':'none',colorScheme:theme==='light'?'light':'dark'});
  await page.evaluate(v=>document.documentElement.dataset.theme=v,theme==='light'?'light':'dark');
  await network.getByRole('button',{name:'Fit initiative network',exact:true}).click();
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);assert.equal(overflow,false,width+' '+theme+' overflow');
  await page.screenshot({path:path.join(proof,'network-'+width+'-'+theme+'.png'),fullPage:true});report.screens.push({width,theme,overflow});
 }
 await page.emulateMedia({forcedColors:'none',colorScheme:'dark'});await page.setViewportSize({width:1440,height:1000});
 await nav.getByRole('button',{name:'History',exact:true}).click();
 await app.getByRole('region',{name:'Coding conversation sources',exact:true}).waitFor();
 await page.screenshot({path:path.join(proof,'history-sources.png'),fullPage:true});
 assert.deepEqual(report.errors,[]);assert.deepEqual(report.apiFailures,[]);assert.deepEqual(report.blocked,[]);
 report.pass=true;console.log(JSON.stringify(report));
}catch(e){report.failure=e.message;throw e;}finally{
 await fs.writeFile(path.join(proof,'report.json'),JSON.stringify(report,null,2),{mode:0o600});await browser.close();
}
