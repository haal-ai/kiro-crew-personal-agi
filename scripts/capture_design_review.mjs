// Source-only screenshot evidence. No native API or model requests.
import fs from 'node:fs';import path from 'node:path';import http from 'node:http';import {createRequire} from 'node:module';import crypto from 'node:crypto';
const root=path.resolve(import.meta.dirname,'..'),host=process.env.KIROCREW_SOURCE,out=process.env.PERSONAL_AGI_PROOF_DIR,preview=path.join(root,'proof/preview');
if(!host||!out||!process.env.BROWSER_EXECUTABLE)throw Error('Set KIROCREW_SOURCE, PERSONAL_AGI_PROOF_DIR and BROWSER_EXECUTABLE.');
fs.mkdirSync(out,{recursive:true});
const require=createRequire(path.join(host,'website/package.json')),{chromium}=require('playwright');
const collection={id:'fixture-repo',name:'Confluence pages · fixture',repository_root:'/fixture/confluence-pages',docroots:['pages'],hidden:false};
const subject={id:'fixture-meeting',title:'Meeting verification · fixture',purpose:'Compare selected meeting evidence',sources:[],materials:[],runs:[],relations:[],propositions:[],revisit:[],evidence_levels:{linked:0,text_extracted:0,analysed:0}};
let preference={repository_scope:{version:1,selected_ids:[collection.id],excluded_ids:[]},ui_navigation:{version:1,section:'Connect',subject_id:subject.id,repository_query:''}};
const hit={collection_id:collection.id,title:'AI assistance in software engineering · fixture',relative_file:'pages/ai-assistance/page.md',excerpt:'### Agent Commander\nAgent Commander coordinates the selected agent work. This literal excerpt is fixture content for layout review, not actual repository evidence. Review the linked original before drawing conclusions.',excerpt_start:0,excerpt_end:222,source_hash:'fixture-only',excerpt_hash:'fixture-only',git_revision:'fixture-only',working_tree_modified:false,published_urls:[],evidence_group:'fixture-page',private:true,external_use_authorized:false,match:{kind:'heading',rank:4,query:'Agent Commander',text:'Agent Commander',start:4,end:19,line:126}};
const requests=[],errors=[],screens=[];
const server=http.createServer((req,res)=>{const name=new URL(req.url,'http://fixture').pathname,f=path.join(preview,name==='/'?'index.html':name);if(!f.startsWith(preview)||!fs.existsSync(f)){res.writeHead(404);return res.end();}res.setHeader('Content-Type',f.endsWith('.js')?'text/javascript':f.endsWith('.css')?'text/css':'text/html');res.end(fs.readFileSync(f));});
await new Promise(r=>server.listen(0,'127.0.0.1',r));let browser;
try{
 browser=await chromium.launch({headless:true,executablePath:process.env.BROWSER_EXECUTABLE});const page=await browser.newPage({viewport:{width:1280,height:800}});page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/**',async route=>{const req=route.request(),u=new URL(req.url()),body=req.method()==='POST'?req.postDataJSON():{};requests.push({path:u.pathname,method:req.method(),body});let value;
 if(u.pathname==='/api/models')value=[{model_name:'fixture-only'}];
 else if(u.pathname.endsWith('/library'))value={subjects:[subject],sources:[],runs:[],workflows:[],daily_questions:[]};
 else if(u.pathname.endsWith('/library_input')){if(req.method()==='POST')preference={...preference,...body};value=preference;}
 else if(u.pathname.endsWith('/repository_sources'))value=body.op==='search'?{hits:[hit],retrieval:'literal_git_worktree',indexed:false,semantic:false,coverage:{eligible_files:1,returned:1,scope:['pages']}}:{collections:[collection]};
 else if(u.pathname.endsWith('/knowledge_exposure_status'))value={version:1,enabled:false,subject_ids:[],run_ids:[],collection_id:'fixture-collection',native_derived_index:{available:false,reason:'no_public_app_owned_knowledge_store_capability'},access:'authenticated_same_account_only'};
 else if(u.pathname==='/api/knowledge/sources')value=[];
 else return route.fulfill({status:503,json:{error:'Unavailable in source-only design capture fixture'}});
 return route.fulfill({json:value});});
 await page.goto('http://127.0.0.1:'+server.address().port);await page.getByRole('form',{name:'Search repository originals'}).waitFor();
 async function shot(name,label){await page.evaluate(()=>{let e=document.getElementById('fixture-evidence-label');if(!e){e=document.createElement('div');e.id='fixture-evidence-label';e.style.cssText='position:fixed;bottom:0;right:0;z-index:99999;background:#172554;color:white;font:12px sans-serif;padding:4px';document.body.append(e);}e.textContent='SOURCE PREVIEW · MOCK DATA · NOT INSTALLED';});await page.screenshot({path:path.join(out,name+'.png')});screens.push({step:screens.length+1,label,path:path.join(out,name+'.png'),sha256:crypto.createHash('sha256').update(fs.readFileSync(path.join(out,name+'.png'))).digest('hex'),viewport:page.viewportSize(),source:'source fixture, not installed'});fs.writeFileSync(path.join(out,'capture-receipt.json'),JSON.stringify({status:'source_fixture_only',screens,errors,real_host_API_calls:0,native_design_critique_submitted:false},null,2));}
 await shot('01-connect-top','Connect top');
 await page.getByLabel('Repository search',{exact:true}).fill('Agent Commander');await page.getByRole('button',{name:'Search selected repositories',exact:true}).click();await page.getByRole('heading',{name:hit.title,exact:true}).waitFor();await shot('02-connect-results','Search results');
 await page.getByText('Selected feeds, native recall and linked-source controls',{exact:true}).click();await page.locator('main').evaluate(e=>e.scrollTop=e.scrollHeight);await shot('03-connect-scrolled','Connect scrolled');
 for(const [name,label]of[['Explore','04-explore'],['Ask','05-ask'],['Expose','06-expose']]){await page.getByRole('button',{name,exact:true}).click();await page.waitForTimeout(150);await page.locator('main').evaluate(e=>e.scrollTop=0);await shot(label,name);}
 await page.setViewportSize({width:320,height:640});await page.getByRole('button',{name:'Connect',exact:true}).click();await page.getByRole('form',{name:'Search repository originals'}).waitFor();await page.locator('main').evaluate(e=>e.scrollTop=0);await shot('07-mobile-connect','Mobile Connect');
 await page.getByLabel('Repository search',{exact:true}).fill('Agent Commander');await page.getByLabel('Repository search',{exact:true}).press('Enter');await page.getByRole('heading',{name:hit.title,exact:true}).waitFor();await page.evaluate(()=>document.documentElement.dataset.theme='dark');await page.getByRole('heading',{name:hit.title,exact:true}).scrollIntoViewIfNeeded();await shot('08-mobile-results-dark','Mobile results');console.log(JSON.stringify({screens,errors}));
}finally{if(browser)await browser.close();await new Promise(r=>server.close(r));}
