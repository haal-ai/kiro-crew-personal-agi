// Isolated source-only UI fixture. Existing host dependencies; no native data or model calls.
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const root=path.resolve(import.meta.dirname,'..'),host=process.env.KIROCREW_SOURCE;
if(!host)throw Error('Set KIROCREW_SOURCE to an existing host checkout; dependencies are never installed.');
const require=createRequire(path.join(host,'website/package.json')),{chromium}=require('playwright'),esbuild=require('esbuild');
const requests=[],errors=[],screenshots=[];
const status={id:'fixture-knowledge',subject_id:'fixture-topic',title:'Fixture topic',current_version:0,current:null,proposals:[],history:[],needs_refresh:false,reasons:[]};
let draftNumber=0,failNextStatus=false;
const source={id:'fixture-source',title:'Fixture original excerpt',versions:[{text:'Bounded fixture source.',url:'/artifacts/fixture-original',evidence_level:'text_extracted'}]};
const entry=`import React from 'react';import {createRoot} from 'react-dom/client';import TopicBoard from './ui/topic_board.mjs';import TopicKnowledge from './ui/topic_knowledge.mjs';import TopicEvidenceDiscovery from './ui/topic_evidence_discovery.mjs';
const h=React.createElement,source=${JSON.stringify(source)};
const api={get:async(path)=>{const response=await fetch(path);const value=await response.json();if(!response.ok)throw Error(value.error);return value;},post:async(path,body)=>{const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const value=await response.json();if(!response.ok)throw Error(value.error);return value;}};
const evidenceSubject={id:'fixture-topic',title:'HBM Scality',sources:[],references:[]},evidenceLibrary={sources:[{id:'fixture-evidence-doc',title:'HBM architecture notes',versions:[{text:'HBM bounded study',url:'/artifacts/fixture-document'}]}]};let linking=0;
async function evidenceLink(candidate){if(candidate.subjectId!=='fixture-topic')throw Error('Wrong fixture topic');linking++;window.fixtureLinksMaxConcurrency=Math.max(window.fixtureLinksMaxConcurrency||0,linking);await new Promise(resolve=>setTimeout(resolve,10));window.fixtureEvidenceLinks=[...(window.fixtureEvidenceLinks||[]),candidate.key];linking--;}
function Fixture(){const [summary,setSummary]=React.useState({current_version:0,proposal_count:0,needs_refresh:false}),[open,setOpen]=React.useState(false),[runs,setRuns]=React.useState([]),[presentations,setPresentations]=React.useState(false);const subject=React.useMemo(()=>({id:'fixture-topic',title:'Fixture topic',created:'2026-10-30',sources:[source.id],materials:[source],references:[],runs,knowledge_summary:summary}),[runs,summary]);
function onStatus(s){const next={current_version:s.current_version,proposal_count:s.proposals.filter(p=>p.status==='proposed').length,needs_refresh:s.needs_refresh};setSummary(previous=>JSON.stringify(previous)===JSON.stringify(next)?previous:next);}
async function build(){window.fixtureBuilds=(window.fixtureBuilds||0)+1;const id='fixture-run-'+window.fixtureBuilds;setRuns(previous=>[...previous,{id,workflow:{id:'consolidate',name:'Fixture completed overview'},status:'human_decision_pending',outputs:[{text:'Fixture output'}],updated:'2026-10-30'}]);await api.post('/api/apps/personal-hub/knowledge_propose',{subject_id:subject.id,run_id:id,base_version:summary.current_version});}
return h(React.Fragment,null,h('p',{className:'fixture-banner'},'SOURCE-ONLY MOCK FIXTURE · No native data or model runs'),h(TopicBoard,{topics:[subject],active:open?subject.id:'',onSelect:()=>setOpen(true),onAction:()=>setOpen(true),onCreate:()=>{}}),h('button',{type:'button',onClick:()=>setOpen(value=>!value)},open?'Close fixture knowledge':'Reopen fixture knowledge'),open&&h(TopicKnowledge,{api,subject,Markdown:({content})=>h('div',{className:'ph-prose'},content),onBuild:build,onStatus}),h('label',{},h('input',{type:'checkbox',checked:presentations,onChange:e=>setPresentations(e.target.checked)}),' Fixture include presentations'),h(TopicEvidenceDiscovery,{api,subject:evidenceSubject,library:evidenceLibrary,scope:{collections:[],includeNativeArtifacts:false,includeSharedKnowledge:false,includeAppSessions:false,includePresentationForge:presentations},onLink:evidenceLink}));}
createRoot(document.getElementById('root')).render(h(Fixture));`;
const build=await esbuild.build({stdin:{contents:entry,resolveDir:root,sourcefile:'topic-knowledge-fixture.mjs'},bundle:true,write:false,format:'esm',nodePaths:[path.join(host,'website/node_modules')],define:{'process.env.NODE_ENV':'"production"'}});
const css=fs.readFileSync(path.join(host,'website/src/styles/design-tokens.css'),'utf8');
const html=`<!doctype html><html data-theme="light"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/tokens.css"><style>html,body{margin:0;background:var(--bg);color:var(--text);font-family:var(--font-body,system-ui)}*{box-sizing:border-box}#root{max-width:1300px;margin:auto;padding:24px}.fixture-banner{color:var(--muted);font-size:12px}.ph-card{background:var(--card);border:1px solid var(--border);padding:16px;margin-block:16px}.ph-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.ph-muted{color:var(--muted)}.ph-chip{background:var(--bg);padding:4px 8px;border:1px solid var(--border);border-radius:12px;font-size:12px}button{font:inherit;background:var(--card);color:var(--text);border:1px solid var(--border);border-radius:8px;min-height:44px;padding:8px 12px;cursor:pointer}button:disabled{opacity:.5;cursor:default}textarea{font:inherit;background:var(--bg);color:var(--text)}a{color:var(--accent)}summary{cursor:pointer;padding:8px 0}@media(max-width:600px){#root{padding:12px}.ph-card{padding:12px}}</style></head><body><div id="root"></div><script type="module" src="/fixture.mjs"></script></body></html>`;
const server=http.createServer(async(req,res)=>{
  const pathname=new URL(req.url,'http://fixture').pathname;
  if(pathname.startsWith('/api/')){
    let raw='';for await(const chunk of req)raw+=chunk;const body=raw?JSON.parse(raw):{};
    requests.push({path:pathname,method:req.method,body});res.setHeader('Content-Type','application/json');
    const reply=(value,code=200)=>{res.writeHead(code);res.end(JSON.stringify(value));};
    if(pathname==='/api/apps/presentation-forge/state')return reply({jobs:[{jobId:'fixture-scality',title:'Scality architecture deck',outputs:[{file:'scality.pptx'}]},{jobId:'fixture-hbm',title:'HBM infrastructure deck',outputs:[{file:'hbm.pptx'}]}]});
    if(pathname.endsWith('/knowledge_status')){if(failNextStatus){failNextStatus=false;return reply({error:'Fixture status unavailable'},503);}return reply(status);}
    if(pathname.endsWith('/knowledge_propose')){
      if(body.base_version!==status.current_version)return reply({error:'Fixture base conflict'},409);
      const proposal={id:'fixture-draft-'+(++draftNumber),run_id:body.run_id,base_version:body.base_version,status:'proposed',text:'Fixture proposed understanding '+draftNumber,citations:[{id:source.id,version:1}],documents:[{title:'Fixture original excerpt',original:{url:'/artifacts/fixture-original'},action:'retain',reason:'Retain original bounded source.'},{title:'Unsafe original',original:{url:'https://user:secret@example.com'},action:'retain'}],gaps:['Full original document was not read.'],created:'2026-10-30'};
      status.proposals.push(proposal);return reply(proposal);
    }
    if(pathname.endsWith('/knowledge_review')){
      if(!body.rationale?.trim())return reply({error:'Fixture review requires a nonempty rationale'},400);
      const proposal=status.proposals.find(p=>p.id===body.proposal_id);
      if(!proposal||proposal.status!=='proposed'||body.base_version!==status.current_version)return reply({error:'Fixture review conflict'},409);
      if(body.action==='approve'){proposal.status='approved';status.current_version++;status.current={...proposal,version:status.current_version,reviewed:'2026-10-30',rationale:body.rationale,source_manifest:[{id:source.id,version:1}]};status.history.push(structuredClone(status.current));}
      else if(body.action==='reject')proposal.status='rejected';else return reply({error:'Unknown fixture review'},400);
      return reply(status);
    }
    return reply({error:'Fixture forbids unlisted API calls'},403);
  }
  if(pathname==='/fixture.mjs'){res.setHeader('Content-Type','text/javascript');res.end(build.outputFiles[0].contents);}
  else if(pathname==='/tokens.css'){res.setHeader('Content-Type','text/css');res.end(css);}
  else {res.setHeader('Content-Type','text/html');res.end(html);}
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
let browser;
try{
  browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_EXECUTABLE}:{channel:'chrome'})});
  const page=await browser.newPage({viewport:{width:1280,height:1000}});page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:'+server.address().port);
  const board=page.getByRole('region',{name:'Your topics',exact:true}),panel=page.getByRole('region',{name:'Saved topic knowledge',exact:true});
  await board.getByRole('button',{name:'Consolidate · Fixture topic',exact:true}).click();
  await panel.getByRole('button',{name:'Create knowledge',exact:true}).waitFor();
  assert.equal(requests.filter(r=>!r.path.endsWith('/knowledge_status')).length,0,'opening knowledge is read only');
  assert.equal(await page.locator('button button').count(),0,'board never nests action buttons');
  await panel.getByRole('button',{name:'Create knowledge',exact:true}).click();
  await panel.getByRole('heading',{name:'Proposed understanding',exact:true}).waitFor();
  await panel.getByText('Originals & document proposals · 2',{exact:true}).click();
  assert.equal(await panel.getByRole('link',{name:'Open original',exact:true}).getAttribute('href'),'/artifacts/fixture-original','nested original URL is linked safely');
  await board.getByRole('button',{name:'Review proposal · Fixture topic',exact:true}).waitFor();
  assert.equal(status.current,null,'a draft never auto-adopts');
  await panel.getByLabel('Knowledge review note').fill('   ');
  await panel.getByRole('button',{name:'Approve',exact:true}).click();
  await panel.getByText('✓ Reviewed v1',{exact:true}).waitFor();
  await board.getByRole('button',{name:'Update · Fixture topic',exact:true}).waitFor();
  const approve=requests.find(r=>r.path.endsWith('/knowledge_review'));
  assert.deepEqual(approve.body,{subject_id:'fixture-topic',proposal_id:'fixture-draft-1',action:'approve',base_version:0,rationale:'Explicit user approval after reviewing this knowledge proposal.'});
  assert.equal(await panel.getByRole('link',{name:'Unsafe original',exact:true}).count(),0,'credential-bearing originals are not links');
  const v1=structuredClone(status.current);
  await panel.getByRole('button',{name:'Propose update',exact:true}).click();
  await panel.getByRole('heading',{name:'Proposed update',exact:true}).waitFor();
  await board.getByRole('button',{name:'Review proposal · Fixture topic',exact:true}).waitFor();
  status.proposals.at(-1).needs_refresh=true;status.proposals.at(-1).reasons=['Fixture evidence changed'];
  await panel.getByRole('button',{name:'Refresh status',exact:true}).click();
  await panel.getByText('Fixture evidence changed',{exact:true}).waitFor();
  assert.equal(await panel.getByRole('button',{name:'Approve',exact:true}).isDisabled(),true,'stale evidence disables approval even with the same base version');
  await panel.getByLabel('Knowledge review note').fill('');
  await panel.getByRole('button',{name:'Reject',exact:true}).click();
  await board.getByRole('button',{name:'Update · Fixture topic',exact:true}).waitFor();
  await panel.getByText('✓ Reviewed v1',{exact:true}).waitFor();
  assert.deepEqual(status.current,v1,'rejecting an update retains the exact reviewed v1');
  assert.equal(status.history.length,1,'rejection never adds an adopted version');
  assert.deepEqual(requests.filter(r=>r.path.endsWith('/knowledge_review')).at(-1).body,{subject_id:'fixture-topic',proposal_id:'fixture-draft-2',action:'reject',base_version:1,rationale:'Explicit user rejection after reviewing this knowledge proposal.'});
  failNextStatus=true;await panel.getByRole('button',{name:'Refresh status',exact:true}).click();
  await panel.getByRole('alert').filter({hasText:'Fixture status unavailable'}).waitFor();
  await panel.getByText('✓ Reviewed v1',{exact:true}).waitFor();
  const mutationsBefore=requests.filter(r=>!r.path.endsWith('/knowledge_status')).length;
  await page.getByRole('button',{name:'Close fixture knowledge',exact:true}).click();
  await page.getByRole('button',{name:'Reopen fixture knowledge',exact:true}).click();
  await panel.getByText('✓ Reviewed v1',{exact:true}).waitFor();
  assert.equal(requests.filter(r=>!r.path.endsWith('/knowledge_status')).length,mutationsBefore,'restoring status never replays model/build/proposal/review actions');
  assert.equal(await page.evaluate(()=>window.fixtureBuilds),2,'only intentional create/update actions invoke the fixture build');
  await panel.getByText('Version history · 1',{exact:true}).click();
  await panel.locator('summary').filter({hasText:/^v1 ·/}).waitFor();
  const evidence=page.getByRole('region',{name:'Find more topic evidence',exact:true});
  assert.equal(requests.some(r=>r.path==='/api/apps/presentation-forge/state'),false,'discovery does not run on mount');
  await evidence.getByRole('button',{name:'Find more evidence',exact:true}).click();
  await evidence.getByRole('status').filter({hasText:'1 suggestions'}).waitFor();
  assert.equal(requests.some(r=>r.path==='/api/apps/presentation-forge/state'),false,'excluded presentations are not searched');
  assert.equal(await evidence.getByRole('checkbox',{checked:true}).count(),0,'suggestions start unchecked');
  assert.equal(await page.evaluate(()=>window.fixtureEvidenceLinks?.length||0),0,'finding evidence never connects it');
  await page.getByRole('checkbox',{name:'Fixture include presentations',exact:true}).check();
  await evidence.getByRole('button',{name:'Find more evidence',exact:true}).click();
  await evidence.getByRole('status').filter({hasText:'3 suggestions'}).waitFor();
  await evidence.getByText('Scality architecture deck',{exact:true}).waitFor();
  await evidence.getByText('HBM infrastructure deck',{exact:true}).waitFor();
  await evidence.getByText('HBM architecture notes',{exact:true}).waitFor();
  assert.equal(await evidence.getByRole('checkbox',{checked:true}).count(),0);
  await evidence.getByRole('checkbox',{name:'HBM architecture notes',exact:true}).check();
  await evidence.getByRole('button',{name:'Connect selected',exact:true}).click();
  await evidence.getByRole('status').filter({hasText:'1 selected item connected.'}).waitFor();
  assert.deepEqual(await page.evaluate(()=>window.fixtureEvidenceLinks),['source:fixture-evidence-doc'],'only the selected document is connected');
  await evidence.getByRole('checkbox',{name:'Select all suggestions',exact:true}).check();
  await evidence.getByRole('button',{name:'Connect selected',exact:true}).click();
  await evidence.getByRole('status').filter({hasText:'2 selected items connected.'}).waitFor();
  assert.deepEqual(await page.evaluate(()=>window.fixtureEvidenceLinks),['source:fixture-evidence-doc','presentation-forge:fixture-hbm','presentation-forge:fixture-scality']);
  assert.equal(await page.evaluate(()=>window.fixtureLinksMaxConcurrency),1,'selected candidates connect sequentially');
  fs.mkdirSync(path.join(root,'proof'),{recursive:true});
  for(const width of [1280,320])for(const theme of ['light','dark']){
    await page.setViewportSize({width,height:width===320?900:1000});await page.evaluate(value=>document.documentElement.dataset.theme=value,theme);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,theme+' '+width+' has no horizontal overflow');
    assert.equal(await board.locator('.ph-topic-knowledge-action').evaluate(el=>el.getBoundingClientRect().height>=44),true,'mobile-safe board action target');
    const file='proof/topic-knowledge-'+width+'-'+theme+'.png';await page.screenshot({path:path.join(root,file),fullPage:true});screenshots.push(file);
  }
  await board.getByRole('button',{name:'Update · Fixture topic',exact:true}).focus();
  assert.equal(await board.getByRole('button',{name:'Update · Fixture topic',exact:true}).evaluate(el=>el===document.activeElement),true,'board action keyboard focus');
  assert.equal(requests.every(r=>r.method==='POST'&&/\/knowledge_(status|propose|review)$/.test(r.path)||r.method==='GET'&&r.path==='/api/apps/presentation-forge/state'),true,'only knowledge and explicitly selected mocked presentation endpoints are used');
  assert.deepEqual(errors,[]);
  const receipt={status:'passed',mode:'SOURCE-ONLY labelled mock fixture; not installed acceptance',dependenciesInstalled:false,hostTheme:'unmodified host design-tokens.css',checks:['board Consolidate → Review proposal → Update','draft requires explicit approval','approve/reject POST bodies and base versions with default nonempty rationale','rejected update retains exact reviewed v1 and history','stale proposal blocks approval at unchanged base version','nested original URL supported; credential-bearing original rejected','failed status keeps reviewed v1 visible','reopen is read only, no model or mutation replay','separate board buttons with keyboard focus and 44px targets','discovery searches HBM and Scality separately and finds documents plus decks','excluded providers not searched; no discovery on mount or automatic selections','connect selected links only chosen items; select all connects remaining items sequentially','desktop/mobile light and dark without horizontal overflow','no browser errors or live model/native-data APIs'],screenshots,requests};
  fs.writeFileSync(path.join(root,'proof/topic-knowledge-ui.json'),JSON.stringify(receipt,null,2)+'\n');console.log(JSON.stringify(receipt,null,2));
}finally{if(browser)await browser.close();server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}
