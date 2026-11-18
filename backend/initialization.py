"""Durable one-time initialization allowance, separate from daily maintenance.

The ledger deliberately survives calendar boundaries, Stop, and process restarts.
Only explicit completion/cancellation permits a new allowance; resume never resets it.
"""
import hashlib
import json
from datetime import datetime, timezone

KIND='brain-initialization'
TERMINAL=frozenset(('completed','cancelled'))
STATUSES=frozenset(('collecting','running','paused','failed','interrupted','budget_paused','completed','cancelled'))


class Initialization:
    def __init__(self,store,clock=None):
        self.store=store
        self.clock=clock or (lambda:datetime.now(timezone.utc))

    def _now(self):
        value=self.clock()
        if value.tzinfo is None:raise ValueError('Initialization clock must be timezone aware')
        return value.astimezone(timezone.utc).isoformat()

    def _view(self,db,run):
        value=dict(run)
        ledger=self.store._get(db,'maintenance-day',run['ledger_id'])
        value.update(charged_seconds=ledger['charged_seconds'],remaining_seconds=max(0,ledger['budget_seconds']-ledger['charged_seconds']),steps=ledger['steps'])
        value['active_inference']=any(lease.get('state')=='active' and lease.get('initialization_id')==run['id'] for lease in self.store._list(db,'maintenance-lease'))
        return value

    def start(self,operation_id,budget_seconds=7200):
        if not isinstance(operation_id,str) or not operation_id.strip() or len(operation_id)>200 or any(ord(c)<32 for c in operation_id):raise ValueError('A stable initialization operation ID is required')
        if type(budget_seconds) is not int or not 120<=budget_seconds<=14400:raise ValueError('Initialization allowance must be 120–14400 seconds')
        ident='init_'+hashlib.sha256(operation_id.encode()).hexdigest()[:24]
        with self.store.db() as db:
            rows=self.store._list(db,KIND)
            prior=next((row for row in rows if row['id']==ident),None)
            if prior:
                if prior['operation_id']!=operation_id or prior['budget_seconds']!=budget_seconds:raise ValueError('Initialization operation is already bound to another allowance')
                return self._view(db,prior)
            if any(row.get('status') not in TERMINAL for row in rows):raise ValueError('Resume or finish the existing initialization before starting another')
            at=self._now();ledger_id='initialization:'+ident
            ledger={'id':ledger_id,'mode':'initialization','initialization_id':ident,'budget_seconds':budget_seconds,'charged_seconds':0,'steps':0,'scheduled_run':None}
            run={'id':ident,'operation_id':operation_id,'ledger_id':ledger_id,'budget_seconds':budget_seconds,'status':'collecting','created':at,'updated':at,'phase':'Collecting selected sources','collection_complete':False,'capture_complete':False,'stage':'collecting','cursor':{},'capture_scope':{},'local_sources':{},'progress':{},'coverage':{},'summary':'','error':None}
            self.store._put(db,'maintenance-day',ledger);self.store._put(db,KIND,run)
            return self._view(db,run)

    def get(self,ident):
        with self.store.read() as db:return self._view(db,self.store._get(db,KIND,ident))

    def state(self):
        with self.store.read() as db:
            runs=[self._view(db,row) for row in self.store._list(db,KIND)]
            return {'active':next((row for row in runs if row.get('status') not in TERMINAL),None),'runs':runs[:20]}

    def update(self,ident,**patch):
        allowed={'status','phase','collection_complete','progress','coverage','summary','error','capture_complete','pending_items','analyzed_items','started','finished','source_manifest','capture_cursor','cursor','source_progress','stage','capture_coverage','capture_updated_at','counts','analyzed','total','pending','gaps','capture_scope','local_sources','completion_driven'}
        if set(patch)-allowed:raise ValueError('Unknown initialization update')
        if 'status' in patch and patch['status'] not in STATUSES:raise ValueError('Unknown initialization state')
        if any(key in patch and type(patch[key]) is not bool for key in ('collection_complete','capture_complete','completion_driven')):raise ValueError('Collection state must be boolean')
        if any(key in patch and (type(patch[key]) is not int or patch[key]<0) for key in ('pending_items','analyzed_items','analyzed','total','pending')):raise ValueError('Initialization counts must be nonnegative integers')
        if len(json.dumps(patch,ensure_ascii=False,allow_nan=False))>1_000_000:raise ValueError('Initialization progress is too large')
        with self.store.db() as db:
            run=self.store._get(db,KIND,ident)
            if run['status'] in TERMINAL and patch.get('status',run['status'])!=run['status']:raise ValueError('A finished initialization cannot be restarted')
            if patch.get('status')=='completed' and patch.get('capture_complete',run.get('capture_complete')) is not True:raise ValueError('Complete the initial source sweep before finishing initialization')
            if patch.get('status') in TERMINAL and any(lease.get('state')=='active' and lease.get('initialization_id')==ident for lease in self.store._list(db,'maintenance-lease')):raise ValueError('Confirm the initialization inference stopped before finishing')
            run.update(patch,updated=self._now());self.store._put(db,KIND,run)
            return self._view(db,run)

    def resume(self,ident):
        with self.store.db() as db:
            run=self.store._get(db,KIND,ident)
            if run['status'] in TERMINAL:raise ValueError('A finished initialization cannot be restarted')
            if any(lease.get('state')=='active' for lease in self.store._list(db,'maintenance-lease')):raise ValueError('Recover active native work before resuming initialization')
            ledger=self.store._get(db,'maintenance-day',run['ledger_id'])
            if not run.get('completion_driven') and ledger['budget_seconds']-ledger['charged_seconds']<120:raise ValueError('Initialization allowance is used; its progress was retained')
            run.update(status='running' if run.get('capture_complete') else 'collecting',error=None,updated=self._now());self.store._put(db,KIND,run)
            return self._view(db,run)

    def pause(self,ident,reason='',status='paused'):
        if status not in ('paused','failed','interrupted','budget_paused'):raise ValueError('Choose a paused initialization state')
        return self.update(ident,status=status,error=str(reason)[:2000] or None,phase=str(reason)[:500] or 'Initialization paused')

    def complete(self,ident,summary=''):
        if not self.get(ident).get('capture_complete'):raise ValueError('Complete the initial source sweep before finishing initialization')
        return self.update(ident,status='completed',phase='Initialization complete',summary=str(summary)[:12000],error=None,finished=self._now())

    def cancel(self,ident):
        return self.update(ident,status='cancelled',phase='Initialization stopped',finished=self._now())
