import {test} from 'node:test';
import assert from 'node:assert/strict';
import {nativeActivityState,beginActivity,updateActivity,activityRecords,dismissActivity,subscribeActivity,observeMaintenance,pendingQuestion} from '../ui/activity_state.mjs';
test('actual native states never confuse dispatch with completion',()=>{
  const messages=[{role:'user',content:'test'},{role:'assistant',content:'done'}];
  assert.equal(nativeActivityState({running:true,messages}).state,'running');
  assert.equal(nativeActivityState({running:true,pending_approval:true,messages}).state,'waiting');
  assert.equal(nativeActivityState({running:true,messages:[{role:'permission',meta:{resolved:false}}]}).state,'waiting');
  assert.equal(nativeActivityState({running:true,messages:[{role:'permission',meta:{resolved:true}}]}).state,'running');
  assert.equal(nativeActivityState({running:false,messages}).state,'complete');
  assert.equal(nativeActivityState({stopping:true,messages}).state,'running');
  assert.equal(nativeActivityState({messages:[...messages,{role:'system',meta:{kind:'stop_event',state:'stopped'}}]}).state,'paused');
  assert.equal(pendingQuestion({pending:[{ask_id:'ask',questions:[{question:'Focus?'}]}]}),true);
  assert.equal(pendingQuestion({pending:[{card_id:'card',native:true,questions:[{}]}]}),true);
  assert.equal(pendingQuestion({pending:[{ask_id:'status',questions:[]}]}),false);
  assert.equal(nativeActivityState({running:false,messages:[]}).state,'unknown');
  assert.equal(nativeActivityState({interrupted:true,messages}).state,'paused');
  assert.equal(nativeActivityState({messages:[...messages,{role:'user'},{role:'error',content:'failed'}]}).state,'error');
  assert.equal(nativeActivityState({messages:[...messages,{role:'user'}]}).state,'unknown');
});
test('maintenance stopping stays active until settlement; fencing is uncertainty',()=>{
  observeMaintenance({runs:[{id:'fixture',mode:'dreaming',status:'stopping'}]});
  assert.equal(activityRecords().find(r=>r.id==='maintenance-fixture').state,'running');
  observeMaintenance({runs:[{id:'fixture',mode:'dreaming',status:'fenced'}]});
  assert.equal(activityRecords().find(r=>r.id==='maintenance-fixture').state,'unknown');
  observeMaintenance({runs:[{id:'fixture',mode:'dreaming',status:'stopped'}]});
  assert.equal(activityRecords().find(r=>r.id==='maintenance-fixture').state,'paused');
  dismissActivity('maintenance-fixture');
});
test('phase updates notify globally and a dismissed task cannot be revived by polling',()=>{
  let notices=0;const unsubscribe=subscribeActivity(()=>notices++);
  const id=beginActivity('Consolidating');updateActivity(id,{detail:'Reviewing'});
  assert.equal(activityRecords().find(r=>r.id===id).detail,'Reviewing');
  dismissActivity(id);updateActivity(id,{state:'running'});
  assert.equal(activityRecords().some(r=>r.id===id),false);assert.equal(notices,3);unsubscribe();
});
