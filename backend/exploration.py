"""Per-subject exploration ledger. Budgets fence new work; originals are never edited."""
import copy
from datetime import datetime, timezone
from .store import uid
from .maintenance import Maintenance

DEFAULTS={'max_sources':8,'max_steps':1,'max_seconds':180,'web':False,'track':False,'interval_days':7,'trigger':'source_change_or_review_date'}

class Exploration:
    def __init__(self,store,clock=None):
        self.store=store;self.clock=clock or (lambda:datetime.now(timezone.utc))

    def stamp(self):return self.clock().isoformat()

    def charge(self,r):
        if r.get('active_since'):
            r['elapsed_seconds']+=max(0,(self.clock()-datetime.fromisoformat(r['active_since'])).total_seconds())
            r['active_since']=self.stamp()
        if r['elapsed_seconds']>=r['limits']['max_seconds']:
            r.update(state='limit_reached',stop_reason='elapsed_time_limit',active_since=self.stamp() if r.get('pending_slot') else None)
        return r

    def config(self,db,subject_id,updates=None):
        self.store._get(db,'subject',subject_id)
        if updates is not None and set(updates)-set(DEFAULTS):raise ValueError('Unknown exploration setting')
        prior=next((s for s in self.store._list(db,'exploration-config') if s['id']==subject_id),None)
        value={**DEFAULTS,**(prior or {}),**(updates or {}),'id':subject_id}
        for key,maximum in [('max_sources',50),('max_steps',10),('max_seconds',1800),('interval_days',365)]:
            if type(value[key]) is not int or not 1<=value[key]<=maximum:raise ValueError('Invalid '+key)
        for key in ('web','track'):
            if type(value[key]) is not bool:raise ValueError(key+' must be boolean')
        if value['trigger'] not in ('source_change_or_review_date','interval'):raise ValueError('Invalid review trigger')
        value.update(schedule_active=False,schedule_reason='No proven authenticated native subject scheduler entry; manual refresh available',cost_estimate=None,hard_spend_cap=False,
                     step_definition='Native chat launch, not provider-internal LLM/tool turns; no strict provider-call/token/EUR cap')
        if updates is not None:self.store._put(db,'exploration-config',value)
        return value

    def action(self,data):
        op=data.get('operation','view');subject_id=data['subject_id']
        mode=data.get('mode','explore')
        if mode not in ('explore','cleaning'):raise ValueError('Unknown exploration mode')
        with self.store.db() as db:
            config=self.config(db,subject_id,data.get('settings') if op=='configure' else None)
            runs=[r for r in self.store._list(db,'exploration-run') if r['subject_id']==subject_id and r.get('mode','explore')==mode]
            runs.sort(key=lambda r:r['created'],reverse=True)
            if op in ('view','configure'):
                for r in runs:
                    self.charge(r);self.store._put(db,'exploration-run',r)
                return {'config':config,'runs':runs}
            if op=='start':
                if any(r.get('pending_slot') or r['state']=='running' for r in runs):raise ValueError('Stop/inspect the existing run before a new run; reopening cannot reset its budget')
                r={'id':uid(),'subject_id':subject_id,'mode':mode,'created':self.stamp(),'limits':copy.deepcopy(config),
                   'state':'running','active_since':self.stamp(),'elapsed_seconds':0,'steps_used':0,'sources':[],
                   'operations':{},'events':[],'diff':[],'stop_reason':None,'pending_slot':None,'cost_actual':None}
            else:
                r=self.store._get(db,'exploration-run',data['id'])
                if r['subject_id']!=subject_id or r.get('mode','explore')!=mode:raise ValueError('Wrong subject/mode')
                self.charge(r)
                if op=='checkpoint':pass
                elif op=='resume':
                    if r.get('pending_slot'):raise ValueError('Inspect/settle existing native conversation first; no duplicate launch')
                    if r['elapsed_seconds']>=r['limits']['max_seconds'] or r['steps_used']>=r['limits']['max_steps']:raise ValueError('Run budget exhausted; resume cannot reset it')
                    r.update(state='running',active_since=self.stamp(),stop_reason=None)
                elif op=='observe':
                    if r['state']!='running':raise ValueError('Run is paused or limited')
                    refs=data.get('references',[])
                    combined={x['key']:x for x in r['sources']}
                    for x in refs:
                        if x.get('status') not in ('present','missing','inaccessible','error','unknown'):raise ValueError('Explicit access observation required')
                        combined[x['key']]={k:x.get(k) for k in ('key','source_id','version','url','fingerprint','linked_change','status','scope','checked_at')}
                    if len(combined)>r['limits']['max_sources']:raise ValueError('Source cap reached before reading additional sources')
                    baseline=next((old for old in runs if old['id']!=r['id'] and old['sources']),None)
                    old={x['key']:x for x in baseline['sources']} if baseline else {}
                    r['sources']=list(combined.values());r['diff']=[]
                    for x in r['sources']:
                        p=old.get(x['key']);kind='new_anchor' if not p else 'unchanged_anchor' if x['fingerprint'] and x['fingerprint']==p.get('fingerprint') else 'changed_anchor' if x['fingerprint'] and p.get('fingerprint') else 'unknown_revision'
                        if x['status']!='present':kind=x['status']
                        elif x.get('linked_change')=='changed':kind='changed_anchor'
                        r['diff'].append({'key':x['key'],'change':kind,'prior':p,'current':x,'truth_verified':False})
                elif op=='reserve':
                    token=str(data.get('operation_id',''))
                    if not token or len(token)>100:raise ValueError('Stable bounded operation id required')
                    if token in r['operations']:return {'run':r,'dispatch':False,'slot':r['operations'][token]}
                    if r['state']!='running' or r.get('pending_slot'):raise ValueError('Run paused, limited or native work unresolved')
                    if r['steps_used']>=r['limits']['max_steps']:raise ValueError('Native stage cap reached')
                    slot='personal-hub-explore-'+r['id']+'-'+str(r['steps_used']);r['steps_used']+=1
                    r['operations'][token]=slot;r['pending_slot']=slot
                    r['events'].append({'at':self.stamp(),'action':'reserved_before_launch','slot':slot,'operation_id':token})
                    self.store._put(db,'exploration-run',r)
                    return {'run':r,'dispatch':True,'slot':slot}
                elif op=='settle':
                    if data.get('slot')!=r.get('pending_slot'):raise ValueError('Wrong native conversation')
                    # UI reads actual native slot first; timeout never means stopped.
                    if data.get('native_idle') is not True:raise ValueError('Native work not confirmed idle')
                    stopped=r.get('stop_reason') in ('elapsed_time_limit','explicit_user_stop','user_stop')
                    r.update(pending_slot=None,state='paused' if stopped else 'review_pending',active_since=None,stop_reason=r.get('stop_reason') or 'human_review_pending',
                             proposal=str(data.get('proposal',''))[:40000])
                    if data.get('error'):r.update(state='error',stop_reason='native_error: '+str(data['error'])[:1000])
                elif op=='stop':
                    r.update(state='paused' if not r.get('pending_slot') else 'native_stop_pending',active_since=r.get('active_since') if r.get('pending_slot') else None,
                             stop_reason=str(data.get('reason','user_stop'))[:1000])
                else:raise ValueError('Unknown exploration operation')
            r['events'].append({'at':self.stamp(),'action':op,'reason':r.get('stop_reason')})
            self.store._put(db,'exploration-run',r)
            return {'run':r}

    def edge(self,data):
        # Native source kinds are impossible archive targets through this action.
        reason=str(data.get('reason','')).strip()
        with self.store.db() as db:
            relation=self.store._get(db,'relation',data['id'])
            if data['subject_id'] not in (relation['from'],relation['to']):raise ValueError('Link belongs to another subject')
        if data.get('undo'):return Maintenance(self.store).restore('relation',data['id'])
        if not reason:raise ValueError('Record why this app-owned link should be removed')
        with self.store.db() as db:
            relation=self.store._get(db,'relation',data['id'])
            if data['subject_id'] not in (relation['from'],relation['to']):raise ValueError('Link belongs to another subject')
            key='relation:'+relation['id']
            event={'id':uid(),'target':key,'action':'archive','at':self.stamp(),'reason':reason,
                   'explicit_human_action':True,'evidence':relation.get('citations',[]),'scope':'app-owned relationship only'}
            self.store._put(db,'maintenance-history',event)
            return self.store._put(db,'maintenance-visibility',{'id':key,'kind':'relation','item_id':relation['id'],'archived':True,'event_id':event['id']})
