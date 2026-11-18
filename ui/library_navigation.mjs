export const LIBRARY_SECTIONS=['Explore','Connect','Ask','Consolidate','Reuse','Revisit','Clean up','Maintenance','Expose'];
export function normalizeLibraryNavigation(value){
  if(!value||value.version!==1)return null;
  return {version:1,section:LIBRARY_SECTIONS.includes(value.section)?value.section:'Explore',subject_id:typeof value.subject_id==='string'?value.subject_id.slice(0,200):'',repository_query:typeof value.repository_query==='string'?value.repository_query.replace(/[\r\n]/g,' ').slice(0,300):''};
}
export function restoredSubjectId(value,subjects){const id=normalizeLibraryNavigation(value)?.subject_id;return subjects.some(s=>s.id===id)?id:subjects[0]?.id||'';}
