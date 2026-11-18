"""Audited allowance repair from OS sleep evidence, never a native-stop oracle.

Only already settled, exactly bound Brain turns qualify. This module does not
cancel work, clear fences, reset banks, change limits, or infer provider billing.
There is deliberately no HTTP route for accepting caller-supplied evidence.
"""
import hashlib
import json
import math
import re
import subprocess
import sys
from datetime import datetime, timezone

LINE = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4})\s+(Sleep|Wake|DarkWake)\s+(.+)$')


def power_events(text):
    events = []
    for line in text.splitlines():
        match = LINE.match(line)
        if not match:continue
        stamp,event,detail = match.groups()
        prefix = {'Sleep':'Entering Sleep state','Wake':'Wake from','DarkWake':'DarkWake from'}[event]
        if not detail.startswith(prefix):continue
        events.append({'time':datetime.strptime(stamp,'%Y-%m-%d %H:%M:%S %z').isoformat(),'event':event})
    return events


def collect_power_events():
    if sys.platform != 'darwin':raise ValueError('Automatic sleep evidence collection requires macOS')
    result = subprocess.run(['/usr/bin/pmset','-g','log'],capture_output=True,text=True,timeout=30,check=True)
    if len(result.stdout)>40_000_000:raise ValueError('Power history exceeds the bounded repair input')
    return power_events(result.stdout)


def sleep_intervals(events):
    if not isinstance(events,list) or len(events)>200000:raise ValueError('Invalid power evidence')
    intervals=[];pending=None;last=None
    for event in events:
        stamp=datetime.fromisoformat(event['time'])
        if stamp.tzinfo is None or event['event'] not in ('Sleep','Wake','DarkWake'):
            raise ValueError('Timezone-aware OS sleep/wake evidence required')
        stamp=stamp.astimezone(timezone.utc)
        if last is not None and stamp<=last:raise ValueError('Power evidence must be strictly chronological')
        last=stamp
        if event['event']=='Sleep':
            # Repeated Sleep without a real Wake is ambiguous. Do not join it
            # to an earlier sleep and accidentally grant excess credit.
            pending=stamp
        elif pending is not None:
            intervals.append((pending,stamp));pending=None
    return intervals


def repair_sleep_accounting(store, events, *, apply=False):
    intervals=sleep_intervals(events)
    digest=hashlib.sha256(json.dumps(events,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    result={'source':'macOS pmset sleep/wake events','evidence_sha256':digest,'applied':bool(apply),'corrections':[], 'credited_seconds':0}
    with (store.db() if apply else store.read()) as db:
        turns={row['id']:row for row in store._list(db,'brain-turn')}
        for lease in store._list(db,'maintenance-lease'):
            ident=lease['id'];turn=turns.get(ident,{})
            if (lease.get('state') not in ('stopped','completed','failed','paused')
                    or lease.get('mode') not in ('initialization','dreaming')
                    or lease.get('slot')!=ident or not ident.startswith('personal-hub-brain-')
                    or lease.get('accounting_basis')=='awake_elapsed' or lease.get('sleep_correction_id')
                    or turn.get('status')!='settled' or turn.get('slot')!=ident or turn.get('claim_id')!=ident
                    or turn.get('dispatch_possible') is not True):continue
            fields=('id','mode','slot','started','deadline','reserved_seconds','day_id','run_id','initialization_id')
            if any(turn.get('claim',{}).get(field)!=lease.get(field) for field in fields):continue
            if hashlib.sha256(turn.get('prompt','').encode()).hexdigest()!=turn.get('prompt_sha256'):continue
            try:
                start=datetime.fromisoformat(lease['started']);end=datetime.fromisoformat(lease['stopped'])
                settled=datetime.fromisoformat(turn['settled_at'])
                if any(t.tzinfo is None for t in (start,end,settled)) or not start<=end<=settled:continue
                prior=lease['charged_seconds']
                if type(prior) is not int or prior<0:continue
                # Never deduct from an already discounted charge or an awake
                # measurement merely because matching OS events also exist.
                if prior<math.floor((end-start).total_seconds()):continue
            except (KeyError,TypeError,ValueError):continue
            spans=[(max(start,a),min(end,b)) for a,b in intervals if max(start,a)<min(end,b)]
            credit=min(prior,math.floor(sum((b-a).total_seconds() for a,b in spans)))
            if not credit:continue
            day=store._get(db,'maintenance-day',lease['day_id'])
            if day.get('mode')!=lease['mode'] or day.get('charged_seconds',0)<credit:continue
            if lease['mode']=='initialization':
                run=store._get(db,'brain-initialization',lease.get('initialization_id'))
                if (run.get('ledger_id')!=lease['day_id'] or lease['day_id']!='initialization:'+run['id']
                        or day.get('initialization_id')!=run['id'] or day.get('budget_seconds')!=run.get('budget_seconds')):continue
            event={'id':'sleep:'+ident,'request_id':ident,'day_id':lease['day_id'],
                   'previous_charge':prior,'credited_seconds':credit,'corrected_charge':prior-credit,
                   'at':datetime.now(timezone.utc).isoformat(),'evidence_sha256':digest,
                   'source':result['source'],'intervals':[[a.isoformat(),b.isoformat()] for a,b in spans],
                   'settled_turn_sha256':turn['prompt_sha256']}
            result['corrections'].append(event);result['credited_seconds']+=credit
            if apply:
                day['charged_seconds']-=credit
                lease.update(charged_seconds=prior-credit,sleep_correction_id=event['id'],
                             overrun_seconds=max(0,prior-credit-lease['reserved_seconds']))
                store._put(db,'maintenance-day',day)
                store._put(db,'maintenance-lease',lease)
                store._put(db,'maintenance-time-correction',event)
    return result
