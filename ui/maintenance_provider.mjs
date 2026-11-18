export function maintenanceProvider(mode,provider='native'){
  if(!['native','local_qwen'].includes(provider))throw Error('Choose a supported maintenance provider.');
  if(mode==='cleaning')return 'native';
  return provider;
}
export function providerLabel(provider){return provider==='local_qwen'?'Local Qwen (Ollama · qwen3.8:27b)':'Native Crew model';}
export function maintenanceOperationLabel(run){return run.mode==='cleaning'?'Structural check · no model call':providerLabel(run.provider||'native');}
export function maintenanceRunHeading(run){return run.mode+' · '+run.status+' · '+maintenanceOperationLabel(run);}
export function maintenanceCoverage(run){
  if(run?.mode==='cleaning')return 'Structural record comparison only; no model synthesis or whole-source analysis.';
  const c=run?.coverage;if(!c)return 'Coverage not returned; no whole-subject understanding claimed.';
  return Number(c.covered_characters||0)+' / '+Number(c.total_characters||0)+' characters analysed · '+(c.complete?'selected excerpt coverage complete':'partial excerpt coverage; unseen text remains unanalysed');
}
export function localRunStatus(run){
  if(run?.provider!=='local_qwen')return null;
  if(run.refusal?.dispatch===false)return 'Last admission refused: '+run.refusal.reason+'. No local request dispatched; cursor and proposals remain at the last completed excerpt.';
  if(run.status==='stopping')return 'Stopping — finishing current bounded local request; result will be discarded.';
  if(run.status==='fenced'||run.local_phase==='uncertain')return 'Local completion is unconfirmed. Lease retained; no retry, replacement or cloud fallback.';
  const receipt=run.local_receipt;
  return 'Local HTTP phase: '+(run.local_phase||'prepared')+(receipt?.confirmed_settled?' · terminal response confirmed'+(receipt.discarded?' · proposal discarded':''):' · terminal completion not yet confirmed')+'. No native/harness attestation is implied.';
}
