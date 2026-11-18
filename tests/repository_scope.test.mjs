import test from 'node:test';import assert from 'node:assert/strict';
import {normalizeRepositoryScope,resolveRepositoryScope,changeRepositoryScope,scopePreferenceSaved} from '../ui/repository_scope.mjs';
const collections=Array.from({length:7},(_,i)=>({id:'repo-'+i}));
test('default is first five registered visible collections, never native-only or hidden',()=>{
  const s=resolveRepositoryScope([{native_source_id:'not-registered'},{id:'hidden',hidden:true},...collections],null);
  assert.deepEqual(s.selectedIds,['repo-0','repo-1','repo-2','repo-3','repo-4']);assert.equal(s.omittedCount,2);assert.equal(s.defaulted,true);
});
test('explicit empty and opt-outs survive round-trip, removed collections cannot widen scope',()=>{
  let p=changeRepositoryScope(collections,null,'repo-1',false);assert.equal(p.selected_ids.includes('repo-1'),false);
  assert.deepEqual(resolveRepositoryScope(collections,JSON.parse(JSON.stringify(p))).selectedIds,p.selected_ids);
  assert.deepEqual(resolveRepositoryScope(collections,{version:1,selected_ids:[],excluded_ids:collections.map(c=>c.id)}).selectedIds,[]);
  assert.deepEqual(resolveRepositoryScope([],{version:1,selected_ids:['repo-0'],excluded_ids:[]}).selectedIds,[]);
});
test('new-subject discovery uses saved selection; full scope rejects sixth rather than silently truncating',()=>{
  const saved={version:1,selected_ids:['repo-6'],excluded_ids:['repo-0']};assert.deepEqual(resolveRepositoryScope(collections,saved).selectedIds,['repo-6']);
  assert.throws(()=>changeRepositoryScope(collections,null,'repo-5',true),/at most five/);
});
test('ignored backend field is not represented as a saved preference',()=>{
  const p={version:1,selected_ids:[],excluded_ids:['repo-0']};assert.equal(scopePreferenceSaved(p,{}),false);assert.equal(scopePreferenceSaved(p,{repository_scope:p}),true);assert.equal(normalizeRepositoryScope({version:2}),null);
});
