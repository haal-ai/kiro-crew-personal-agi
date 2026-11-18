"""Bounded logical transfer of this app's records; no native Knowledge access."""
import hashlib
import json
import re
from uuid import UUID, uuid4
from .store import now

FORMAT = 'personal-agi-knowledge'
MAX_BYTES = 10 * 1024 * 1024
MAX_RECORDS = 2000
IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}\Z')
HASH = re.compile(r'[0-9a-f]{64}\Z')
FIELDS = {
    'subject': 'id title purpose sources review_date reviewed_on review_history scope project created updated private',
    'source': 'id key title subject kind withdrawn updated versions',
    'run': 'id subject_id workflow sources outputs status stale created updated reviews decision decision_rationale decided invalidated',
    'proposal': 'id run text category citations state created updated decision_rationale superseded_reason evidence_coverage analysis_scope',
    'relation': 'id from to reason citations state created updated relation_type scope last_checked review_history evidence_coverage analysis_scope provenance',
    'relation-review': 'id relation_id action prior_state state at rationale citations',
    'source-withdrawal': 'id source_id version at reason',
    'source-equivalence': 'id source_id from_version to_version hash at classification reason lifecycle_restored verification',
    'source-observation': 'id source_id version at reason media_type verification',
    'maintenance-visibility': 'id kind item_id archived event_id',
    'maintenance-history': 'id item_id target kind action at undoes reason eligible protection usage evidence',
}
FIELDS = {k: set(v.split()) for k, v in FIELDS.items()}
REVISION = set('version hash captured url slug artifact_version source_timestamp native_id evidence_level media_type native_source_uri snapshot_available text'.split())
OUTPUT = set('stage text citations created origin requested_model actual_model review_lane review_context_hash model_provenance'.split())
MODEL_PROVENANCE = set('observed_model identity_label answer_timestamp assurance'.split())
RELATION_PROVENANCE = set('source_anchors origin_run verification'.split())
WORKFLOW = set('id name description stages independent_reviews updated'.split())
STAGE = set('kind instruction lane model'.split())
REVIEW = FIELDS['relation-review']
EVIDENCE = set('reason replacement_id verified_at verification expired duplicate_id comparison measurement'.split())
MEASUREMENT = set('window_start window_end uses source'.split())
COVERAGE = set('id version hash excerpt_start excerpt_end excerpt_hash total_characters'.split())
INDEX_STATUS = {'available': False, 'reason': 'no_public_app_owned_knowledge_store_capability'}


def canonical(value):
    try: return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')
    except (ValueError, TypeError, UnicodeError, RecursionError) as exc: raise ValueError('Invalid portable JSON') from exc


def digest(value): return hashlib.sha256(canonical(value)).hexdigest()


def plain_id(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value): raise ValueError('Invalid portable ID')
    return value


def ids(value, limit=200):
    if not isinstance(value, list) or len(value)>limit: raise ValueError('Expected bounded explicit IDs')
    for item in value: plain_id(item)
    if len(set(value)) != len(value): raise ValueError('Duplicate IDs')
    return value


def pick(value, fields): return {k: value[k] for k in fields if k in value}


def workflow(value):
    return {**pick(value, WORKFLOW-{'stages'}), 'stages': [pick(s, STAGE) for s in value.get('stages', [])]}


