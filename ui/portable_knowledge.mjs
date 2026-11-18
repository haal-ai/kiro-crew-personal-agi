export const PORTABLE_MAX_BYTES=10*1024*1024;
const ROOT='/api/apps/personal-hub/',opts=()=>({signal:AbortSignal.timeout(25000)});
export function portableRawJSON(raw){
  if(typeof raw!=='string'||!raw.trim())throw Error('Choose a knowledge JSON file.');
  if(new TextEncoder().encode(raw).byteLength>PORTABLE_MAX_BYTES)throw Error('Knowledge file exceeds 10 MiB.');
  let parsed;try{parsed=JSON.parse(raw);}catch{throw Error('The file is not valid JSON.');}
  if(parsed?.format!=='personal-agi-knowledge'||parsed.version!==1)throw Error('Choose a personal-agi-knowledge version 1 JSON package.');
  return raw; // Preserve duplicate keys/whitespace for authoritative server validation.
}
export function portableApplyRequest(raw,preview){
  if(!preview||preview.can_apply!==true||preview.validatedRaw!==raw||!preview.bundle_digest||!preview.target_fingerprint)throw Error('Validate this exact file again before applying.');
  return {bundle:portableRawJSON(raw),bundle_digest:preview.bundle_digest,target_fingerprint:preview.target_fingerprint,confirm:true};
}
export function exposureRequest(enabled,subjectIds,runIds){
  if(typeof enabled!=='boolean'||!Array.isArray(subjectIds)||!Array.isArray(runIds))throw Error('Choose an explicit read-only access selection.');
  const clean=values=>[...new Set(values.filter(x=>typeof x==='string'&&x))];
  const subject_ids=clean(subjectIds),run_ids=clean(runIds);
  if(enabled&&!subject_ids.length)throw Error('Select at least one subject before enabling access.');
  return {version:1,enabled,subject_ids,run_ids};
}
export function portableSnapshotSources(subjects,subjectIds){
  const found=new Map();
  for(const subject of subjects.filter(s=>subjectIds.includes(s.id))){
    if((subject.materials||[]).some(s=>s.kind==='memory_excerpt'))continue; // Backend excludes the whole Memory-linked subject.
    for(const source of subject.materials||[]){
      if(!subject.sources?.includes(source.id)||source.kind==='memory_excerpt'||source.withdrawn||!(source.versions||[]).some(v=>typeof v.text==='string'&&v.text.trim()&&v.snapshot_available!==false))continue;
      found.set(source.id,{id:source.id,title:source.title,revisionCount:source.versions.length});
    }
  }
  return [...found.values()];
}
export async function exportPortableKnowledge(api,subjectIds,includeCapturedExcerpts=false,snapshotSourceIds=[]){
  if(!subjectIds.length)throw Error('Select at least one subject to export.');
  const snapshots=includeCapturedExcerpts===true;
  if(snapshots&&(!Array.isArray(snapshotSourceIds)||!snapshotSourceIds.length||snapshotSourceIds.length>200||snapshotSourceIds.some(id=>typeof id!=='string'||!/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}$/.test(id))))throw Error('Explicitly select 1–200 eligible captured sources.');
  const r=await api.post(ROOT+'knowledge_export',{subject_ids:[...subjectIds],include_captured_excerpts:snapshots,...(snapshots?{snapshot_source_ids:[...new Set(snapshotSourceIds)]}:{})},opts());
  if(!r?.collection_id||!r.bundle_digest||r.bundle?.format!=='personal-agi-knowledge'||r.bundle.version!==1||!Array.isArray(r.bundle.records)||!Array.isArray(r.bundle.source_manifest))throw Error('The export response is incomplete; nothing downloaded.');
  return {...r,downloadText:JSON.stringify(r.bundle,null,2)};
}
export async function previewPortableImport(api,raw){const r=await api.post(ROOT+'knowledge_import_preview',{bundle:portableRawJSON(raw)},opts());if(typeof r?.can_apply!=='boolean'||!r.bundle_digest||!r.target_fingerprint)throw Error('The import preview response is incomplete.');return {...r,validatedRaw:raw};}
export async function applyPortableImport(api,raw,preview){return api.post(ROOT+'knowledge_import_apply',portableApplyRequest(raw,preview),opts());}
export const getExposureStatus=api=>api.get(ROOT+'knowledge_exposure_status',opts());
export const configureExposure=(api,enabled,subjects,runs)=>api.post(ROOT+'knowledge_exposure_config',exposureRequest(enabled,subjects,runs),opts());
export async function refreshCommittedReceipt(receipt,refreshers){
  const results=await Promise.allSettled(refreshers.map(fn=>Promise.resolve().then(fn)));
  return {receipt,refreshErrors:results.filter(r=>r.status==='rejected').map(r=>r.reason?.message||String(r.reason))};
}
export function validateExposureProjection(value){
  if(!value?.collection_id||!Array.isArray(value.records)||!Array.isArray(value.sources)||!Array.isArray(value.coverage?.withheld)||value.coverage.access!=='authenticated_same_account_only'||value.coverage.originals_fetched!==false||value.coverage.native_knowledge_queried!==false||value.records.some(r=>!r||typeof r.kind!=='string'||!r.body||typeof r.body!=='object'||Array.isArray(r.body)))throw Error('Read-only response is incomplete or unexpected; no projection displayed.');
  return value;
}
export const readExposure=async api=>validateExposureProjection(await api.get(ROOT+'knowledge_exposure',opts()));
