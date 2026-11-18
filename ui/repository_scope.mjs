// Small per-user view preference only; never an authorization or source catalog.
export function normalizeRepositoryScope(value){
  if(!value||value.version!==1||!Array.isArray(value.selected_ids)||!Array.isArray(value.excluded_ids))return null;
  const clean=ids=>[...new Set(ids.filter(x=>typeof x==='string'&&x.length>0&&x.length<=200))];
  return {version:1,selected_ids:clean(value.selected_ids).slice(0,5),excluded_ids:clean(value.excluded_ids).slice(0,200)};
}
export function resolveRepositoryScope(collections,preference){
  const available=collections.filter(c=>c.id&&!c.hidden),ids=available.map(c=>c.id),pref=normalizeRepositoryScope(preference);
  const selectedIds=(pref?pref.selected_ids.filter(id=>ids.includes(id)):ids).slice(0,5);
  return {selectedIds,availableCount:available.length,omittedCount:available.length-selectedIds.length,defaulted:!pref,maxCollections:5};
}
export function changeRepositoryScope(collections,preference,id,checked){
  const current=resolveRepositoryScope(collections,preference),pref=normalizeRepositoryScope(preference);
  if(!collections.some(c=>c.id===id&&!c.hidden))throw Error('Repository is no longer registered or available.');
  if(checked&&!current.selectedIds.includes(id)&&current.selectedIds.length>=5)throw Error('Choose at most five repositories; deselect one first.');
  const selected=checked?[...new Set([...current.selectedIds,id])]:current.selectedIds.filter(x=>x!==id);
  const excluded=new Set(pref?.excluded_ids||[]);if(checked)excluded.delete(id);else excluded.add(id);
  return {version:1,selected_ids:selected,excluded_ids:[...excluded].slice(-200)};
}
export function scopePreferenceSaved(expected,response){return JSON.stringify(normalizeRepositoryScope(expected))===JSON.stringify(normalizeRepositoryScope(response?.repository_scope));}
