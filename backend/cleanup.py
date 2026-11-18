"""Evidence-based local cleanup; app-owned visibility only, never native deletion."""
import hashlib
import json
from datetime import datetime
from .exploration import Exploration
from .maintenance import Maintenance
from .store import uid

KINDS=('run','proposal','relation')
def fingerprint(record):return hashlib.sha256(json.dumps(record,sort_keys=True,default=str).encode()).hexdigest()
def duplicate_key(kind,r):
    if kind=='run':value=[r.get('workflow',{}).get('id'),r.get('outputs',[{}])[-1].get('text') if r.get('outputs') else None,r.get('sources')]
    elif kind=='relation':value=[r.get('from'),r.get('to'),r.get('relation_type','related'),r.get('reason'),r.get('citations')]
    else:value=[r.get('category'),r.get('text'),r.get('citations')]
    return hashlib.sha256(json.dumps([kind,value],sort_keys=True).encode()).hexdigest()

class Cleanup:
    def __init__(self,store,clock=None):self.store=store;self.budget=Exploration(store,clock);self.maintenance=Maintenance(store,clock)
    def current_citations(self,db,refs):
        if not refs:return False
        for ref in refs:
            source=self.store._get(db,'source',ref['id'])
            if source['withdrawn'] or ref['version']!=len(source['versions']):return False
            observations=[x for r in sorted(self.store._list(db,'exploration-run'),key=lambda r:r['created']) for x in r.get('sources',[]) if x.get('source_id')==ref['id']]
            if observations and (observations[-1].get('status') in ('missing','inaccessible','error') or observations[-1].get('linked_change')=='changed'):return False
        return True

    def classify(self,db,kind,item,evidence,duplicate=None):
        protection=self.maintenance._protected(db,kind,item)
        if item.get('status') in ('running','starting','human_decision_pending') and kind=='run':protection='active or human-review-pending output'
        semantic='reference_potentially_useful';reason='insufficient_evidence';eligible=False;details={}
        superseded=item.get('state')=='superseded' or item.get('decision')=='superseded'
        replacement_id=evidence.get('replacement_id') or item.get('replacement_id') or item.get('superseded_by')
        if superseded:
            semantic='conclusion_superseded';reason='superseded_without_linked_replacement'
            if replacement_id:
                replacement=self.store._get(db,kind,replacement_id)
                if replacement_id!=item['id'] and replacement.get('state')!='superseded' and replacement.get('decision')!='superseded':
                    reason='superseded';eligible=True;details={'replacement_id':replacement_id,'replacement_kind':kind,'review_reason':evidence.get('review_reason') or item.get('superseded_reason') or item.get('decision_rationale')}
        elif evidence.get('reason')=='expired_status':
            semantic='temporary_status';reason='expired_status_evidence_incomplete'
            temporary=item.get('category') in ('status','project_status','action') or item.get('record_type')=='temporary_status'
            if not temporary:semantic='reference_potentially_useful';reason='not_temporary_status'
            checked=evidence.get('verified_at');refs=evidence.get('citations',[])
            if checked:
                check=datetime.fromisoformat(checked)
                dated=check.tzinfo is not None and check<=self.budget.clock()
            else:dated=False
            if temporary and dated and evidence.get('expired') is True and evidence.get('verification') and self.current_citations(db,refs):
                reason='expired_status';eligible=True;details={k:evidence[k] for k in ('verified_at','verification','citations','expired')}
                # A formerly confirmed temporary status may expire. Other live
                # citations and explicitly adopted understanding remain protected.
                protection=self.maintenance._protected(db,kind,{**item,'state':'expired'})
        elif duplicate:
            reason='duplicate_unreferenced';eligible=True;details={'duplicate_id':duplicate['id'],'comparison':'Exact same derived text/type and source anchors within this bounded scan','content_fingerprint':duplicate_key(kind,item)}
        # No age-based or zero-use inference. A missing meter stays unknown.
        return {'key':kind+':'+item['id'],'kind':kind,'id':item['id'],'title':item.get('title') or item.get('text','')[:160] or item.get('workflow',{}).get('name') or item.get('reason','')[:160],
                'classification':semantic,'reason':reason,'evidence':details,'eligible':bool(eligible and not protection),
                'protection':protection,'usage':'usage unknown','fingerprint':fingerprint(item),'scope':'app-owned visibility only'}

    def action(self,data):
        op=data.get('operation','view');subject_id=data['subject_id']
        if op in ('view','configure','start','resume','stop'):
            value=self.budget.action({**data,'mode':'cleaning'})
            if op=='view':
                with self.store.db() as db:
                    overlays={x['id']:x for x in self.store._list(db,'maintenance-visibility')}
                for run in value['runs']:
                    for candidate in run.get('cleanup_candidates',[]):candidate['archived']=overlays.get(candidate['key'],{}).get('archived',False)
            return value
        if op=='restore':return {'restored':self.maintenance.restore(data['kind'],data['item_id'])} if data['kind'] in ('subject',*KINDS) else self.refuse()
        if op=='archived':
            q=str(data.get('query','')).casefold()
            value=self.maintenance.discovery(True)
            return {'items':[x for x in value['items'] if x['archived'] and (not q or q in json.dumps(x,ensure_ascii=False).casefold())],'history':value['history']}
        with self.store.db() as db:
            r=self.store._get(db,'exploration-run',data['id'])
            if r['subject_id']!=subject_id or r.get('mode')!='cleaning':raise ValueError('Wrong cleanup scope')
            self.budget.charge(r)
            if op=='scan':
                if r['state']!='running' or r['steps_used']>=r['limits']['max_steps']:raise ValueError('Cleaning paused or step budget exhausted')
                room=r['limits']['max_sources']-len(r['sources'])
                if room<=0:raise ValueError('Cleaning inspection budget exhausted; resume does not reset it')
                subject=self.store._get(db,'subject',subject_id)
                # Only app metadata in the explicit subject/source scope. SQL LIMIT
                # bounds loaded records; native files/stores are not inspected.
                cursor=int(r.get('cleanup_cursor',0));limit=min(5,room)
                rows=db.execute("""SELECT kind,body FROM records WHERE kind IN ('run','proposal','relation') AND
                    (json_extract(body,'$.subject_id')=? OR json_extract(body,'$.from')=? OR json_extract(body,'$.to')=? OR
                     EXISTS(SELECT 1 FROM json_each(records.body,'$.citations') AS c JOIN json_each(?) AS s ON json_extract(c.value,'$.id')=s.value) OR
                     EXISTS(SELECT 1 FROM json_each(records.body,'$.sources') AS c JOIN json_each(?) AS s ON json_extract(c.value,'$.id')=s.value))
                    ORDER BY kind,id LIMIT ? OFFSET ?""",(subject_id,subject_id,subject_id,json.dumps(subject['sources']),json.dumps(subject['sources']),limit,cursor)).fetchall()
                r['steps_used']+=1;r.setdefault('cleanup_candidates',[]);r.setdefault('cleanup_seen',{})
                for kind,body in rows:
                    if self.budget.charge(r)['state']!='running':break
                    item=json.loads(body);key=kind+':'+item['id'];r['cleanup_cursor']=r.get('cleanup_cursor',0)+1
                    r['sources'].append({'key':key,'fingerprint':fingerprint(item),'status':'present','scope':'app-owned metadata'})
                    overlay=next((x for x in self.store._list(db,'maintenance-visibility') if x['id']==key),None)
                    if overlay and overlay['archived']:continue
                    evidence=next((x for x in self.store._list(db,'cleanup-evidence') if x['id']==key),{})
                    digest=duplicate_key(kind,item);duplicate=r['cleanup_seen'].get(digest)
                    r['cleanup_candidates'].append(self.classify(db,kind,item,evidence,duplicate))
                    r['cleanup_seen'].setdefault(digest,{'id':item['id'],'kind':kind})
                if r['state']=='running':
                    exhausted=len(r['sources'])>=r['limits']['max_sources'] or r['steps_used']>=r['limits']['max_steps']
                    r.update(state='limit_reached' if exhausted else 'completed' if len(rows)<limit else 'paused',active_since=None,
                             stop_reason='inspection_or_step_limit' if exhausted else 'scoped_scan_complete' if len(rows)<limit else 'preview_ready_exact_selection_required')
                r['events'].append({'at':self.budget.stamp(),'action':'cleaning_scan','records_inspected':len(r['sources']),'model_calls':0})
            elif op=='evidence':
                key=data['candidate'];candidate=next((c for c in r.get('cleanup_candidates',[]) if c['key']==key),None)
                if not candidate:raise ValueError('Select an exact previewed candidate')
                evidence=data.get('evidence',{})
                if evidence.get('reason') not in ('superseded','expired_status'):raise ValueError('Only explicit replacement or dated status evidence accepted')
                item=self.store._get(db,candidate['kind'],candidate['id'])
                updated=self.classify(db,candidate['kind'],item,evidence)
                self.store._put(db,'cleanup-evidence',{'id':key,**evidence,'recorded':self.budget.stamp(),'attestation':'explicit user review; not independent truth certification'})
                r['cleanup_candidates']=[updated if c['key']==key else c for c in r['cleanup_candidates']]
                r['events'].append({'at':self.budget.stamp(),'action':'review_evidence','candidate':key,'evidence':evidence})
            elif op=='archive':
                selected=list(dict.fromkeys(data.get('selected',[])))
                if not selected:raise ValueError('Review and select exact candidates first')
                checked=[]
                for key in selected:
                    c=next((c for c in r.get('cleanup_candidates',[]) if c['key']==key),None)
                    if not c or not c['eligible']:raise ValueError('Unreviewed or ineligible candidate')
                    if any(x['id']==key and x['archived'] for x in self.store._list(db,'maintenance-visibility')):raise ValueError('Already archived; Restore before another archive action')
                    item=self.store._get(db,c['kind'],c['id'])
                    duplicate=None
                    if c['reason']=='duplicate_unreferenced':
                        peer=self.store._get(db,c['kind'],c['evidence']['duplicate_id'])
                        if duplicate_key(c['kind'],peer)!=duplicate_key(c['kind'],item):raise ValueError('Duplicate comparison changed; preview again')
                        duplicate={'id':peer['id']}
                    fresh=self.classify(db,c['kind'],item,{'reason':c['reason'],**c['evidence']},duplicate)
                    if fingerprint(item)!=c['fingerprint'] or not fresh['eligible']:raise ValueError('Candidate/evidence changed or is now cited/adopted; preview again')
                    checked.append(c)
                for c in checked:
                    event={'id':uid(),'target':c['key'],'action':'archive','at':self.budget.stamp(),'reason':c['reason'],'classification':c['classification'],'evidence':c['evidence'],'scope':c['scope'],'plan_id':r['id']}
                    self.store._put(db,'maintenance-history',event)
                    self.store._put(db,'maintenance-visibility',{'id':c['key'],'kind':c['kind'],'item_id':c['id'],'archived':True,'event_id':event['id']})
                r['events'].append({'at':self.budget.stamp(),'action':'archive_exact_selection','selected':selected})
            else:raise ValueError('Unknown cleanup operation')
            self.store._put(db,'exploration-run',r)
            return {'run':r}
    def refuse(self):raise ValueError('Native sources are not cleanup targets')
