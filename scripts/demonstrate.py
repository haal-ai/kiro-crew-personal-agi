"""Replay a worker-authored recipe, not a fake native LLM integration.

All stage text below is deliberately authored and inspectable. No network,
models, connectors, host memory or host databases are accessed.
"""
import argparse
import json
from pathlib import Path
import sys
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.store import Store

MEETING = '''Sample meeting, 2026-10-28 13:00 UTC, Platform project.
Alex: Constraint: preserve source originals. No new model runtime.
Sam: Proposed decision: use an app-owned SQLite metadata index.
Assumption: fewer than 100 selected sources in this proof of concept.
Action: Sam checks the API contract. Question: retention is undecided.
No production rollout or automatic publication has been approved.
'''
SCHEMA = '''# User-supplied API/schema reference, sample v1
POST /sources accepts {key, text, url, version} and creates immutable revisions.
GET /sources?active=true excludes withdrawn sources.
A correction increments version and invalidates decisions citing prior content.
No delete-or-publish endpoint is part of this sample contract.
'''
RESEARCH = '''Sample research notes, 2026-10-28 13:05 UTC.
Question: how should we resume a small research project?
Option A: reference the selected source snapshots and their citations.
Option B: store only an uncited chat summary.
Requirement: a reader must be able to inspect original evidence and corrections.
Assumption: users can choose the sources they are allowed to read.
Open question: how will unavailable connectors affect coverage?
'''