def projection(kind, value, snapshots=False):
    body = pick(value, FIELDS[kind])
    if kind == 'source':
        if value.get('kind') == 'memory_excerpt': raise ValueError('Memory-derived transfer is excluded')
        body['versions'] = []
        for revision in value['versions']:
            item = pick(revision, REVISION-{'text','snapshot_available'})
            available = snapshots and revision.get('snapshot_available', True)
            item['snapshot_available'] = bool(available)
            if available: item['text'] = revision['text']
            body['versions'].append(item)
    if kind == 'run':
        body['workflow'] = workflow(value['workflow'])
        for key in ('outputs', 'reviews'):
            body[key] = []
            for output in value.get(key, []):
                item=pick(output,OUTPUT)
                if 'model_provenance' in item: item['model_provenance']=pick(item['model_provenance'],MODEL_PROVENANCE)
                body[key].append(item)
    if kind == 'relation': body['review_history'] = [pick(e, REVIEW) for e in value.get('review_history', [])]
    if kind == 'relation' and 'provenance' in body: body['provenance']=pick(body['provenance'],RELATION_PROVENANCE)
    if 'evidence_coverage' in body: body['evidence_coverage']=[pick(c,COVERAGE) for c in body['evidence_coverage']]
    if kind == 'maintenance-history' and 'evidence' in body:
        body['evidence'] = pick(body['evidence'], EVIDENCE)
        if 'measurement' in body['evidence']: body['evidence']['measurement'] = pick(body['evidence']['measurement'], MEASUREMENT)
    return body


def strict_keys(value, fields):
    if not isinstance(value, dict) or set(value)-fields: raise ValueError('Unknown portable fields')


def safe_tree(value, depth=0):
    if depth>24: raise ValueError('Portable JSON nesting exceeds 24')
    if isinstance(value, dict):
        for k,v in value.items():
            if not isinstance(k,str) or len(k)>200: raise ValueError('Invalid JSON key')
            safe_tree(v,depth+1)
    elif isinstance(value,list):
        if len(value)>2000: raise ValueError('Portable list exceeds bound')
        for v in value: safe_tree(v,depth+1)
    elif isinstance(value,str):
        if len(value)>200000: raise ValueError('Portable string exceeds bound')
    elif value is not None and type(value) not in (int,float,bool): raise ValueError('Invalid JSON value')


def load_bundle(value):
    if isinstance(value,str):
        if len(value.encode('utf-8'))>MAX_BYTES: raise ValueError('Bundle exceeds 10 MiB')
        def pairs(items):
            result={}
            for k,v in items:
                if k in result: raise ValueError('Duplicate JSON key')
                result[k]=v
            return result
        try: value=json.loads(value, object_pairs_hook=pairs, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))
        except (json.JSONDecodeError,RecursionError) as exc: raise ValueError('Invalid portable JSON') from exc
    if len(canonical(value))>MAX_BYTES: raise ValueError('Bundle exceeds 10 MiB')
    safe_tree(value)
    strict_keys(value, {'format','version','collection_id','exported_at','disclosure','records','source_manifest','checksum'})
    if value.get('format')!=FORMAT or type(value.get('version')) is not int or value['version']!=1: raise ValueError('Unsupported bundle format/version')
    try:
        if str(UUID(value['collection_id'])) != value['collection_id']: raise ValueError()
    except (KeyError, ValueError, TypeError, AttributeError): raise ValueError('Invalid collection UUID')
    if value.get('checksum') != digest({k:v for k,v in value.items() if k!='checksum'}): raise ValueError('Bundle checksum mismatch')
    records=value.get('records'); sources=value.get('source_manifest')
    if not isinstance(records,list) or not isinstance(sources,list) or len(records)+len(sources)>MAX_RECORDS: raise ValueError('Bundle exceeds 2000 records')
    known={}
    for entry in records+sources:
        strict_keys(entry, {'kind','body','checksum'})
        kind=entry.get('kind'); body=entry.get('body')
        if kind not in FIELDS: raise ValueError('Unsupported portable record kind')
        if (entry in sources) != (kind=='source'): raise ValueError('Sources belong in source_manifest only')
        strict_keys(body,FIELDS[kind]); plain_id(body.get('id'))
        if entry.get('checksum')!=digest(body): raise ValueError('Record checksum mismatch')
        key=(kind,body['id'])
        if key in known: raise ValueError('Duplicate portable record')
        known[key]=body
    validate_graph(known)
    return value,known


