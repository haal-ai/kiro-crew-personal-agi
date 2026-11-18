// SOURCE-ONLY preview shim. Native integrations are intentionally unavailable.
import React from 'react';
const api={};
for(const method of ['get','post','put','patch','del'])api[method]=async(path,bodyOrInit,init)=>{
  const write=['post','put','patch'].includes(method);
  const response=await api.raw(path,{...(write?init:bodyOrInit),method:method==='del'?'DELETE':method.toUpperCase(),...(write?{headers:{'Content-Type':'application/json'},body:JSON.stringify(bodyOrInit)}:{})});
  return response.json();
};
api.raw=async(path,init={})=>{const response=await fetch(path,{...init,headers:{...init.headers,'X-Personal-Hub-Preview':'fixture-only'}});if(!response.ok){const e=Error(await response.text());e.status=response.status;throw e;}return response;};
export const useAppApi=()=>api;
export const useNavigate=()=>path=>{globalThis.__previewNavigation=path;};
export const useAppInfo=()=>({name:'personal-hub',version:'0.2.0'});
export function ChatEmbed({slotKey}){return React.createElement('div',{style:{padding:16}},'Source preview only — native chat / approval controls unavailable. Slot: '+slotKey);}