def demonstrate(output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    originals=output/'originals';originals.mkdir(exist_ok=True)
    for name,text in [('meeting.txt',MEETING),('schema.txt',SCHEMA),('research.txt',RESEARCH)]:
        (originals/name).write_text(text)
    store=Store(output/'app-data')
    a=store.capture({'key':'sample:meeting','title':'Platform meeting','subject':'Platform','kind':'transcript','text':MEETING,'source_timestamp':'2026-10-28T13:00:00Z','url':'https://example.invalid/meetings/platform'})
    b=store.capture({'key':'sample:schema','title':'Source API contract','subject':'Platform','kind':'schema','text':SCHEMA,'url':'https://example.invalid/api/sources/v1'})
    c=store.capture({'key':'sample:research','title':'Research continuity options','subject':'Research','text':RESEARCH})
    refs=[{'id':s['id'],'version':len(s['versions'])} for s in (a,b)]
    ca,cb=[f"[S:{x['id']}@{x['version']}]" for x in refs]
    ar=store.start({'workflow':'architecture','sources':[a['id'],b['id']],'principles':'Preserve originals. No extra model runtime. Human approves decisions.','reviewer_models':['recipe-fixture-a','recipe-fixture-b']})
    texts=[
        f'Constraints: preserve originals, no new runtime {ca}. Assumption: fewer than 100 sources {ca}. Proposed decision: SQLite metadata {ca}. Person/action: Sam checks the contract {ca}. Open question: retention {ca}.',
        f'The supplied contract explicitly creates revisions and excludes withdrawn sources {cb}. This verifies what the supplied document states, not deployed behavior. Jira, Confluence and GitHub were unavailable in this local recipe; independent external verification is incomplete {ca}.',
        f'# ADR: proposed SQLite metadata index\nPreserve originals and use a small metadata index {ca}. The supplied API supports versioned sources {cb}. Assumption: fewer than 100 sources. Open question: retention. No rollout approved {ca}.',
        f'Review: the draft must distinguish a supplied contract from a deployed guarantee {cb}. A source-count assumption is not a benchmark {ca}. Dissent: postpone schema selection until retention is agreed. No independent model review was run.',
        f'Second isolated worker-authored review: retention remains unresolved and a metadata index does not itself verify the supplied API {ca} {cb}. No model was called for this local recipe.',
        f'# ADR: proposed SQLite metadata index\n## Constraints\nPreserve originals and avoid a new model runtime {ca}.\n## Assumptions\nThe sample mentions fewer than 100 selected sources; capacity is unmeasured {ca}.\n## Evidence\nThe supplied contract describes immutable revisions and exclusion of withdrawals; deployed behavior remains unverified {cb}.\n## Proposed decision\nUse a small app-owned SQLite metadata index, pending a human decision {ca}.\n## Open questions and dissent\nRetention remains undecided. The review recommends postponing schema selection until retention is agreed; that disagreement is retained {ca}. Jira/Confluence/GitHub verification and independent model review remain unavailable.\n## Design\nKeep originals separate. Pin revision identifiers in runs. Invalidate derived outputs on correction {cb}.\n## Diagram\n```mermaid\nflowchart LR\n  Sources --> Revisions\n  Revisions --> Proposals\n  Proposals --> Review\n  Review --> HumanDecisionPending\n```'
    ]
    for i,text in enumerate(texts):
        store.prompt(ar['id'])
        ar=store.complete_stage(ar['id'],{'index':i,'origin':'worker_authored_recipe_not_native_chat','result':{'text':text,'citations':refs,'proposals':[{'category':'decision','text':'SQLite remains proposed','citations':[refs[0]]}] if i==0 else []}})
    assert ar['status']=='human_decision_pending'
    for name,text in store.export(ar['id']).items():
        folder=output/'architecture';folder.mkdir(exist_ok=True);(folder/name).write_text(text)
    with zipfile.ZipFile(output/'architecture-review.zip','w') as z:
        for name,text in store.export(ar['id']).items():z.writestr(name,text)
    rr=store.start({'workflow':'research','sources':[c['id']],'principles':'Inspectable evidence beats uncited summary.'})
    ref={'id':c['id'],'version':1};cite=f"[S:{c['id']}@1]"
    research_texts=[f'Question: resume research with inspectable evidence. Alternatives A: cited snapshots; B: uncited summary {cite}.',
        f'The notes state an inspectability requirement {cite}. Connector coverage and actual access are unverified; no external sources were consulted.',
        f'Propose option A because selected snapshots preserve traceability. Option B lacks direct evidence links {cite}.',
        f'Review: the notes favor evidence inspectability, but do not measure retrieval quality. Dissent: summaries may still help as non-authoritative navigation {cite}.',
        f'# Research decision — proposed\nUse cited snapshots as primary context and optionally retain summaries as navigation {cite}.\n## Evidence\nThe requirement asks readers to inspect originals and corrections {cite}.\n## Assumptions\nUsers select permitted sources {cite}.\n## Open questions and dissent\nCoverage with unavailable connectors is unknown. The review retains summary navigation as an option {cite}. Human decision pending.']
    for i,text in enumerate(research_texts):
        rr=store.complete_stage(rr['id'],{'index':i,'origin':'worker_authored_recipe_not_native_chat','result':{'text':text,'citations':[ref]}})
    folder=output/'research';folder.mkdir(exist_ok=True)
    for name,text in store.export(rr['id']).items():(folder/name).write_text(text)
    # Correct one source, reopen the SQLite store, and demonstrate no resurrection.
    corrected=store.capture({'key':'sample:meeting','title':'Platform meeting — corrected','subject':'Platform','text':'Correction, 2026-10-28: SQLite is only an option. Retention is 7 days. No storage decision is approved.'})
    store=Store(output/'app-data')
    assert store.run(ar['id'])['stale']
    try:store.export(ar['id']);raise AssertionError('Stale export was accepted')
    except ValueError:pass
    assert all(p['state']=='superseded' for p in store.state()['proposals'] if p['run']==ar['id'])
    store.withdraw(a['id'])
    assert not any(x['id']==a['id'] for x in Store(output/'app-data').search(''))
    assert (originals/'meeting.txt').read_text()==MEETING
    result={'architecture_run':ar['id'],'research_run':rr['id'],'architecture_before_correction':'human_decision_pending',
        'architecture_after_correction':store.run(ar['id'])['status'],'research_status':store.run(rr['id'])['status'],
        'correction_revision':len(corrected['versions']),'withdrawn_source_in_search':False,'originals_unchanged':True,
        'native_chat_exercised':False,'independent_models_exercised':False,'external_connectors_exercised':False,
        'evidence_level':'worker-authored recipe; real local persistence and engine, no live host or connector proof',
        'note':'architecture-review.zip is a historical pre-correction export and must not be treated as current evidence'}
    (output/'receipt.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True)
    demonstrate(parser.parse_args().output)