def validate_graph(rows):
    source_keys=[r.get('key') for (k,id),r in rows.items() if k=='source']
    if any(not isinstance(k,str) or not k or len(k)>200 for k in source_keys) or len(set(source_keys))!=len(source_keys): raise ValueError('Invalid or duplicate source keys')
    def require(kind,id):
        plain_id(id)
        if (kind,id) not in rows: raise ValueError('Missing portable reference: '+kind)
        return rows[kind,id]
    def refs(items):
        if not isinstance(items,list) or len(items)>200: raise ValueError('Invalid citations')
        for ref in items:
            strict_keys(ref, {'id','version'})
            source=require('source',ref.get('id')); version=ref.get('version')
            if type(version) is not int or not 1<=version<=len(source['versions']): raise ValueError('Invalid source revision reference')
        return {(r['id'],r['version']) for r in items}
    def inline(text, allowed):
        if not isinstance(text,str): raise ValueError('Expected generated text')
        if any((m[1],int(m[2])) not in allowed for m in re.finditer(r'\[S:([^@\]]+)@(\d+)\]',text)): raise ValueError('Unselected inline citation')
    for (kind,id),body in rows.items():
        structured={'versions','workflow','sources','outputs','reviews','citations','review_history','evidence','evidence_coverage','provenance'}
        if any(isinstance(value,(dict,list)) for field,value in body.items() if field not in structured): raise ValueError('Expected scalar domain field')
        if 'evidence_coverage' in body:
            for covered in body['evidence_coverage']:
                strict_keys(covered,COVERAGE); refs([{'id':covered.get('id'),'version':covered.get('version')}])
                source=require('source',covered['id']); revision=source['versions'][covered['version']-1]
                if covered.get('hash')!=revision['hash']: raise ValueError('Coverage source hash mismatch')
                if revision['snapshot_available']:
                    start,end=covered.get('excerpt_start'),covered.get('excerpt_end')
                    if type(start) is not int or type(end) is not int or not 0<=start<=end<=len(revision['text']): raise ValueError('Invalid excerpt coverage')
                    if hashlib.sha256(revision['text'][start:end].encode()).hexdigest()!=covered.get('excerpt_hash'): raise ValueError('Excerpt hash mismatch')
        if kind=='source':
            if body.get('kind')=='memory_excerpt': raise ValueError('Memory-derived transfer is excluded')
            if any(not isinstance(body.get(k),str) for k in ('key','title','kind','subject','updated')) or type(body.get('withdrawn')) is not bool: raise ValueError('Invalid source manifest')
            versions=body.get('versions')
            if not isinstance(versions,list) or not versions: raise ValueError('Source revisions required')
            for i,v in enumerate(versions,1):
                strict_keys(v,REVISION)
                if any(isinstance(item,(dict,list)) for item in v.values()): raise ValueError('Expected scalar revision field')
                if type(v.get('version')) is not int or v['version']!=i or not isinstance(v.get('hash'),str) or not HASH.fullmatch(v['hash']): raise ValueError('Invalid source revision/hash')
                if type(v.get('snapshot_available')) is not bool: raise ValueError('Explicit snapshot availability required')
                if v['snapshot_available']:
                    if not isinstance(v.get('text'),str) or hashlib.sha256(v['text'].encode()).hexdigest()!=v['hash']: raise ValueError('Snapshot checksum mismatch')
                elif 'text' in v: raise ValueError('Unavailable snapshot cannot contain body')
        elif kind=='subject':
            if any(not isinstance(body.get(k),str) for k in ('title','purpose','created','updated')): raise ValueError('Subject title/purpose/timestamps required')
            for sid in ids(body.get('sources')): require('source',sid)
            if 'review_history' in body and (not isinstance(body['review_history'],list) or any(not isinstance(v,str) for v in body['review_history'])): raise ValueError('Invalid subject review history')
        elif kind=='run':
            if body.get('subject_id'): require('subject',body['subject_id'])
            permitted=refs(body.get('sources'))
            w=body.get('workflow'); strict_keys(w,WORKFLOW); plain_id(w.get('id'))
            if any(isinstance(v,(dict,list)) for k,v in w.items() if k!='stages'): raise ValueError('Invalid workflow metadata')
            if not isinstance(w.get('name'),str) or not isinstance(w.get('stages'),list): raise ValueError('Workflow definition required')
            for stage in w['stages']:
                strict_keys(stage,STAGE)
                if not isinstance(stage.get('kind'),str) or not isinstance(stage.get('instruction'),str): raise ValueError('Invalid workflow stage')
                if any(isinstance(v,(dict,list)) for v in stage.values()): raise ValueError('Invalid workflow field')
            for key in ('outputs','reviews'):
                if not isinstance(body.get(key),list): raise ValueError('Output list required')
                for output in body[key]:
                    strict_keys(output,OUTPUT); allowed=refs(output.get('citations'))
                    if any(isinstance(v,(dict,list)) for k,v in output.items() if k not in ('citations','model_provenance')): raise ValueError('Invalid output field')
                    if 'model_provenance' in output:
                        strict_keys(output['model_provenance'],MODEL_PROVENANCE)
                        if any(v is not None and (not isinstance(v,str) or len(v)>2000) for v in output['model_provenance'].values()): raise ValueError('Invalid historical model provenance')
                    if not allowed or not allowed<=permitted: raise ValueError('Output evidence outside pinned run')
                    inline(output.get('text'),allowed)
            if not isinstance(body.get('status'),str) or not isinstance(body.get('decision'),str) or type(body.get('stale')) is not bool: raise ValueError('Historical run status required')
            if not isinstance(body.get('created'),str) or not isinstance(body.get('updated'),str): raise ValueError('Historical run timestamps required')
        elif kind=='proposal':
            allowed=refs(body.get('citations'))
            permitted=refs(require('run',body['run'])['sources']) if body.get('run') else allowed
            if not allowed or not allowed<=permitted: raise ValueError('Proposal evidence outside run')
            inline(body.get('text'),allowed)
        elif kind=='relation':
            a=require('subject',body.get('from')); b=require('subject',body.get('to'))
            allowed=refs(body.get('citations'))
            if not allowed or any(s not in a['sources']+b['sources'] for s,v in allowed): raise ValueError('Relation evidence outside endpoints')
            if not isinstance(body.get('state'),str) or not isinstance(body.get('reason'),str): raise ValueError('Relation state/reason required')
            if 'provenance' in body:
                provenance=body['provenance']; strict_keys(provenance,RELATION_PROVENANCE)
                if 'source_anchors' in provenance and not refs(provenance['source_anchors'])<=allowed: raise ValueError('Historical anchors outside relation citations')
                if 'origin_run' in provenance and (not isinstance(provenance['origin_run'],str) or len(provenance['origin_run'])>150): raise ValueError('Invalid historical origin reference')
                if 'verification' in provenance and (not isinstance(provenance['verification'],str) or len(provenance['verification'])>2000): raise ValueError('Invalid historical verification')
            for event in body.get('review_history',[]):
                strict_keys(event,REVIEW)
                if event!=require('relation-review',event.get('id')) or event.get('relation_id')!=id: raise ValueError('Relation history mismatch')
        elif kind=='relation-review':
            require('relation',body.get('relation_id')); refs(body.get('citations'))
            if body.get('action') not in ('accept','dismiss','later'): raise ValueError('Invalid review action')
        elif kind.startswith('source-'):
            source=require('source',body.get('source_id'))
            if 'version' in body and (type(body['version']) is not int or not 1<=body['version']<=len(source['versions'])): raise ValueError('Invalid audit version')
            if kind=='source-equivalence' and not (type(body.get('from_version')) is int and type(body.get('to_version')) is int and 1<=body['from_version']<body['to_version']<=len(source['versions'])): raise ValueError('Invalid equivalence revisions')
            if kind=='source-equivalence':
                revisions=source['versions'][body['from_version']-1:body['to_version']]
                anchors=('url','slug','artifact_version','native_id','source_timestamp','native_source_uri')
                if source.get('kind')!='artifact' or not all(revisions[0].get(k) for k in ('url','slug','artifact_version','native_id','source_timestamp')) or any(v['hash']!=body.get('hash') or any(v.get(k)!=revisions[0].get(k) for k in anchors) for v in revisions): raise ValueError('Unsupported evidence equivalence')
        elif kind=='maintenance-visibility':
            if body.get('kind') not in ('subject','relation','run','proposal'): raise ValueError('Invalid archive kind')
            require(body.get('kind'),body.get('item_id'))
            if id != body['kind']+':'+body['item_id'] or type(body.get('archived')) is not bool: raise ValueError('Invalid visibility target')
            event=require('maintenance-history',body.get('event_id'))
            if event.get('target')!=id: raise ValueError('Visibility history mismatch')
            if body['archived'] != (event.get('action') in ('archive','tombstone')): raise ValueError('Visibility action mismatch')
        elif kind=='maintenance-history':
            target=body.get('target',''); parts=target.split(':',1)
            if len(parts)!=2: raise ValueError('Invalid history target')
            if parts[0] not in ('subject','relation','run','proposal'): raise ValueError('Invalid archive target kind')
            require(*parts)
            if body.get('action') not in ('archive','tombstone','restore'): raise ValueError('Invalid history action')
            if body.get('action')=='restore':
                prior=require('maintenance-history',body.get('undoes'))
                if prior.get('target')!=target or prior.get('action') not in ('archive','tombstone'): raise ValueError('Invalid Undo reference')
            if body.get('kind',parts[0])!=parts[0] or body.get('item_id',parts[1])!=parts[1]: raise ValueError('History target identity mismatch')
            if 'evidence' in body:
                strict_keys(body['evidence'],EVIDENCE)
                if 'measurement' in body['evidence']: strict_keys(body['evidence']['measurement'],MEASUREMENT)
                if any(isinstance(v,(dict,list)) for k,v in body['evidence'].items() if k!='measurement'): raise ValueError('Invalid archive evidence field')
                if any(isinstance(v,(dict,list)) for v in body['evidence'].get('measurement',{}).values()): raise ValueError('Invalid measurement field')
                for key in ('replacement_id','duplicate_id'):
                    if body['evidence'].get(key): require(parts[0],body['evidence'][key])


