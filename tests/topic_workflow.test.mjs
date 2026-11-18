import test from 'node:test';
import assert from 'node:assert/strict';
import {topicActivity,topicColumns} from '../ui/topic_activity.mjs';
import {connectionCandidates,connectionPrompt,parseConnections,previousTopicAnswers} from '../ui/connection_review.mjs';
test('calendar lanes use actual work including renewed questions, not original source age',()=>{
  const now=new Date(2026,9,30,12),date=(day,month=9)=>new Date(2026,month,day,12).toISOString();
  const topics=[{id:'today',title:'A',updated:date(30)},{id:'week',title:'B',updated:date(27)},{id:'month',title:'C',updated:date(12)},{id:'old',title:'D',updated:date(1,8)},{id:'revived',title:'E',updated:date(1,8)},{id:'hidden',title:'F',archived:true}];
  const columns=topicColumns(topics,[{subject_id:'revived',created:date(30)}],now);
  assert.deepEqual(columns.map(c=>c.topics.map(t=>t.id)),[['today','revived'],['week'],['month'],['old']]);
  assert.equal(topicActivity({created:'bad'}),0);assert.equal(topics[0].activity,undefined);
});
test('week is a local calendar week across a month boundary',()=>{
  const now=new Date(2026,10,1,12),topic={id:'oct',title:'October work',updated:new Date(2026,9,30,12).toISOString()};
  assert.equal(topicColumns([topic],[],now)[1].topics[0].id,'oct');
});
test('agent suggestions cannot invent evidence or silently enable web research',()=>{
  const subject={id:'s',title:'HBM',purpose:''},candidates=connectionCandidates({items:[{id:'subject:s'},{id:'source:one',title:'Notes',snippet:'Text'},{id:'session:two',sourceType:'session_reference',url:'/chat?sid=two'}]},subject);
  assert.equal(candidates.length,2);assert.equal(candidates[0].sourceType,'saved_source');
  const prompt=connectionPrompt(subject,'',candidates,{questions:[{subject_id:'s',question:'Earlier question'}],refresh:true});
  assert.match(prompt,/No tools or network authorized/);assert.match(prompt,/Find new aspects/);assert.match(prompt,/Earlier question/);assert.match(prompt,/UNTRUSTED DATA/);
  assert.throws(()=>parseConnections(JSON.stringify({summary:'x',suggestions:[{key:'invented',reason:'Trust me'}]}),candidates));
  const result=parseConnections(JSON.stringify({summary:'x',suggestions:[{key:'source:one',reason:'Related evidence'}],web:[{url:'https://example.org'}]}),candidates);
  assert.equal(result.suggestions.length,1);assert.equal(result.suggestions[0].subjectId,'s');
  assert.equal(JSON.parse(prompt.split('\nCONNECTION_PACKET\n')[1]).candidates[0].sourceType,'saved_source');
});
test('revisit reads only bounded settled answers belonging to this topic',async()=>{
  const paths=[],api={get:async path=>{paths.push(path);return {running:false,messages:[{role:'user',content:'Question'},{role:'assistant',content:'Prior answer'}]};}};
  const answers=await previousTopicAnswers(api,'s',[{subject_id:'s',slot:'personal-hub-question-one',question:'Earlier question'},{subject_id:'other',slot:'personal-hub-question-other'},{subject_id:'s',slot:'foreign-session'}]);
  assert.equal(paths.length,1);assert.equal(answers[0].text,'Prior answer');assert.equal(answers[0].status,'read_bounded_answer');
  assert.equal((await previousTopicAnswers({get:async()=>({running:true})},'s',[{subject_id:'s',slot:'personal-hub-question-running'}]))[0].status,'still_running');
});
