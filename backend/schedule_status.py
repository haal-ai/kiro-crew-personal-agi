"""Read-only native schedule evidence; desired times are never synthetic jobs."""
import json
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from .maintenance import Maintenance,MODES,ZONE

BLOCKER='Native app-owned scheduled callers cannot create/control sessions (app_owned_cron_caller); no proven authenticated scheduled entry to the cached runner with owned Stop/settlement.'

def schedule_status(store,ctx=None):
    budget=Maintenance(store).state()
    with store.db() as db:
        row=db.execute("SELECT body FROM settings WHERE id='maintenance-runner-schedules'").fetchone()
        bindings=json.loads(row[0]) if row else []
        scopes={mode:bool(db.execute('SELECT 1 FROM settings WHERE id=?',('maintenance-scope-'+mode,)).fetchone()) for mode in MODES}
        runs=store._list(db,'maintenance-runner')
    service=getattr(ctx,'cron',None)
    try:jobs={j.id:j for j in service.list_jobs()} if service else {};lookup='read' if service else 'cron_service_not_granted'
    except Exception:jobs={};lookup='native_job_lookup_unavailable'
    modes=[]
    for mode in MODES:
        binding=next((b for b in bindings if b.get('mode')==mode),None)
        job=jobs.get(binding.get('id')) if binding else None
        due=None
        if job:
            from kiro_crew.cron import compute_next_run_ts
            due=compute_next_run_ts(job)
        latest=sorted([r for r in runs if r.get('mode')==mode],key=lambda r:r.get('updated') or r.get('created',''),reverse=True)
        day=budget['days'][mode]
        modes.append({'mode':mode,'desired_local_start':budget['settings'][mode]['start'],'timezone':ZONE,
            'daily_budget_seconds':budget['settings'][mode]['budget_seconds'],
            'enabled_preference':budget['settings'][mode]['enabled'],'native_enabled':bool(job and job.enabled),
            'native_job_id':job.id if job else None,'native_lookup':lookup,'scope_configured':scopes[mode],
            'next_due_utc':datetime.fromtimestamp(due,timezone.utc).isoformat() if due is not None else None,
            'next_due_local':datetime.fromtimestamp(due,ZoneInfo(ZONE)).isoformat() if due is not None else None,
            'last_result':{k:latest[0].get(k) for k in ('id','status','updated','created','error','results')} if latest else None,
            'local_day':day['id'],'used_seconds':day['charged_seconds'],'remaining_seconds':day['remaining_seconds'],
            'active_reservations':[x['id'] for x in budget['active'] if x['mode']==mode]})
    return {'timezone':ZONE,'modes':modes,'activation_supported':False,'activation_blocker':BLOCKER,
        'requested_order':['dreaming','cleaning'],'jobs_created_by_status_read':False,
        'cost':'unknown; time budget is not a guaranteed currency/token cap',
        'dst':'Native timezone-aware cron semantics apply only after a real job exists. Current local-day leases prevent duplicate daily work across a repeated hour; no native due time is claimed without a registered job.'}
