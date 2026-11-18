// Literal display observations only; never a semantic relevance judgement.
export function readableRepositoryText(text){
  return String(text||'').replace(/^\s{0,3}#{1,6}\s+/gm,'').replace(/\[([^\]]+)\]\([^\n)]*\)/g,'$1').replace(/(\*\*|__|`{1,3})/g,'').replace(/^\s*[-*+]\s+/gm,'').replace(/\r/g,'');
}
export function repositoryPreview(text,query,max=320){
  const value=readableRepositoryText(text).replace(/\s+/g,' ').trim(),needle=String(query||'').trim().toLowerCase(),index=needle?value.toLowerCase().indexOf(needle):-1;
  const start=index>100?index-80:0,end=Math.min(value.length,start+max);
  return (start?'…':'')+value.slice(start,end)+(end<value.length?'…':'');
}
export function literalMatchParts(text,query){
  const value=String(text||''),needle=String(query||'').trim();
  if(!needle)return [{text:value,match:false}];
  const lower=value.toLowerCase(),term=needle.toLowerCase(),parts=[];let start=0,index;
  while((index=lower.indexOf(term,start))!==-1){if(index>start)parts.push({text:value.slice(start,index),match:false});parts.push({text:value.slice(index,index+needle.length),match:true});start=index+needle.length;}
  if(start<value.length)parts.push({text:value.slice(start),match:false});return parts;
}
export function repositoryMatchExplanation(item,query){
  const match=item.match;
  if(match&&match.query===query){const reasons={title:'Title matches the phrase.',path:'Repository path matches the phrase (slug separators normalized).',tag:'An existing frontmatter tag matches the phrase.',heading:'A section heading matches the phrase.',body:match.rank===7?'Body contains this text as a substring.':'Body mentions the exact phrase.'};if(reasons[match.kind])return reasons[match.kind]+(match.line?' Source line '+match.line+'.':'');}
  const term=String(query||'').trim().toLowerCase();
  if(!term)return 'Match details not supplied.';
  if(String(item.title||'').toLowerCase().includes(term))return 'Title contains the exact phrase.';
  if(String(item.snippet||'').toLowerCase().includes(term))return 'Excerpt mentions the exact phrase; the document title may cover a broader topic.';
  return 'Returned by selected-source search; the displayed excerpt does not show the phrase.';
}
