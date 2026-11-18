import test from 'node:test';
import assert from 'node:assert/strict';
import {repositorySourceRequest,selectRepositoryDocumentationRoot,nativeRepositoryCollections,repositorySourceStatus,searchRepositorySources,normalizeRepositoryHit,groupPublicationMappings,repositoryFileChanges,controlRepositorySource,repositoryRegistrySelection,searchOriginalRepositories,searchRepositoryMaterials,normalizeRepositoryExcerpt,readRepositoryExcerpt,loadRepositoryCollections} from '../ui/repository_sources.mjs';
import {discoverSubjectMaterial} from '../ui/subject_discovery.mjs';
import {collectQuestionContext} from '../ui/question_templates.mjs';
import {normalizeKnowledge} from '../ui/crew_sources.mjs';
const collection={name:'Selected pages',native_source_id:'source-a',documentsRoot:'/repo/pages',root:'/repo',gitRemote:'https://github.com/example/docs',observedRevision:'abc',namespace:'personal-agi-repositories'};
test('documentation roots remain explicitly selected without workstation shortcuts',()=>{
  assert.deepEqual(selectRepositoryDocumentationRoot('/selected/repository/'),{root:'/selected/repository',documentsRoot:'/selected/repository',autoDetected:false});
  assert.equal(selectRepositoryDocumentationRoot('/other/docs').documentsRoot,'/other/docs');
  const request=repositorySourceRequest({name:'My pages',documentsRoot:'/repo/pages'});
  assert.equal(request.properties.chunk_budget,2);assert.equal(request.properties.confine_to_root,true);assert.deepEqual(request.properties.include_extensions,['.md','.txt']);assert.ok(request.properties.extra_skip_dirs.includes('generated'));
  for(const path of ['/repo/../secrets','/repo/.env','//remote/share'])assert.throws(()=>repositorySourceRequest({name:'Pages',documentsRoot:path}));
  assert.deepEqual(repositoryRegistrySelection('/repo','/repo/pages'),{repository_root:'/repo',docroots:['pages']});assert.throws(()=>repositoryRegistrySelection('/repo','/other/pages'));
});
test('native catalog/status never turns pending registration into completed indexing or Git revision proof',async()=>{
  const row={id:'source-a',source_type:'local_folder',name:'Pages',uri:'/repo/pages',sync_status:'pending_confirmation',properties:JSON.stringify({namespace:'personal-agi-repositories'}),item_count:0,spend:{chunks_embedded:0}};
  assert.equal(nativeRepositoryCollections([row])[0].native_source_id,'source-a');
  const result=await repositorySourceStatus({get:async p=>p.endsWith('/files')?{files:[],total:0,done:0,failed:0,skipped:0}:[row]},'source-a');assert.equal(result.status,'pending_confirmation');assert.equal(result.indexedGitRevision,null);assert.equal(result.progress.done,0);
  assert.equal((await repositorySourceStatus({get:async()=>[]},'missing')).status,'missing');
});
test('repository search includes exact native source and namespace; foreign hits fail closed',async()=>{
  const paths=[];const api={get:async path=>{paths.push(path);return {items:[{id:'k',title:'Actual native title',status:'active',source_id:'source-a',namespace:collection.namespace,file_path:'/repo/pages/a/page.md',content:'Evidence',content_hash:'hash'}]};}};
  const [result]=await searchRepositorySources(api,'specific topic',[collection]);assert.equal(result.status,'ready');const params=new URL('http://native'+paths[0]).searchParams;assert.equal(params.get('source_id'),'source-a');assert.equal(params.get('namespace'),collection.namespace);assert.equal(result.items[0].repository.relativePath,'a/page.md');
  const [foreign]=await searchRepositorySources({get:async()=>({items:[{id:'bad',status:'active',source_id:'other',namespace:collection.namespace,content:'foreign'}]})},'topic',[collection]);assert.equal(foreign.status,'error');assert.deepEqual(foreign.items,[]);
  await assert.rejects(searchRepositorySources(api,'topic',[{}]),/registered/);
});
test('published copies share one evidence chain and missing publication URLs stay missing',()=>{
  const rows=[{relative_file:'pages/a/page.md',evidence_group:'group',git_revision:'abc',published_url:'https://example.org/a',space:'A'},{relative_file:'pages/a/page.md',evidence_group:'group',git_revision:'abc',published_url:'',space:'B'}];
  const groups=groupPublicationMappings(rows);assert.equal(groups.length,1);assert.equal(groups[0].publishedCopies.length,2);assert.equal(groups[0].remoteCurrentVerified,false);assert.equal(groups[0].publishedCopies[1].url,null);
  const hit=normalizeRepositoryHit({id:'k',title:'Native page title',scope:{sourceId:'source-a'},locator:{filePath:'/repo/pages/a/page.md'}},{...collection,pages:rows});assert.equal(hit.repository.gitAnchor,'https://github.com/example/docs/blob/abc/pages/a/page.md');assert.deepEqual(hit.repository.publishedUrls,['https://example.org/a']);assert.equal(hit.repository.indexedGitRevision,null);assert.equal(hit.title,'Native page title');
  assert.throws(()=>normalizeRepositoryHit({scope:{sourceId:'other'}},collection),/outside/);
});
test('incremental observations distinguish first observation, missing and native metadata changes',()=>{
  assert.equal(repositoryFileChanges(null,[]).baseline,true);
  const before=[{file_path:'a',mtime:1,status:'done',item_count:1},{file_path:'old'}],after=[{file_path:'a',mtime:2,status:'pending',item_count:1},{file_path:'new'}];
  assert.deepEqual(repositoryFileChanges(before,after),{baseline:false,added:['new'],missing:['old'],metadataChanged:['a']});
});
test('native controls require explicit source and supported operation; calls are bounded',async()=>{
  const calls=[];await controlRepositorySource({post:async(...args)=>{calls.push(args);return {status:'paused'};}},'source-a','pause');assert.equal(calls[0][0],'/api/knowledge/sources/source-a/pause');assert.ok(calls[0][2].signal);await assert.rejects(controlRepositorySource({},'source-a','delete'),/supported/);
});
test('selected repository scope reaches both discovery and Ask without global Knowledge fallback',async()=>{
  const calls=[];const api={get:async path=>{calls.push({path});return {artifacts:[]};},post:async(path,body)=>{calls.push({path,body});return {hits:[],retrieval:'literal_git_worktree',indexed:false,semantic:false,coverage:{returned:0}};}};
  const direct={...collection,id:'registered'},subject={id:'s',title:'Topic',purpose:'Narrow question',materials:[],relations:[]};const found=await discoverSubjectMaterial(api,subject,{collections:[direct]});assert.equal(found.coverage.find(c=>c.service.startsWith('Repository')).status,'ready');
  const question=await collectQuestionContext(api,'Topic',subject,{collections:[direct]});assert.equal(question.coverage.repositoryCollections[0].collection_id,'registered');assert.equal(calls.some(c=>c.path.startsWith('/api/knowledge')),false);assert.ok(calls.filter(c=>c.body).every(c=>c.body.op==='search'&&c.body.id==='registered'));
});
const raw={collection_id:'c',title:'Real page',relative_file:'pages/a/page.md',excerpt:'Literal source excerpt',excerpt_start:5,excerpt_end:27,source_hash:'source-hash',excerpt_hash:'excerpt-hash',git_revision:'head',working_tree_modified:true,published_urls:['https://example.org/recorded'],evidence_group:'c:pages/a/page.md',tags:['existing'],markdown_links:[{label:'Original link',target:'../b/page.md'}],private:true,external_use_authorized:false};
const directCollection={id:'c',name:'Original docs',root:'/repo',documentsRoot:'/repo/pages',docroots:['pages'],gitRemote:'https://github.com/example/docs'};
test('direct reads need no Knowledge source, import, model or persisted source body',async()=>{
  const writes=[];const api={post:async(path,body,opts)=>{writes.push({path,body,opts});return {hits:[raw],retrieval:'literal_git_worktree',indexed:false,semantic:false,coverage:{eligible_files:2,returned:1}};}};
  const [result]=await searchRepositoryMaterials(api,'Literal',[directCollection]);assert.equal(result.status,'ready');assert.equal(writes.length,1);assert.deepEqual(writes[0].body,{op:'search',id:'c',query:'Literal',limit:5});assert.ok(writes[0].opts.signal);assert.equal(result.items[0].sourceType,'repository_excerpt');assert.equal(result.items[0].repository.indexed,false);assert.equal(result.items[0].repository.semantic,false);assert.equal(result.items[0].revision.workingTreeModified,true);assert.deepEqual(result.items[0].repository.tags,['existing']);assert.equal(result.items[0].externalUseAuthorized,false);
});
test('direct query bounds, foreign collections, traversal and changed hash cannot broaden retrieval',async()=>{
  let calls=0;const api={post:async()=>{calls++;return {indexed:false,semantic:false,item:{...raw,source_hash:'changed'}};}};
  for(const q of ['', 'a\nb','x'.repeat(301)])await assert.rejects(searchOriginalRepositories(api,q,[directCollection]));assert.equal(calls,0);assert.throws(()=>normalizeRepositoryExcerpt({...raw,collection_id:'other'},directCollection),/outside/);assert.throws(()=>normalizeRepositoryExcerpt({...raw,relative_file:'../private'},directCollection),/provenance/);
  const reference=normalizeRepositoryExcerpt(raw,directCollection);await assert.rejects(readRepositoryExcerpt(api,reference),/changed/);
});
test('bounded original read preserves exact hash, excerpt offsets and expected source snapshot',async()=>{
  let body;const reference=normalizeRepositoryExcerpt(raw,directCollection);const result=await readRepositoryExcerpt({post:async(_path,b)=>{body=b;return {item:raw,indexed:false,semantic:false};}},reference,{length:9000});assert.equal(body.expected_hash,'source-hash');assert.equal(body.relative_file,'pages/a/page.md');assert.equal(body.start,5);assert.equal(body.length,8000);assert.equal(result.revision.excerptHash,'excerpt-hash');assert.equal(result.repository.publishedUrls[0],'https://example.org/recorded');
});
test('registered original repositories remain usable when native Knowledge catalog is denied',async()=>{
  const result=await loadRepositoryCollections({get:async()=>{throw Error('native denied');},post:async()=>({collections:[{id:'c',name:'Docs',repository_root:'/repo',docroots:['pages'],native_source_id:''}]})});assert.equal(result.collections[0].id,'c');assert.equal(result.collections[0].documentsRoot,'/repo/pages');assert.equal(result.nativeCatalogError,'native denied');
});
test('Ask puts direct repository excerpts separately from indexed Knowledge with coverage',async()=>{
  const context=await collectQuestionContext({get:async()=>({artifacts:[]}),post:async()=>({hits:[raw],retrieval:'literal_git_worktree',indexed:false,semantic:false,coverage:{returned:1}})},'Literal',null,{collections:[directCollection]});assert.equal(context.repositoryExcerpts.length,1);assert.equal(context.knowledge.length,0);assert.equal(context.repositoryExcerpts[0].sourceType,'repository_excerpt');assert.equal(context.repositoryExcerpts[0].repository.indexed,false);assert.equal(context.coverage.repositoryCollections[0].collection_id,'c');
});
test('already enriched copy is an attached reference to the original evidence unit',async()=>{
  const c={...directCollection,native_source_id:'s',native:{item_count:1,sync_status:'paused'}},api={post:async()=>({hits:[raw],retrieval:'literal_git_worktree',indexed:false,semantic:false,coverage:{returned:1}}),get:async()=>({items:[{id:'native-copy',title:'Native title',source_id:'s',status:'active',_file_path:'/repo/pages/a/page.md',content:'Enriched existing copy'}]})};const [r]=await searchRepositoryMaterials(api,'Literal',[c],{includeSharedKnowledge:true});assert.equal(r.items.length,1);assert.deepEqual(r.items[0].nativeKnowledgeReferences,[{itemId:'native-copy',sourceId:'s'}]);assert.equal(r.coverage.enriched.count,1);
});
test('actual native _file_path and Markdown frontmatter repair placeholder display without fabricating title or indexed revision',()=>{
  const native=normalizeKnowledge({id:'real-shaped-item',title:'---',status:'active',source_id:'source-a',_file_path:'/repo/pages/a/page.md',content:'---\ntitle: "Benchmark"\n---\n# Benchmark\nActual indexed content.'});
  const hit=normalizeRepositoryHit(native,collection);assert.equal(hit.repository.relativePath,'a/page.md');assert.equal(hit.title,'Benchmark');assert.equal(hit.nativeTitle,'---');assert.equal(hit.titleOrigin,'indexed_markdown_frontmatter');assert.equal(hit.repository.indexedGitRevision,null);
});
