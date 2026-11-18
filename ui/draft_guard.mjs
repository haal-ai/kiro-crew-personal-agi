export function createDraftGuard(value='',scope=''){
  let current={value,scope,revision:0},alive=true;
  return {
    observe(next,nextScope){if(current.value!==next||current.scope!==nextScope)current={value:next,scope:nextScope,revision:current.revision+1};},
    edit(next){current={...current,value:next,revision:current.revision+1};},
    capture:()=>({...current}),
    accepts:snapshot=>alive&&snapshot.revision===current.revision&&snapshot.scope===current.scope&&snapshot.value===current.value,
    close(){alive=false;current={...current,revision:current.revision+1};},
    open(){alive=true;}
  };
}
export function wordingRequest(prompt){return {prompt,context:'Improve wording only for this draft. Preserve every fact, uncertainty, citation, constraint and instruction. Do not add requirements, actions, sources or commitments. Return only the rewritten draft.'};}
export function wordingResult(original,response){
  if(response?.error||typeof response?.changed!=='boolean')throw Error('Invalid optimizer response.');
  if(!response.changed)return null;
  if(typeof response.optimized!=='string'||!response.optimized.trim())throw Error('No improved wording returned.');
  const anchors=text=>(text.match(/\[S:[^\]\r\n]+@\d+\]/g)||[]).sort();
  if(JSON.stringify(anchors(original))!==JSON.stringify(anchors(response.optimized)))throw Error('Optimizer changed citation anchors.');
  return response.optimized;
}
