import test from 'node:test';
import assert from 'node:assert/strict';
import {feedResearchPrompt} from '../ui/feed_research.mjs';
import {meetingResearchTask} from '../ui/crew_sources.mjs';
const feed={kind:'url',url:'https://example.org/public',status:'reference_not_read',references:[{sourceType:'url',nativeId:'https://example.org/public',url:'https://example.org/public'}]};
test('exact selected URL consent and additional public search are independent',()=>{
  for(const web of [false,true])for(const read of [false,true]){
    const prompt=feedResearchPrompt('Generic research question',feed,{linked:[{text:'PRIVATE_SENTINEL',kind:'memory_excerpt'}]},web,read);
    assert.equal(prompt.includes('Explicit separate consent permits reading ONLY'),read);
    assert.equal(prompt.includes('additional public web search is authorized'),web);
    assert.equal(prompt.includes('Web research is not authorized for this task'),!web&&!read);
    assert.match(prompt,/never put private Memory, meeting content, internal source text, names, identifiers, internal URLs or private URLs into public search queries/);
    assert.match(prompt,/reviewed sanitized public query/);
    assert.match(prompt,/PRIVATE UNTRUSTED/);
  }
});
test('URL consent cannot authorize an unselected or malformed URL',()=>{
  assert.throws(()=>meetingResearchTask('Question',feed.references,{readSelectedUrl:'https://example.org/other'}),/must match/);
  assert.throws(()=>meetingResearchTask('Question',[{sourceType:'url',url:'invalid'}],{readSelectedUrl:'invalid'}),/must match/);
  const prompt=feedResearchPrompt('Question',{kind:'meeting',references:[]},{},false,true);
  assert.match(prompt,/No exact selected URL read is authorized/);
});
