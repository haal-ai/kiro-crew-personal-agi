// The app's single existing native STT/optimizer client, shared by all prose fields.
import React,{useContext,useEffect,useRef,useState} from 'react';
import {createDraftGuard,wordingRequest,wordingResult} from './draft_guard.mjs';
const h=React.createElement;
export const DraftScopeContext=React.createContext('');
export default function TextCapture({value='',onChange,api,report=()=>{},label='Notes / transcript',scopeKey:explicitScope,Button='button'}){
  const inheritedScope=useContext(DraftScopeContext),scopeKey=explicitScope??inheritedScope;
  const [phase,setPhase]=useState('idle');
  const guard=useRef(null),generation=useRef(0),recorder=useRef(null),stream=useRef(null),controller=useRef(null),alive=useRef(true),scope=useRef(scopeKey);
  if(!guard.current)guard.current=createDraftGuard(value,scopeKey);guard.current.observe(value,scopeKey);
  const tracksOff=()=>{stream.current?.getTracks().forEach(t=>t.stop());stream.current=null;};
  const cancel=()=>{generation.current++;controller.current?.abort();controller.current=null;if(recorder.current){recorder.current.onstop=null;if(recorder.current.state==='recording')recorder.current.stop();recorder.current=null;}tracksOff();};
  useEffect(()=>{alive.current=true;guard.current.open();return()=>{alive.current=false;guard.current.close();cancel();};},[]);
  useEffect(()=>{if(scope.current!==scopeKey){scope.current=scopeKey;cancel();setPhase('idle');}},[scopeKey]);
  const current=id=>alive.current&&generation.current===id;
  async function improve(){
    if(phase!=='idle'||!value.trim())return;
    const id=++generation.current,snapshot=guard.current.capture(),abort=new AbortController();controller.current=abort;setPhase('optimizing');
    const timer=setTimeout(()=>abort.abort(),30000);
    try{
      const result=await api.post('/api/optimizer/optimize',wordingRequest(snapshot.value),{signal:abort.signal});
      if(!current(id))return;
      if(!guard.current.accepts(snapshot)){report('Draft changed while wording was checked; your current text is preserved.');return;}
      const replacement=wordingResult(snapshot.value,result);
      if(replacement!==null){guard.current.edit(replacement);onChange(replacement);report('Wording improved in this draft. Nothing submitted.');}else report('Wording unchanged. Nothing submitted.');
    }catch{if(current(id))report('Improve wording unavailable. Your text is preserved.');}
    finally{clearTimeout(timer);if(current(id)){controller.current=null;setPhase('idle');}}
  }
  async function dictate(){
    if(phase==='recording'){setPhase('transcribing');recorder.current?.stop();return;}
    if(phase!=='idle')return;
    if(!navigator.mediaDevices?.getUserMedia||!globalThis.MediaRecorder){report('Dictation unavailable in this browser. Typing remains available.');return;}
    const id=++generation.current,start=guard.current.capture();setPhase('permission');
    try{
      const media=await navigator.mediaDevices.getUserMedia({audio:true});
      if(!current(id)||!guard.current.accepts(start)){media.getTracks().forEach(t=>t.stop());if(current(id)){setPhase('idle');report('Draft changed before recording started; your text is preserved.');}return;}
      stream.current=media;const rec=new MediaRecorder(media),chunks=[];recorder.current=rec;
      rec.ondataavailable=e=>{if(e.data?.size)chunks.push(e.data);};
      rec.onstop=async()=>{
        tracksOff();recorder.current=null;if(!current(id))return;setPhase('transcribing');
        const snapshot=guard.current.capture(),abort=new AbortController();controller.current=abort;const timer=setTimeout(()=>abort.abort(),90000);
        try{
          if(!chunks.length){report('Nothing was recorded. Your text is preserved.');return;}
          const form=new FormData(),type=rec.mimeType||'audio/webm',extension=type.includes('mp4')?'mp4':type.includes('ogg')?'ogg':'webm';form.append('audio',new Blob(chunks,{type}),'capture.'+extension);
          const response=await api.raw('/api/stt/transcribe',{method:'POST',body:form,signal:abort.signal});if(response.ok===false)throw Error('Transcription refused.');const result=await response.json();if(result.error||typeof result.text!=='string')throw Error('Invalid transcription response.');
          if(!current(id))return;
          if(!guard.current.accepts(snapshot)){report('Draft changed during transcription; your current text is preserved.');return;}
          if(result.text.trim()){const next=(snapshot.value?snapshot.value+'\n':'')+result.text;guard.current.edit(next);onChange(next);report('Dictation added to this draft. Nothing submitted.');}else report('Nothing was heard. Your text is preserved.');
        }catch{if(current(id))report('Host transcription unavailable. Your existing text is preserved.');}
        finally{clearTimeout(timer);if(current(id)){controller.current=null;setPhase('idle');}}
      };
      rec.start();setPhase('recording');
    }catch{tracksOff();if(current(id)){setPhase('idle');report('Microphone unavailable or permission declined. Your text is preserved.');}}
  }
  return h('section',{'aria-label':label+' input',className:'ph-text-capture'},h('label',{},label),
    h('div',{className:'ph-row'},h(Button,{type:'button',onClick:dictate,disabled:!['idle','recording'].includes(phase),'aria-pressed':phase==='recording'},phase==='recording'?'Stop dictation':'Dictate'),h(Button,{type:'button',onClick:improve,disabled:phase!=='idle'||!value.trim()},'Improve wording'),phase!=='idle'&&h('small',{role:'status'},phase==='permission'?'Waiting for microphone permission…':phase==='optimizing'?'Checking wording…':phase==='transcribing'?'Transcribing…':'Recording…')),
    h('textarea',{'aria-label':label,value,onChange:e=>{guard.current.edit(e.target.value);onChange(e.target.value);}}),h('small',{},'Draft only · never submitted automatically'));
}
