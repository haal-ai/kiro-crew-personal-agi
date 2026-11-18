"""Durable reservations and reversible metadata overlays; no dispatch or native writes."""
import copy
import json
import math
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from .store import uid

MODES = ('dreaming', 'cleaning')
ZONE = 'Europe/Paris'
OWNED = ('subject', 'relation', 'run', 'proposal')


class Maintenance:
    def __init__(self, store, clock=None):
        self.store = store
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _now(self):
        value = self.clock()
        if value.tzinfo is None: raise ValueError('Clock must be timezone aware')
        return value.astimezone(timezone.utc)

    def _settings(self, db, *, persist=True):
        row = db.execute("SELECT body FROM settings WHERE id='maintenance-config'").fetchone()
        if row: return json.loads(row[0])
        value = {'zone': ZONE, 'dreaming': {'enabled': True, 'budget_seconds': 1800, 'start': '02:00'},
                 'cleaning': {'enabled': True, 'budget_seconds': 1800, 'start': '02:30'}}
        if persist: db.execute("INSERT INTO settings VALUES('maintenance-config',?)", (json.dumps(value),))
        return value

    def settings(self, data=None):
        with (self.store.read() if data is None else self.store.db()) as db:
            value = self._settings(db, persist=data is not None)
            if data is not None:
                if set(data) - set(MODES): raise ValueError('Only mode settings may change; calendar zone is fixed')
                for mode, updates in data.items():
                    if set(updates) - {'enabled', 'budget_seconds', 'start'}: raise ValueError('Unknown setting')
                    new = {**value[mode], **updates}
                    if type(new['enabled']) is not bool: raise ValueError('enabled must be boolean')
                    if type(new['budget_seconds']) is not int or not 0 <= new['budget_seconds'] <= 86400:
                        raise ValueError('Budget must be 0–86400 seconds')
                    parsed = time.fromisoformat(new['start'])
                    if parsed.tzinfo or len(new['start']) != 5: raise ValueError('Use HH:MM')
                    value[mode] = new
                db.execute("UPDATE settings SET body=? WHERE id='maintenance-config'", (json.dumps(value),))
            return value

    def _day(self, db, mode, instant):
        if mode not in MODES: raise ValueError('Unknown mode')
        key = mode + ':' + instant.astimezone(ZoneInfo(ZONE)).date().isoformat()
        rows = db.execute("SELECT body FROM records WHERE kind='maintenance-day' AND id=?", (key,)).fetchone()
        return json.loads(rows[0]) if rows else {'id': key, 'mode': mode, 'charged_seconds': 0, 'steps': 0, 'scheduled_run': None}

    def state(self):
        with self.store.read() as db:
            config = self._settings(db, persist=False)
            days = {m: self._day(db, m, self._now()) for m in MODES}
            for mode, day in days.items():
                day['remaining_seconds'] = max(0, config[mode]['budget_seconds'] - day['charged_seconds'])
            return {'settings': config, 'days': days,
                    'active': [r for r in self.store._list(db, 'maintenance-lease') if r['state'] == 'active']}

    def claim(self, mode, request_id, slot, seconds=60, scheduled=False, run_id=None):
        return self._claim(mode,request_id,slot,seconds,scheduled,run_id,max_step=60)

    def claim_brain(self, request_id, slot, seconds=120):
        """Small semantic passes need startup time; retain the same daily ledger.

        Long syntheses (lifecycle histories) may reserve up to four minutes per step."""
        if request_id!=slot or not isinstance(slot,str) or not slot.startswith('personal-hub-brain-'):
            raise ValueError('The exact Brain-owned request and slot are required')
        if type(seconds) is not int or not 120<=seconds<=240:raise ValueError('A Brain step reserves 120–240 seconds')
        return self._claim('dreaming',request_id,slot,seconds,False,None,max_step=240,min_seconds=seconds)

    def claim_initialization(self, request_id, slot, initialization_id):
        """Reserve one bounded pass against the exact durable one-time bank."""
        from .initialization import KIND, TERMINAL
        if request_id!=slot or not isinstance(slot,str) or not slot.startswith('personal-hub-brain-'):
            raise ValueError('The exact Brain-owned request and slot are required')
        if not isinstance(initialization_id,str) or not initialization_id:raise ValueError('An existing initialization ID is required')
        with self.store.db() as db:
            run=self.store._get(db,KIND,initialization_id)
            if run.get('ledger_id')!='initialization:'+initialization_id:raise ValueError('Initialization ledger identity does not match')
            ledger=self.store._get(db,'maintenance-day',run['ledger_id'])
            if ledger.get('mode')!='initialization' or ledger.get('initialization_id')!=initialization_id or ledger.get('budget_seconds')!=run.get('budget_seconds'):
                raise ValueError('Initialization ledger does not match its run')
            leases=self.store._list(db,'maintenance-lease')
            prior=next((row for row in leases if row['id']==request_id),None)
            if prior:
                if prior.get('mode')!='initialization' or prior.get('slot')!=slot or prior.get('initialization_id')!=initialization_id:raise ValueError('Request ID already bound')
                return {**prior,'dispatch':False,'reason':'already_claimed'}
            if run.get('status') in TERMINAL or run.get('status') not in ('collecting','running'):
                return {'dispatch':False,'reason':'initialization_not_running'}
            if any(row.get('state')=='active' for row in leases):return {'dispatch':False,'reason':'reconcile_active_slot'}
            remaining=max(0,ledger['budget_seconds']-ledger['charged_seconds'])
            # Explicit user-requested completion mode keeps accumulated charges,
            # but does not treat the old time estimate as an overall cap.
            if run.get('completion_driven'):remaining=120
            if not remaining:return {'dispatch':False,'reason':'exhausted','remaining_seconds':0}
            if remaining<120:return {'dispatch':False,'reason':'minimum_allowance','remaining_seconds':remaining,'minimum_seconds':120}
            if ledger['steps']>=600:return {'dispatch':False,'reason':'initialization_step_cap'}
            at=self._now();reserved=min(120,remaining)
            ledger['charged_seconds']+=reserved;ledger['steps']+=1
            lease={'id':request_id,'mode':'initialization','slot':slot,'initialization_id':initialization_id,'day_id':ledger['id'],
                   'state':'active','started':at.isoformat(),'reserved_seconds':reserved,'deadline':(at+timedelta(seconds=reserved)).isoformat(),
                   'remaining_seconds':remaining-reserved,'run_id':initialization_id}
            self.store._put(db,'maintenance-day',ledger);self.store._put(db,'maintenance-lease',lease)
            return {**lease,'dispatch':True}

    def _claim(self, mode, request_id, slot, seconds, scheduled, run_id, *, max_step, min_seconds=1):
        """Reserve BEFORE dispatch. Only dispatch=True authorizes one launch attempt.

        Ambiguous launch failures retain the lease. A retry never authorizes dispatch.
        Expiry never releases a lease: confirm native cancellation via finish first.
        """
        if not isinstance(request_id, str) or not request_id or not isinstance(slot, str) or not slot.startswith('personal-hub-'):
            raise ValueError('Explicit request ID and app-owned slot required')
        if type(seconds) is not int or not 1 <= seconds <= max_step: raise ValueError('Step reservation must be 1–'+str(max_step)+' seconds')
        with self.store.db() as db:
            now = self._now(); config = self._settings(db)
            day = self._day(db, mode, now)
            leases = self.store._list(db, 'maintenance-lease')
            prior = next((r for r in leases if r['id'] == request_id), None)
            if prior:
                if prior['mode'] != mode or prior['slot'] != slot: raise ValueError('Request ID already bound')
                return {**prior, 'dispatch': False, 'reason': 'already_claimed'}
            if not config[mode]['enabled']: return {'dispatch': False, 'reason': 'disabled'}
            if any(r['state'] == 'active' for r in leases): return {'dispatch': False, 'reason': 'reconcile_active_slot'}
            if scheduled:
                if not run_id: raise ValueError('Scheduled steps require a stable daily run ID')
                if day['scheduled_run'] and day['scheduled_run'] != run_id:
                    return {'dispatch': False, 'reason': 'scheduled_day_already_claimed'}
                if now.astimezone(ZoneInfo(ZONE)).strftime('%H:%M') < config[mode]['start']:
                    return {'dispatch': False, 'reason': 'before_start'}
            remaining = max(0, config[mode]['budget_seconds'] - day['charged_seconds'])
            if not remaining: return {'dispatch': False, 'reason': 'exhausted', 'remaining_seconds': 0}
            if remaining < min_seconds:return {'dispatch':False,'reason':'minimum_allowance','remaining_seconds':remaining,'minimum_seconds':min_seconds}
            if day['steps'] >= 120: return {'dispatch': False, 'reason': 'daily_step_cap'}
            local = now.astimezone(ZoneInfo(ZONE))
            midnight = datetime.combine(local.date() + timedelta(days=1), time(), ZoneInfo(ZONE)).astimezone(timezone.utc)
            reserved = min(seconds, remaining, max(0, math.floor((midnight - now).total_seconds())))
            if not reserved: return {'dispatch': False, 'reason': 'day_boundary'}
            if reserved < min_seconds:return {'dispatch':False,'reason':'minimum_allowance','remaining_seconds':reserved,'minimum_seconds':min_seconds}
            day['charged_seconds'] += reserved; day['steps'] += 1
            if scheduled: day['scheduled_run'] = run_id
            lease = {'id': request_id, 'mode': mode, 'slot': slot, 'day_id': day['id'],
                     'state': 'active', 'started': now.isoformat(), 'reserved_seconds': reserved,
                     'deadline': (now + timedelta(seconds=reserved)).isoformat(),
                     'remaining_seconds': remaining - reserved, 'run_id': run_id}
            self.store._put(db, 'maintenance-day', day)
            self.store._put(db, 'maintenance-lease', lease)
            return {**lease, 'dispatch': True}

    def finish(self, request_id, *, confirmed_stopped=False, outcome='paused', measured_seconds=None, stopped_at=None, awake_seconds=None):
        """Cancellation/completion acknowledgement. Never call merely because timeout fired."""
        if not confirmed_stopped: raise ValueError('Confirm native slot is stopped before releasing')
        if outcome not in ('paused', 'stopped', 'completed', 'failed'): raise ValueError('Unknown outcome')
        with self.store.db() as db:
            lease = self.store._get(db, 'maintenance-lease', request_id)
            if lease['state'] != 'active': return lease
            end = self._now()
            if stopped_at is not None:
                # Internal runner evidence only: never expose this value as a
                # caller-supplied route argument. Native reconciliation validates
                # exact slot/turn/prompt and terminal host event before passing it.
                end = datetime.fromisoformat(stopped_at)
                if end.tzinfo is None or not datetime.fromisoformat(lease['started']) <= end <= self._now():
                    raise ValueError('Verified stop timestamp outside reservation lifetime')
            elapsed = max(0, (end - datetime.fromisoformat(lease['started'])).total_seconds())
            wall_elapsed = elapsed
            if measured_seconds is not None:
                if not isinstance(measured_seconds, (int, float)) or not math.isfinite(measured_seconds) or measured_seconds < 0:
                    raise ValueError('Invalid measured duration')
                elapsed = max(elapsed, measured_seconds)
            if awake_seconds is not None:
                # Internal Brain runner measurement only; never forward a route
                # argument here. A deadline/timeout alone still cannot settle.
                if (lease.get('slot') != request_id or not request_id.startswith('personal-hub-brain-')
                        or lease.get('mode') not in ('dreaming','initialization')
                        or type(awake_seconds) not in (int,float) or not math.isfinite(awake_seconds) or awake_seconds < 0):
                    raise ValueError('An exact Brain reservation and finite awake duration are required')
                elapsed = awake_seconds
            # Backwards clock jumps cannot refund a reservation.
            if awake_seconds is None and self._now() < datetime.fromisoformat(lease['started']): elapsed = lease['reserved_seconds']
            charged = math.ceil(elapsed)
            day = self.store._get(db, 'maintenance-day', lease['day_id'])
            day['charged_seconds'] += charged - lease['reserved_seconds']
            lease.update(state=outcome, stopped=end.isoformat(), reconciled_at=self._now().isoformat(), charged_seconds=charged,
                         overrun_seconds=max(0, charged - lease['reserved_seconds']))
            if awake_seconds is not None:
                lease.update(accounting_basis='awake_elapsed',awake_seconds=awake_seconds,wall_seconds=wall_elapsed)
            self.store._put(db, 'maintenance-day', day)
            return self.store._put(db, 'maintenance-lease', lease)

    def reconcile_finish(self, request_id, receipt):
        """Internal verified native evidence; never accept receipt JSON from routes."""
        end = datetime.fromisoformat(receipt['stopped_at'])
        boundary = (receipt.get('source'), receipt.get('settlement_source'))
        retired = boundary == ('native_owned_slot_close', 'awaited_host_close')
        if (receipt.get('confirmed') is not True or not receipt.get('event_id')
                or (receipt.get('source') != 'native_stop_event' and boundary != ('native_wrapper_settlement', 'observed_native_task') and not retired)):
            raise ValueError('Verified native Stop receipt required')
        with self.store.db() as db:
            lease = self.store._get(db, 'maintenance-lease', request_id)
            start = datetime.fromisoformat(lease['started'])
            if end.tzinfo is None or not start <= end <= self._now(): raise ValueError('Stop evidence outside lease lifetime')
            charged = math.ceil((end - start).total_seconds())
            before = lease.get('charged_seconds', lease['reserved_seconds'])
            if retired:
                if receipt.get('historical_end_unknown') is not True or receipt.get('accounting_basis') != 'existing_reservation_retained':
                    raise ValueError('Explicit retirement must preserve its existing charge')
                charged = before
            if lease.get('stop_event_id') == receipt['event_id']: return lease
            day = self.store._get(db, 'maintenance-day', lease['day_id'])
            day['charged_seconds'] += charged - before
            event = {'id': uid(), 'request_id': request_id, 'event_id': receipt['event_id'],
                     'prior_state': lease['state'], 'previous_charge': before, 'verified_charge': charged,
                     'at': self._now().isoformat(), 'evidence': receipt}
            self.store._put(db, 'maintenance-reconciliation', event)
            lease.update(state='stopped', stopped=end.isoformat(), charged_seconds=charged,
                         stop_event_id=receipt['event_id'], reconciliation_id=event['id'],
                         overrun_seconds=max(0, charged - lease['reserved_seconds']))
            if retired:
                lease.update(historical_end_unknown=True, accounting_basis='existing_reservation_retained')
            self.store._put(db, 'maintenance-day', day)
            return self.store._put(db, 'maintenance-lease', lease)

    def dreaming_plan(self, subject_ids, *, web=False):
        ids = list(dict.fromkeys(subject_ids))
        if not 1 <= len(ids) <= 5: raise ValueError('Select 1–5 subjects')
        with self.store.db() as db:
            subjects = [self.store._get(db, 'subject', i) for i in ids]
            sources = list(dict.fromkeys(s for item in subjects for s in item['sources']))
            if len(sources) > 20: raise ValueError('Select subjects with at most 20 sources total')
            return {'subjects': ids, 'sources': sources, 'max_steps': 20, 'max_step_seconds': 60,
                    'steps': ['refresh stale evidence', 'consolidate with citations',
                              'propose evidence-backed subject links', 'identify conflicts and gaps'] +
                             (['plan optional authorized web verification; no implicit retrieval'] if web else []),
                    'web_requested': bool(web), 'dispatch': False, 'approval': 'proposals only'}

    def _protected(self, db, kind, item):
        if kind == 'run' and item.get('decision') == 'approved' and not item.get('stale'):
            return 'active adopted understanding'
        if item.get('adopted') or item.get('state') in ('adopted', 'approved', 'accepted'):
            return 'active adopted understanding'
        # Be conservative: any live explicit reference protects the target.
        for other_kind in OWNED:
            for other in self.store._list(db, other_kind):
                if other_kind == kind and other['id'] == item['id']: continue
                if other.get('stale') or other.get('state') in ('superseded', 'archived'): continue
                refs = other.get('citations', []) + other.get('sources', [])
                if any((r.get('id') if isinstance(r, dict) else r) == item['id'] for r in refs):
                    return 'live citation/reference'
                if kind == 'subject' and (other.get('subject_id') == item['id'] or item['id'] in (other.get('from'), other.get('to'))):
                    return 'live subject reference'
        return None

    def _candidate(self, db, kind, id, evidence):
        if kind not in OWNED: raise ValueError('Only app-owned subject/relation/derived metadata may be archived')
        item = self.store._get(db, kind, id)
        protected = self._protected(db, kind, item)
        reason = evidence.get('reason', 'unknown_usage')
        supported = False
        if reason == 'superseded' and item.get('state') == 'superseded' and evidence.get('replacement_id'):
            replacement = self.store._get(db, kind, evidence['replacement_id'])
            supported = replacement['id'] != id
        elif reason == 'expired_status':
            supported = bool(evidence.get('verified_at') and evidence.get('verification') and evidence.get('expired') is True)
        elif reason == 'duplicate_unreferenced':
            supported = bool(evidence.get('duplicate_id') and evidence['duplicate_id'] != id and evidence.get('comparison'))
            if supported: self.store._get(db, kind, evidence['duplicate_id'])
        elif reason == 'measured_low_use':
            measurement = evidence.get('measurement', {})
            supported = bool(measurement.get('window_start') and measurement.get('window_end') and
                             type(measurement.get('uses')) is int and 0 <= measurement['uses'] <= 1 and measurement.get('source'))
        return {'kind': kind, 'id': id, 'reason': reason, 'evidence': copy.deepcopy(evidence),
                'eligible': bool(supported and not protected), 'protection': protected,
                'usage': 'measured' if reason == 'measured_low_use' and supported else 'unknown'}

    def candidate(self, kind, id, evidence=None):
        with self.store.db() as db: return self._candidate(db, kind, id, evidence or {})

    def archive(self, kind, id, evidence, *, action='archive'):
        if action not in ('archive', 'tombstone'): raise ValueError('Unknown archive action')
        with self.store.db() as db:
            candidate = self._candidate(db, kind, id, evidence)
            if not candidate['eligible']: raise ValueError('Protected or insufficient cleanup evidence')
            key = kind + ':' + id
            event = {**candidate, 'id': uid(), 'item_id': id, 'target': key,
                     'action': action, 'at': self._now().isoformat()}
            self.store._put(db, 'maintenance-history', event)
            return self.store._put(db, 'maintenance-visibility',
                                   {'id': key, 'kind': kind, 'item_id': id, 'archived': True, 'event_id': event['id']})

    def restore(self, kind, id):
        if kind not in OWNED: raise ValueError('Unknown owned kind')
        with self.store.db() as db:
            item = self.store._get(db, 'maintenance-visibility', kind + ':' + id)
            if not item['archived']: return item
            event = {'id': uid(), 'target': item['id'], 'action': 'restore', 'undoes': item['event_id'], 'at': self._now().isoformat()}
            self.store._put(db, 'maintenance-history', event)
            item.update(archived=False, event_id=event['id'])
            return self.store._put(db, 'maintenance-visibility', item)

    def discovery(self, include_archived=True):
        with self.store.db() as db:
            overlays = {v['id']: v for v in self.store._list(db, 'maintenance-visibility')}
            return {'items': [{'kind': k, 'record': r, 'archived': overlays.get(k + ':' + r['id'], {}).get('archived', False)}
                              for k in OWNED for r in self.store._list(db, k)
                              if include_archived or not overlays.get(k + ':' + r['id'], {}).get('archived')],
                    'history': self.store._list(db, 'maintenance-history')}
