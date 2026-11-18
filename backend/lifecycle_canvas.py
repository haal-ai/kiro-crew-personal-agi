"""Render a validated immutable revision as Canvas TSX, never standalone HTML."""
import json

from .problem_analysis import _hash


SOURCE = r'''import { H1,H2,H3,Table,useHostTheme } from "crew/canvas";
import { useEffect,useState } from "react";
function HistoryTable({headers,rows}) { return <Table columns={headers.map((header,i)=>({key:String(i),header}))} rows={rows.map(row=>Object.fromEntries(row.map((value,i)=>[String(i),value])))}/>; }
// >>> canvas:data
const data=__DATA__;
// <<< canvas:data
export default function LifecycleHistoryReport(){
 const t=useHostTheme(),[tab,setTab]=useState('History'),[query,setQuery]=useState(''),[selected,setSelected]=useState('');
 useEffect(()=>{if(tab==='Evidence'&&selected){document.getElementById('lifecycle-source-'+selected)?.scrollIntoView({block:'nearest'});}},[tab,selected,query]);
 const match=x=>JSON.stringify(x).toLowerCase().includes(query.toLowerCase());
 const para={lineHeight:1.65,margin:'8px 0'},small={fontSize:12,color:t.text.tertiary},rule={borderBottom:'1px solid '+t.stroke.primary,padding:'15px 0'};
 const button={padding:'7px 12px',background:t.fill.secondary,color:t.text.primary,border:'1px solid '+t.stroke.primary,borderRadius:6,cursor:'pointer'};
 const safeURL=value=>{try{const u=new URL(value,'https://crew.invalid');return typeof value==='string'&&(/^(https?:\/\/|\/(?!\/))/.test(value))&&!/^\/(Users|home|private|etc)\//.test(value)&&['http:','https:'].includes(u.protocol)&&!u.username&&!u.password?value:null;}catch{return null;}};
 const cite=ids=><span style={small}>Evidence: {ids.map(id=><button key={id} style={{...button,fontSize:11,margin:3}} onClick={()=>{setSelected(id);setTab('Evidence');setQuery('');}}>{data.evidence.find(e=>e.id===id)?.label||id}</button>)}</span>;
 const event=e=><article key={e.title+e.date} style={rule}><div style={small}>{e.date||'Date unknown'} · {e.status.replaceAll('_',' ')} · source-reported</div><H3>{e.title}</H3><p style={para}>{e.text}</p>{e.change_type&&<p style={small}>Knowledge change: {e.change_type}</p>}{cite(e.citations)}</article>;
 return <main style={{background:t.bg.editor,color:t.text.primary,padding:24,maxWidth:1100,margin:'0 auto',fontFamily:'system-ui',overflowWrap:'anywhere'}}>
 <div style={small}>Lifecycle history · {data.target.type} · revision {data.number} · {data.created}</div>
 <H1>{data.target.title}</H1><p style={para}>{data.report.summary}</p>
 <p style={{...para,padding:12,background:t.fill.tertiary,color:t.text.primary}}>{data.assurance}</p>
 <p style={small}>Evidence matched the saved knowledge when this history revision was saved. This is a frozen report; it does not check later source changes. Check status or prepare an update through Personal AGI → Lifecycle history; updates create another revision.</p>
 <nav aria-label="Lifecycle report sections" style={{display:'flex',gap:8,flexWrap:'wrap',margin:'18px 0'}}>{['History','Issues','Changes','Evidence'].map(name=><button key={name} style={{...button,background:tab===name?t.accent.control:t.fill.secondary,color:tab===name?t.text.onAccent:t.text.primary}} aria-current={tab===name?'page':undefined} onClick={()=>setTab(name)}>{name}</button>)}</nav>
 <label>Search this history <input value={query} onChange={e=>setQuery(e.target.value)} style={{padding:8,maxWidth:'100%',background:t.bg.editor,color:t.text.primary,border:'1px solid '+t.stroke.primary}}/></label>
 {tab==='History'&&<section>{[['Original intent','original_intent'],['Milestones','milestones'],['Decisions','decisions'],['Knowledge evolution','knowledge_changes']].filter(([,key])=>data.report[key].some(match)).map(([title,key])=><section key={key}><H2>{title}</H2>{data.report[key].filter(match).map(event)}</section>)}{!['original_intent','milestones','decisions','knowledge_changes'].some(k=>data.report[k].some(match))&&<p>No supported events match this search.</p>}</section>}
 {tab==='Issues'&&<section><H2>Issues and fixes</H2>{data.report.issues.filter(match).map((issue,i)=><details key={i} style={rule}><summary style={{cursor:'pointer'}}>{issue.title} · {issue.date||'Date unknown'}</summary><p style={para}>{issue.problem}</p>{cite(issue.citations)}{!!issue.attempts.length&&<H3>Attempted fixes</H3>}{issue.attempts.map(event)}{!!issue.outcomes.length&&<H3>Reported outcomes</H3>}{issue.outcomes.map(event)}{!!issue.gaps.length&&<H3>Remaining gaps</H3>}<ul>{issue.gaps.map((g,n)=><li key={n}>{g}</li>)}</ul></details>)}{!!data.report.contradictions.length&&<H2>Contradictions retained</H2>}{data.report.contradictions.filter(match).map((c,i)=><article key={i} style={rule}><p>{c.text}</p>{cite(c.citations)}</article>)}{!!data.report.gaps.length&&<H2>Overall gaps</H2>}<ul>{data.report.gaps.filter(match).map((g,i)=><li key={i}>{g}</li>)}</ul></section>}
 {tab==='Changes'&&<section><H2>This revision</H2><HistoryTable headers={['Field','Value']} rows={[
 ['Revision',String(data.number)],['Previous revision',data.previous_revision_id||'First recorded revision'],['Report digest',data.report_digest],['Evidence packet digest',data.packet_digest]]}/>
 <H3>Changed sections</H3><ul>{data.changes.changed_sections.map(s=><li key={s}>{s.replaceAll('_',' ')}</li>)}</ul>{data.changes.section_deltas.map(d=><details key={d.section} style={rule}><summary>{d.section.replaceAll('_',' ')} · {d.before_count} → {d.after_count} entries</summary>{['added','removed','changed'].map(k=>d[k].length>0&&<div key={k}><strong>{k}</strong><ul>{d[k].map(title=><li key={title}>{title}</li>)}</ul></div>)}{!!d.omitted_titles&&<p>{d.omitted_titles} additional titles omitted from this bounded comparison.</p>}</details>)}<p>{data.changes.added_citations.length} source-version citations added; {data.changes.removed_citations.length} removed from this revision. Earlier revisions remain in Personal AGI.</p><H3>AI review notes</H3><ul>{data.report.review_notes.filter(match).map((s,i)=><li key={i}>{s}</li>)}</ul></section>}
 {tab==='Evidence'&&<section><H2>Coverage and omissions</H2><HistoryTable headers={['Measure','Count']} rows={Object.entries(data.coverage).filter(([k,v])=>typeof v==='number').map(([k,v])=>[k.replaceAll('_',' '),String(v)])}/><ul>{data.coverage.gaps.map((s,i)=><li key={i}>{s}</li>)}</ul><p style={small}>Provenance groups describe known source lineage, not verified independent witnesses.</p><H2>Frozen source versions</H2>{data.evidence.filter(match).map(e=><section key={e.id} id={'lifecycle-source-'+e.id} style={rule}><button type="button" aria-expanded={selected===e.id} aria-controls={'lifecycle-body-'+e.id} style={{...button,width:'100%',textAlign:'left'}} onClick={()=>setSelected(current=>current===e.id?'':e.id)}>{e.label} · {e.title} · version {e.version}</button><div id={'lifecycle-body-'+e.id} hidden={selected!==e.id}><p style={small}>{e.id}</p><p>Source date: {e.source_date||'Unknown'} · captured: {e.captured_at||'Unknown'} · {e.truncated?'Excerpt truncated':'Captured text supplied'}</p>{safeURL(e.url)?<a style={{color:t.text.link}} href={safeURL(e.url)} target="_blank" rel="noopener noreferrer">Open original reference</a>:<p style={small}>Original reference: {e.url||'Not recorded; captured evidence only'}</p>}<p style={small}>Provenance group: {e.corroboration_group}<br/>Source hash: {e.hash}<br/>Excerpt hash: {e.excerpt_hash}</p><pre style={{whiteSpace:'pre-wrap',font:'13px/1.6 system-ui',background:t.fill.tertiary,color:t.text.primary,padding:12}}>{e.text}</pre><details><summary>Origin metadata</summary><pre style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(e.origin,null,2)}</pre></details></div></section>)}</section>}
 </main>;
}
'''