def unresolved_history(rows):
    """Origin locators are historical references, never authority or job requests."""
    return [{'kind':'relation','id':id,'field':'provenance.origin_run','reference':r['provenance']['origin_run'],
             'availability':'not_in_bundle','historical_only':True}
            for (kind,id),r in rows.items() if kind=='relation' and r.get('provenance',{}).get('origin_run')
            and ('run',r['provenance']['origin_run']) not in rows]


class PortableKnowledge:
    def __init__(self,store):
        self.store=store
        with store.db() as db:
            row=db.execute("SELECT body FROM settings WHERE id='knowledge-collection'").fetchone()
            if not row: db.execute("INSERT INTO settings VALUES('knowledge-collection',?)",(json.dumps({'version':1,'collection_id':str(uuid4())}),))

    def collection(self,db): return json.loads(db.execute("SELECT body FROM settings WHERE id='knowledge-collection'").fetchone()[0])['collection_id']

    def fingerprint(self,db):
        return digest({'records':[list(r) for r in db.execute('SELECT kind,id,body FROM records ORDER BY kind,id')],
                       'settings':[list(r) for r in db.execute('SELECT id,body FROM settings ORDER BY id')]})

    def export(self,data):
        strict_keys(data,{'subject_ids','include_captured_excerpts','snapshot_source_ids'})
        snapshots=data.get('include_captured_excerpts',False)
        if type(snapshots) is not bool: raise ValueError('Snapshot option must be boolean')
        snapshot_ids=ids(data.get('snapshot_source_ids',[]))
        if snapshots and not snapshot_ids: raise ValueError('Explicit snapshot_source_ids required for captured excerpts')
        if snapshot_ids and not snapshots: raise ValueError('Snapshot IDs require explicit captured-excerpt opt-in')
        with self.store.db() as db:
            allrows={(r['kind'],r['id']):json.loads(r['body']) for r in db.execute('SELECT kind,id,body FROM records')}
            selected=ids(data['subject_ids']) if 'subject_ids' in data else [id for k,id in allrows if k=='subject']
            if any(('subject',id) not in allrows for id in selected): raise ValueError('Unknown selected subject')
            memory={id for (k,id),r in allrows.items() if k=='source' and r.get('kind')=='memory_excerpt'}
            excluded=[id for id in selected if memory.intersection(allrows['subject',id]['sources'])]
            selected=[id for id in selected if id not in excluded]
            chosen={('subject',id) for id in selected}
            sourceids={s for id in selected for s in allrows['subject',id]['sources']}
            if 'subject_ids' not in data:
                sourceids.update(id for k,id in allrows if k=='source' and id not in memory)
            if not set(snapshot_ids)<=sourceids: raise ValueError('Snapshot selection must be non-Memory sources in exported closure')
            chosen.update(('source',id) for id in sourceids)
            for key,r in allrows.items():
                k,id=key
                selected_run=r.get('subject_id') in selected or 'subject_ids' not in data and not r.get('subject_id')
                if k=='run' and selected_run and r.get('sources') and all(c['id'] in sourceids for c in r['sources']): chosen.add(key)
                if k=='relation' and r.get('from') in selected and r.get('to') in selected: chosen.add(key)
            for key,r in allrows.items():
                k,id=key
                if k=='proposal' and (('run',r.get('run')) in chosen or not r.get('run') and r.get('citations') and all(c['id'] in sourceids for c in r['citations'])): chosen.add(key)
                if k=='relation-review' and ('relation',r.get('relation_id')) in chosen: chosen.add(key)
                if k in ('source-withdrawal','source-equivalence','source-observation') and r.get('source_id') in sourceids: chosen.add(key)
            # Include complete visibility/history chains only for selected targets.
            for key,r in allrows.items():
                k,id=key
                if k=='maintenance-visibility' and (r.get('kind'),r.get('item_id')) in chosen: chosen.add(key)
                if k=='maintenance-history' and tuple(r.get('target','').split(':',1)) in chosen: chosen.add(key)
            records=[]; sources=[]
            for k,id in sorted(chosen):
                body=projection(k,allrows[k,id],snapshots and id in snapshot_ids)
                item={'kind':k,'body':body,'checksum':digest(body)}
                (sources if k=='source' else records).append(item)
            bundle={'format':FORMAT,'version':1,'collection_id':self.collection(db),'exported_at':now(),
                    'disclosure':{'captured_excerpts_included':snapshots,'snapshot_source_ids':snapshot_ids,'memory_excluded':True,'excluded_memory_subjects':len(excluded),
                                  'external_originals_fetched':False,'runtime_and_prompts_excluded':True},
                    'records':records,'source_manifest':sources}
            bundle['checksum']=digest(bundle)
        _,rows=load_bundle(bundle)
        return {'collection_id':bundle['collection_id'],'bundle':bundle,'bundle_digest':digest(bundle),'disclosure':bundle['disclosure'],
                'unresolved_historical_references':unresolved_history(rows)}

    def _preview(self,db,bundle,rows):
        conflicts=[]; duplicates=[]; additions=[]; hydrate=[]
        existing={(r['kind'],r['id']):json.loads(r['body']) for r in db.execute('SELECT kind,id,body FROM records')}
        target=self.collection(db)
        nonempty=any(k not in ('workflow','portable-import') for k,id in existing)
        if target!=bundle['collection_id'] and nonempty: conflicts.append({'code':'collection_identity_conflict'})
        keys={r.get('key'):id for (k,id),r in existing.items() if k=='source'}
        for (kind,id),body in rows.items():
            key={'kind':kind,'id':id}; prior=existing.get((kind,id))
            if kind=='source' and body['key'] in keys and keys[body['key']]!=id: conflicts.append({**key,'code':'source_key_conflict'})
            if prior is None: additions.append(key); continue
            with_bodies=kind=='source' and any(v['snapshot_available'] for v in body['versions'])
            projected=projection(kind,prior,with_bodies)
            if projected==body: duplicates.append(key)
            elif kind=='source' and projection(kind,prior,False)==projection(kind,body,False) and all(not v.get('snapshot_available',True) or v==body['versions'][i] for i,v in enumerate(projected['versions'])):
                hydrate.append(key)
            else: conflicts.append({**key,'code':'record_content_conflict'})
        missing=[{'source_id':id,'version':v['version'],'hash':v['hash'],'url':v.get('url',''),'native_id':v.get('native_id'),
                  'availability':'not_checked'} for (k,id),r in rows.items() if k=='source' for v in r['versions']]
        snapshots=[{'source_id':id,'version':v['version'],'hash':v['hash']} for (k,id),r in rows.items() if k=='source' for v in r['versions'] if not v['snapshot_available']]
        return {'collection_id':target,'incoming_collection_id':bundle['collection_id'],'bundle_digest':digest(bundle),
                'target_fingerprint':self.fingerprint(db),'can_apply':not conflicts,'counts':{'records':len(rows),'new':len(additions),'hydrate':len(hydrate)},
                'duplicates':duplicates,'conflicts':conflicts,'missing_external_originals':missing,'missing_snapshots':snapshots,
                'unresolved_historical_references':unresolved_history(rows)},additions,hydrate

    def preview(self,data):
        strict_keys(data,{'bundle'})
        bundle,rows=load_bundle(data.get('bundle'))
        with self.store.db() as db: return self._preview(db,bundle,rows)[0]

    def apply(self,data):
        strict_keys(data,{'bundle','bundle_digest','target_fingerprint','confirm'})
        if data.get('confirm') is not True: raise ValueError('Explicit import confirmation required')
        bundle,rows=load_bundle(data.get('bundle')); sha=digest(bundle)
        if data.get('bundle_digest')!=sha: raise ValueError('Preview digest mismatch')
        with self.store.db() as db:
            receipt=db.execute("SELECT body FROM records WHERE kind='portable-import' AND id=?",(sha,)).fetchone()
            if receipt: return {**json.loads(receipt[0]),'applied':0,'idempotent':True}
            result,additions,hydrate=self._preview(db,bundle,rows)
            if data.get('target_fingerprint')!=result['target_fingerprint']: raise ValueError('Import preview stale; preview again')
            if not result['can_apply']: raise ValueError('Import conflicts; no records changed')
            for key in additions+hydrate:
                kind,id=key['kind'],key['id']; body=json.loads(json.dumps(rows[kind,id]))
                if kind=='source':
                    for revision in body['versions']:
                        if not revision['snapshot_available']: revision['text']=''
                if kind=='run': body.update(portable_import=True,principles='',activity=[],usage=None,cost=None,reviewer_models=[])
                self.store._put(db,kind,body)
            db.execute("UPDATE settings SET body=? WHERE id='knowledge-collection'",(json.dumps({'version':1,'collection_id':bundle['collection_id']}),))
            receipt={'id':sha,'import_id':sha,'collection_id':bundle['collection_id'],'applied':len(additions)+len(hydrate),
                     'duplicates':result['duplicates'],'missing_external_originals':result['missing_external_originals'],
                     'missing_snapshots':result['missing_snapshots'],'unresolved_historical_references':result['unresolved_historical_references'],
                     'at':now(),'historical_only':True}
            self.store._put(db,'portable-import',receipt)
            return receipt
