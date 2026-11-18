// Built application with explicit fixture transport. No personal-data or live model calls.
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const root=path.resolve(import.meta.dirname,'..'),host=process.env.KIROCREW_SOURCE;
if(!host)throw Error('Use an existing KiroCrew source checkout. No dependencies are downloaded.');
const require=createRequire(path.join(host,'website/package.json')),{chromium}=require('playwright');
const preview=path.join(root,'proof/preview'),requests=[],errors=[];
const collection={id:'c',name:'Fixture documentation',repository_root:'/fixture/repo',docroots:['pages'],hidden:false};
const subject={id:'subject',title:'Agent Commander',purpose:'Earlier investigation',sources:[],materials:[],runs:[],relations:[],propositions:[],revisit:[],evidence_levels:{linked:0,text_extracted:0,analysed:0}};
const subjects=[subject],topicQuestions=[],chats=new Map();
let navigation={version:1,section:'Explore',subject_id:'subject',repository_query:''},releaseDelayed,maintenanceRun=null,statusReads=0;
const hit=query=>({collection_id:'c',title:query+' original document',relative_file:'pages/study.md',excerpt:query+' prior work evidence.',excerpt_start:0,excerpt_end:30,source_hash:'exact-source-hash',excerpt_hash:'excerpt-hash',git_revision:'abc',published_urls:[]});
const server=http.createServer((req,res)=>{
  const name=new URL(req.url,'http://fixture').pathname,file=path.join(preview,name==='/'?'index.html':name);
  if(!file.startsWith(preview+path.sep)||!fs.existsSync(file)){res.writeHead(404);res.end();return;}
  res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':'text/html');res.end(fs.readFileSync(file));
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
let browser;
try{
  browser=await chromium.launch({headless:true,channel:'chrome'});
  const page=await browser.newPage({viewport:{width:1280,height:800}});page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/**',async route=>{
    const req=route.request(),u=new URL(req.url()),body=req.method()==='POST'?req.postDataJSON():{};
    requests.push({path:u.pathname,method:req.method(),body});let value;
    if(u.pathname==='/api/models')value=[{model_name:'fixture-model'}];
    else if(u.pathname.endsWith('/library'))value={subjects,sources:[],runs:[],workflows:[],daily_questions:topicQuestions};
    else if(u.pathname==='/api/apps/personal-hub/subject'){const saved={...subject,...body,id:body.id||'new-topic',created:new Date().toISOString(),updated:new Date().toISOString()};const at=subjects.findIndex(s=>s.id===saved.id);if(at>=0)subjects[at]=saved;else subjects.push(saved);value=saved;}
    else if(u.pathname.endsWith('/daily_question')){topicQuestions.push({...body,created:new Date().toISOString()});value=topicQuestions.at(-1);}
    else if(u.pathname.endsWith('/topic_reference')){const topic=subjects.find(s=>s.id===body.id);topic.references=(topic.references||[]).filter(r=>r.key!==body.reference.key);if(!body.remove)topic.references.push({...body.reference,evidence_level:'reference_only_content_not_read'});value=topic;}
    else if(u.pathname==='/api/chat/slots'){value={model:body.model};}
    else if(u.pathname==='/api/chat'){const packet=JSON.parse(body.message.split('\nCONNECTION_PACKET\n')[1]),item=packet.candidates.find(c=>c.sourceType==='session_reference');chats.set(body.slot,{running:false,messages:[{role:'user',content:body.message},{role:'assistant',content:JSON.stringify({summary:'Memory architecture is a useful angle.',suggestions:item?[{key:item.key,reason:'Earlier discussion of the same memory question.',aspect:'Memory architecture'}]:[],web:[]})}]});value={ok:true};}
    else if(u.pathname.startsWith('/api/chat/slots/'))value=chats.get(decodeURIComponent(u.pathname.split('/').at(-1)))||{running:false,messages:[]};
    else if(u.pathname.endsWith('/library_input')){if(body.ui_navigation)navigation=body.ui_navigation;value={ui_navigation:navigation,repository_scope:{version:1,selected_ids:['c'],excluded_ids:[]}};}
    else if(u.pathname==='/api/knowledge/sources')value=[];
    else if(u.pathname.endsWith('/exploration'))value={runs:[],config:{},archived:[]};
    else if(u.pathname.endsWith('/maintenance_config'))value={settings:{zone:'Europe/Paris',dreaming:{enabled:true,start:'02:00',budget_seconds:1800},cleaning:{enabled:true,start:'02:30',budget_seconds:1800}}};
    else if(u.pathname.endsWith('/maintenance_schedule_status'))value={activation_supported:false,activation_blocker:'Fixture: schedules inactive',modes:[]};
    else if(u.pathname.endsWith('/maintenance_plan'))value={plan:{id:'maintenance-fixture',mode:body.mode,provider:'native',subjects:[{id:subject.id}],max_steps:1,next_step:0}};
    else if(u.pathname.endsWith('/maintenance_start')){maintenanceRun={id:body.plan_id,plan_id:body.plan_id,mode:'dreaming',provider:'native',status:'running',results:[]};statusReads=0;value={pending:true};}
    else if(u.pathname.endsWith('/maintenance_status')){if(maintenanceRun&&++statusReads>1)maintenanceRun={...maintenanceRun,status:'completed',results:[{proposal_id:'fixture-proposal'}]};value={runs:maintenanceRun?[maintenanceRun]:[],budget:{days:{dreaming:{charged_seconds:maintenanceRun?2:0,remaining_seconds:maintenanceRun?1798:1800},cleaning:{charged_seconds:0,remaining_seconds:1800}},active:maintenanceRun?.status==='running'?[{id:'fixture-reservation'}]:[]}};}
    else if(u.pathname.endsWith('/repository_sources')){
      value={collections:[collection]};
      if(body.op==='search'){
        if(body.query==='Delayed')await new Promise(resolve=>{releaseDelayed=resolve;});
        if(body.query==='Unavailable')return route.fulfill({status:503,json:{error:'Fixture repository unavailable'}});
        const hits=body.query==='Missing'?[]:body.query==='Many'?Array.from({length:7},(_,i)=>({...hit(body.query),relative_file:'pages/'+i+'.md',title:'Many original document '+i})):[hit(body.query)];
        value={hits,retrieval:'literal_git_worktree',indexed:false,semantic:false,coverage:{returned:hits.length}};
      }
      if(body.op==='read')value={item:hit('Current'),indexed:false,semantic:false};
    }else if(u.pathname==='/api/artifacts')value={artifacts:[]};
    else if(u.pathname==='/api/knowledge/items')value={items:[]};
    else if(u.pathname==='/api/sessions/search')value={sessions:u.searchParams.get('q')==='HBM'?[{key:'dashboard_chat-1-100',title:'Earlier HBM study'}]:[]};
    else if(u.pathname==='/api/apps/presentation-forge/state')value={jobs:[{jobId:'pf_fixture',title:'Scality HBM study',status:'done',outputs:[{file:'deck.html'},{file:'deck.pptx'}]}]};
    else return route.fulfill({status:503,json:{error:'Not part of the prior-work fixture'}});
    await route.fulfill({json:value});
  });
  await page.goto('http://127.0.0.1:'+server.address().port);
  const panel=page.getByRole('region',{name:'Find previous work',exact:true}),input=panel.getByLabel('Topic or exact phrase'),find=panel.getByRole('button',{name:'Find previous work',exact:true});
  await input.waitFor();assert.equal(await page.locator('.km').isVisible(),false,'subject map starts behind an optional disclosure');await input.fill('Agent Commander');await input.press('Enter');
  await panel.getByRole('heading',{name:'Agent Commander original document',exact:true}).waitFor();
  await panel.getByRole('button',{name:'Continue with this subject',exact:true}).waitFor();
  assert.equal(requests.some(r=>r.path==='/api/chat'),false,'broader discovery never starts a model');
  for(const path of ['/api/artifacts','/api/knowledge/items','/api/sessions/search','/api/apps/presentation-forge/state'])assert.ok(requests.some(r=>r.path===path&&r.method==='GET'),'expanded source is searched read-only: '+path);
  await input.fill('HBM');await find.click();await panel.getByRole('heading',{name:'Scality HBM study',exact:true}).waitFor();
  await panel.getByText('Files (2)',{exact:true}).click();assert.match(await panel.getByRole('link',{name:'deck.html',exact:true}).getAttribute('href'),/\/output\/pf_fixture\/deck.html$/);
  await panel.getByText('Search coverage and gaps',{exact:true}).click();await panel.getByText('Presentation Forge outputs — limited',{exact:true}).waitFor();
  await input.fill('Agent Commander');await find.click();await panel.getByRole('heading',{name:'Agent Commander original document',exact:true}).waitFor();
  const count=()=>requests.filter(r=>r.body.op==='search').length,before=count();await find.click();
  await panel.getByRole('heading',{name:'Agent Commander original document',exact:true}).waitFor();assert.equal(count(),before+1);
  await input.fill('Many');await find.click();await panel.getByText('7 matching items.',{exact:true}).waitFor();
  assert.equal(await panel.getByRole('article').count(),5,'only five results are visible initially');assert.equal(await panel.locator('article details[open]').count(),0,'previews start closed');
  await panel.getByText('Show 2 more results',{exact:true}).click();assert.equal(await panel.getByRole('article').count(),7,'remaining results stay accessible');
  await input.fill('Delayed');await find.click();await page.waitForFunction(()=>document.body.textContent.includes('Finding previous work…'));
  await input.fill('Current');await find.click();await panel.getByRole('heading',{name:'Current original document',exact:true}).waitFor();
  assert.ok(releaseDelayed);releaseDelayed();await page.waitForTimeout(100);
  assert.equal(await panel.getByRole('heading',{name:'Delayed original document',exact:true}).count(),0,'stale reply must not replace the newer query');
  await panel.getByRole('button',{name:'Read original excerpt: Current original document',exact:true}).click();
  await panel.getByRole('region',{name:'Prior work original excerpt',exact:true}).waitFor();
  assert.equal(requests.find(r=>r.body.op==='read').body.expected_hash,'exact-source-hash');
  await panel.getByRole('button',{name:'Close original excerpt',exact:true}).click();
  await input.fill('Missing');await input.press('Enter');await panel.getByText('No matches in the searched sources. This does not mean you have never worked on this.',{exact:true}).waitFor();
  await input.fill('Unavailable');await find.click();await panel.getByText('Some sources could not be searched. No matching items were returned from the sources checked; the result is incomplete.',{exact:true}).waitFor();await panel.getByText('Repository read failed; this is not an empty search.',{exact:true}).waitFor({state:'attached'});
  await panel.getByText('Search coverage and gaps',{exact:true}).click();await panel.getByText('Fixture documentation — unavailable',{exact:true}).waitFor();await panel.getByText('Past sessions — limited',{exact:true}).waitFor();
  const screenshots=[];
  for(const width of [1280,320])for(const theme of ['light','dark']){
    await page.setViewportSize({width,height:width===320?640:800});await page.evaluate(theme=>document.documentElement.setAttribute('data-theme',theme),theme);
    await input.scrollIntoViewIfNeeded();assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
    const file='proof/prior-work-'+width+'-'+theme+'.png';await page.screenshot({path:path.join(root,file)});screenshots.push(file);
  }
  await page.setViewportSize({width:1280,height:800});await input.fill('Agent Commander');await find.click();await panel.getByRole('button',{name:'Continue with this subject',exact:true}).click();
  assert.equal(navigation.subject_id,'subject');assert.equal(await page.locator('.km').isVisible(),true,'Continue reveals the existing subject');await find.click();
  await panel.getByRole('button',{name:'Prepare a question about this topic',exact:true}).click();
  await page.getByLabel('Question subject',{exact:true}).waitFor();assert.equal(await page.getByLabel('Question subject',{exact:true}).inputValue(),'Agent Commander');
  assert.equal(await page.getByRole('region',{name:'Find previous work',exact:true}).count(),0,'Ask has one topic field, not a second search form');
  const questions=page.getByRole('region',{name:'Daily questions',exact:true});assert.equal(await questions.getByRole('button').count(),2,'only two everyday questions are initially visible');
  await questions.getByText('More questions',{exact:true}).click();assert.equal(await questions.getByRole('button').count(),8,'all existing question types remain reachable');
  assert.equal(requests.some(r=>r.path==='/api/chat'||r.path.endsWith('/daily_question')||/ingest|confirm|relate|\/subject$/.test(r.path)),false,'search/preparation must never dispatch or mutate knowledge');
  const nav=page.getByRole('navigation',{name:'Personal AGI',exact:true});await nav.getByText('More tools',{exact:true}).click();await nav.getByRole('button',{name:'Maintenance',exact:true}).click();
  await page.getByRole('checkbox',{name:'Agent Commander',exact:true}).check();await page.getByRole('button',{name:'Prepare dreaming plan',exact:true}).click();await page.getByRole('button',{name:'Start / resume dreaming',exact:true}).click();
  await page.locator('.ph-status').getByText('Dreaming completed. Review the saved proposal; nothing was adopted.',{exact:true}).waitFor();
  assert.equal(requests.some(r=>r.path==='/api/chat'),false,'maintenance transport is a fixture, not a live model call');
  await nav.getByRole('button',{name:'Topics',exact:true}).click();await page.getByRole('button',{name:'+ New topic',exact:true}).click();
  const creator=page.getByRole('region',{name:'New topic',exact:true});await creator.getByRole('textbox',{name:'Topic name',exact:true}).fill('HBM');await creator.getByRole('textbox',{name:'Aspects (optional)',exact:true}).fill('Scality; memory');await creator.getByRole('button',{name:'Create & explore',exact:true}).click();
  const assistant=page.getByRole('region',{name:'Connection assistant',exact:true});await assistant.getByText('Memory architecture is a useful angle.',{exact:true}).waitFor();
  assert.equal(requests.filter(r=>r.path==='/api/chat').length,1,'create and explore launches one intentional native request');assert.equal(subjects.find(s=>s.title==='HBM').purpose,'Scality; memory');
  await assistant.getByRole('button',{name:'Connect',exact:true}).click();await assistant.getByRole('button',{name:'Connected',exact:true}).waitFor();assert.equal(subjects.find(s=>s.title==='HBM').references.length,1);
  await nav.getByRole('button',{name:'Topics',exact:true}).click();await page.getByRole('region',{name:'Your topics',exact:true}).locator('button.ph-topic-card').filter({hasText:'HBM'}).waitFor();
  const actions=page.getByRole('region',{name:'Selected topic actions',exact:true});await actions.getByRole('button',{name:'Find connections',exact:true}).click();await assistant.getByRole('button',{name:'Reopen last exploration',exact:true}).click();await assistant.getByText('Memory architecture is a useful angle.',{exact:true}).waitFor();assert.equal(requests.filter(r=>r.path==='/api/chat').length,1,'reopen never relaunches the agent');
  await assistant.getByRole('button',{name:'Connected',exact:true}).waitFor();await assistant.getByText('Connected references · 1',{exact:true}).click();await assistant.getByRole('button',{name:'Disconnect',exact:true}).click();await assistant.getByText('Connected references · 0',{exact:true}).waitFor();await assistant.getByRole('button',{name:'Connect',exact:true}).click();await assistant.getByRole('button',{name:'Connected',exact:true}).waitFor();
  await nav.getByRole('button',{name:'Topics',exact:true}).click();
  for(const width of [1280,320])for(const theme of ['light','dark']){await page.setViewportSize({width,height:width===320?740:900});await page.evaluate(theme=>document.documentElement.setAttribute('data-theme',theme),theme);await page.getByRole('region',{name:'Your topics',exact:true}).scrollIntoViewIfNeeded();assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);const file='proof/topic-board-'+width+'-'+theme+'.png';await page.screenshot({path:path.join(root,file)});screenshots.push(file);}
  assert.deepEqual(errors,[]);
  console.log(JSON.stringify({status:'passed',level:'Built source with mocked transport; not installed acceptance',checks:['Enter and click','read-only selected-source retrieval','stale reply suppressed','hash-checked original read','missing versus unavailable','session coverage gap','light/dark desktop/mobile reflow','continue existing subject','prepare question without model launch','terminal maintenance feedback replaces pending','new topic and aspects','one intentional agent launch','accept reference separately from readable evidence','reopen without model replay','responsive topic board'],screenshots}));
}finally{if(releaseDelayed)releaseDelayed();if(browser)await browser.close();await new Promise(resolve=>server.close(resolve));}