def publication(domain, data):
    if set(data) != {'action', 'history_id', 'revision_id'}:
        raise ValueError('Canvas publication requires an exact saved history revision')
    state = domain.status({'history_id': data['history_id'], 'revision_id': data['revision_id']})
    revision = state.get('revision')
    if not revision:
        raise ValueError('Generate a lifecycle revision before publishing')
    if _hash(revision['report']) != revision['report_digest'] or _hash(revision['packet']) != revision['packet_digest']:
        raise ValueError('Lifecycle revision integrity check failed')
    evidence = [{**item, 'label': 'S' + str(index + 1)} for index, item in enumerate(revision['packet']['items'])]
    payload = {k: revision[k] for k in ('target', 'number', 'created', 'report', 'report_digest', 'packet_digest',
                                       'changes', 'previous_revision_id', 'assurance')}
    payload.update(evidence=evidence, coverage=revision['packet']['coverage'])
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace('<', '\\u003c').replace('>', '\\u003e')
    source = SOURCE.replace('__DATA__', encoded)
    return {'name': 'account~personal-agi-history-' + revision['history_id'] + '-v' + str(revision['number']),
            'source': source, 'source_digest': _hash(source),
            'managed': {'kind': 'personal-agi-history', 'historyId': revision['history_id'],
                        'revision': 'v' + str(revision['number']), 'reportDigest': revision['report_digest'],
                        'sourceDigest': _hash(source)},
            'revision_id': revision['id'], 'history_id': revision['history_id'], 'canvasType': 'report',
            'prompt': 'Immutable lifecycle history revision ' + str(revision['number']) + '. '
                      'Update through Personal AGI Lifecycle history; preserve this earlier revision.',
            'sources': list(dict.fromkeys(str(i.get('url')) for i in evidence if i.get('url')))[:40],
            'evidence_current': state['evidence_current']}
