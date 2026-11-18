"""Checkpointed initialization orchestration over already-authorized app sources."""
import asyncio
import json
from datetime import datetime,timedelta,timezone
from .initialization import Initialization,TERMINAL
from .store import now

ACTIVE=('collecting','running')
ROUTINE_STOP_WAIT=90  # seconds to let a routine cycle settle before building resumes


def knowledge_stats(store):
    with store.read() as db:
        config_row=db.execute("SELECT body FROM settings WHERE id='brain-config'").fetchone()
        config=json.loads(config_row[0]) if config_row else {}
        if config.get('economical'):
            from .brain import Brain
            from .knowledge_quality import eligible
            brain=Brain(store)
            readable=[i for i in store._list(db,'brain-item') if i.get('status')!='archived' and brain._source_allowed(i,brain._config(db)) and body_text(i).strip()]
            considered=[i for i in readable if eligible(i)]
            total=len(considered);analyzed=sum(i.get('fingerprint')==i.get('analyzed_fingerprint') for i in considered)
            clusters=store._list(db,'brain-cluster');links=store._list(db,'brain-link')
            return {'total':total,'analyzed':analyzed,'pending':total-analyzed,'captured_total':len(readable),
                    'context_or_repair':len(readable)-total,
                    'clusters':sum(c.get('status')!='archived' for c in clusters),
                    'links':sum(l.get('status','active')=='active' for l in links)}
        row=db.execute("""SELECT count(*),coalesce(sum(json_extract(body,'$.fingerprint')=json_extract(body,'$.analyzed_fingerprint')),0)
          FROM records WHERE kind='brain-item' AND json_extract(body,'$.status')!='archived'
          AND length(trim(coalesce(json_extract(body,'$.versions[#-1].text'),''),char(9)||char(10)||char(13)||' '))>0""").fetchone()
        clusters=db.execute("SELECT count(*) FROM records WHERE kind='brain-cluster' AND coalesce(json_extract(body,'$.status'),'active')!='archived'").fetchone()[0]
        links=db.execute("SELECT count(*) FROM records WHERE kind='brain-link' AND coalesce(json_extract(body,'$.status'),'active')='active'").fetchone()[0]
    total,analyzed=map(int,row)
    return {'total':total,'analyzed':analyzed,'pending':total-analyzed,'clusters':clusters,'links':links}


def body_text(item):
    from .knowledge_quality import body
    return body(item)


def selected_scope(config):
    return {key:config.get(key,True if key!='folders' else []) for key in ('artifacts','sessions','memories','folders')}


def capture_lease(store,ident,owner,*,claim=False,release=False):
    if not isinstance(owner,str) or not 1<=len(owner)<=200 or any(ord(c)<32 for c in owner):raise ValueError('A source collection window identity is required')
    instant=datetime.now(timezone.utc)
    with store.db() as db:
        run=store._get(db,'brain-initialization',ident)
        if run['status'] not in ACTIVE or run.get('capture_complete'):raise ValueError('This initialization is not collecting sources')
        row=db.execute("SELECT body FROM settings WHERE id='brain-initialization-capture-lease'").fetchone();lease=json.loads(row[0]) if row else {}
        valid=(lease.get('id')==ident and lease.get('owner')==owner and lease.get('until','')>instant.isoformat())
        if release:
            if valid:db.execute("DELETE FROM settings WHERE id='brain-initialization-capture-lease'")
            return {'acquired':False}
        if claim:
            held=lease.get('id')==ident and lease.get('until','')>instant.isoformat()
            if held and lease.get('owner')!=owner:return {'acquired':False,'capture_until':lease['until']}
            lease={'id':ident,'owner':owner,'until':(instant+timedelta(seconds=180)).isoformat()}
            db.execute("INSERT OR REPLACE INTO settings VALUES('brain-initialization-capture-lease',?)",(json.dumps(lease),))
            return {'acquired':True,'capture_until':lease['until']}
        if not valid:raise ValueError('Another window owns source collection, or its collection lease expired')
        return {'acquired':True,'capture_until':lease['until']}


def validate_progress(data,prior):
    cursor=data.get('cursor',{})
    progress=data.get('source_progress',{})
    coverage=data.get('coverage',[])
    if not isinstance(cursor,dict) or not isinstance(progress,dict) or not isinstance(coverage,list) or len(coverage)>100:raise ValueError('Invalid source collection progress')
    if len(json.dumps({'cursor':cursor,'source_progress':progress,'coverage':coverage},ensure_ascii=False,allow_nan=False))>900000:raise ValueError('Source collection progress is too large')
    checkpoint=cursor.get('checkpoint',0)
    if type(checkpoint) is not int or checkpoint<prior.get('cursor',{}).get('checkpoint',0):raise ValueError('A newer source collection checkpoint is already saved')
    if any((not isinstance(v,str) or len(v)>200 or any(ord(c)<32 for c in v)) if key=='stage' else (type(v) is not int or not 0<=v<=100000000) for key,v in progress.items()):raise ValueError('Source collection counts must be bounded nonnegative integers')
    # The cursor is inert UI metadata. It is never used as a backend path, URL or identity.
    return cursor,progress,coverage


class InitializationController:
    def __init__(self,runner):
        self.runner=runner;self.store=runner.store;self.bank=Initialization(self.store)

    async def current(self):
        state=await self.runner.io(self.bank.state)
        return state['active'] or next(iter(state['runs']),None)

    async def status(self):
        run=await self.current();stats=await self.runner.io(knowledge_stats,self.store)
        if run:run={**run,**stats,'worker_active':bool(self.runner.initialization_id==run['id'] and self.runner.task and not self.runner.task.done())}
        return {'initialization':run,'stats':stats}

    async def action(self,data):
        r=self.runner;action=data.get('action','status')
        if action=='status':return await r.brief_status()
        async with r.start_lock:
            if action in ('start','resume'):
                if r.fenced:raise ValueError('Check interrupted work before resuming initialization')
                if r.task and not r.task.done():
                    current=await self.current()
                    if current and r.initialization_id==current['id']:return {'initialization':current}
                    if r.initialization_id is not None:
                        raise ValueError('Wait for the current cycle to finish, or stop it first')
                    # A routine refresh/daily-care cycle is running. Building has
                    # priority: stop it through its normal settled stop path and
                    # wait (bounded) before continuing the build.
                    await r.stop()
                    await asyncio.wait({r.task},timeout=ROUTINE_STOP_WAIT)
                    if not r.task.done():
                        raise ValueError('Daily care is finishing its current step. Press Continue building again in a minute.')
                    if r.fenced:raise ValueError('Check interrupted work before resuming initialization')
                config=await r.io(r.brain.configuration)
                if action=='start':
                    budget=data.get('budget_seconds',14400)
                    if budget not in (7200,14400):raise ValueError('Choose a two- or four-hour initialization allowance')
                    run=await r.io(self.bank.start,data.get('operation_id'),budget)
                    if run['status'] in TERMINAL:return {'initialization':run}
                    if run.get('capture_scope') and run['status'] not in ACTIVE:run=await r.io(self.bank.resume,run['id'])
                else:
                    if 'until_complete' in data:
                        if type(data['until_complete']) is not bool:raise ValueError('Completion mode must be boolean')
                        await r.io(self.bank.update,data.get('id'),completion_driven=data['until_complete'])
                    run=await r.io(self.bank.resume,data.get('id'))
                scope=selected_scope(config)
                if run.get('capture_scope') and run['capture_scope']!=scope:
                    run=await r.io(self.bank.update,run['id'],cursor={},source_progress={},capture_complete=False,local_sources={},capture_coverage=[])
                run=await r.io(self.bank.update,run['id'],capture_scope=scope,status='running' if run.get('capture_complete') else 'collecting',error=None)
                r.stop_event=asyncio.Event();r.initialization_id=run['id']
                await r.runtime(status='running',phase='Building initial knowledge',error=None,initialization_id=run['id'],next_run=None,continuation_after=None)
                r.task=asyncio.create_task(self.run(run['id']))
                return {'initialization':run}
            ident=data.get('id');run=await r.io(self.bank.get,ident)
            if action=='stop':
                if r.initialization_id==ident and r.task and not r.task.done():
                    r.stop_event.set();await r.runtime(status='stopping',phase='Stopping initialization safely')
                else:run=await r.io(self.bank.pause,ident,'Initialization paused by you')
                return {'initialization':run}
            if action=='capture_claim':
                lease=await r.io(capture_lease,self.store,ident,data.get('capture_owner'),claim=True)
                return {**lease,'initialization':run}
            if action not in ('capture_progress','capture_complete'):raise ValueError('Unknown initialization action')
            await r.io(capture_lease,self.store,ident,data.get('capture_owner'))
            cursor,progress,coverage=validate_progress(data,run)
            if selected_scope(await r.io(r.brain.configuration))!=run.get('capture_scope'):
                r.stop_event.set();await r.io(self.bank.pause,ident,'Source choices changed; resume to collect the selected scope again')
                raise ValueError('Source choices changed during initial collection')
            if action=='capture_complete' and cursor.get('phase')!='done':raise ValueError('Finish the source sweep before completing collection')
            run=await r.io(self.bank.update,ident,cursor=cursor,source_progress=progress,capture_updated_at=now(),capture_coverage=coverage or run.get('capture_coverage',[]))
            if action=='capture_complete':
                await r.io(capture_lease,self.store,ident,data.get('capture_owner'),release=True)
                run=await r.io(self.bank.update,ident,capture_complete=True,status='running',stage='analyzing')
            return {'initialization':run}

    async def refresh_local(self,ident,*,one_page=False):
        """Advance saved local intake; one page lets AI work between source reads.

        Every I/O operation is awaited before the next begins. Stop therefore
        leaves no detached reader, and resume continues the recorded sweep.
        """
        r=self.runner;run=await r.io(self.bank.get,ident)
        local=run.get('local_sources',{})
        if local.get('done'):return True
        if r.stop_event.is_set():raise asyncio.CancelledError()
        from .brain_legacy import refresh_repositories
        if not local.get('imported_existing'):
            await r.io(r.brain.import_existing)
            local['imported_existing']=True
            await r.io(self.bank.update,ident,local_sources=local)
        attempted=local.get('repository_attempted',0)
        read_repository=False
        if not local.get('repository_done'):
            for step in range(1 if one_page else 12500):
                if r.stop_event.is_set():raise asyncio.CancelledError()
                await r.runtime(status='running',phase='Collecting selected documentation')
                result=await r.io(refresh_repositories,self.store,max_files=8)
                read_repository=True
                for start in range(0,len(result['items']),500):await r.io(r.brain.capture,{'items':result['items'][start:start+500]})
                await r.io(r.brain.capture,{'items':[],'coverage':result.get('coverage',[])})
                overall=next((c for c in result.get('coverage',[]) if c.get('source')=='Selected repository refresh'),{})
                attempted+=overall.get('attempted',0);target=overall.get('eligible',0)
                local.update(repository_attempted=attempted,repository_target=target,
                             repository_done=not target or not overall.get('attempted') or attempted>=target)
                await r.io(self.bank.update,ident,local_sources=local)
                if local['repository_done']:break
            else:
                if not one_page:raise ValueError('Selected documentation exceeded the bounded initial sweep')
            if not local['repository_done']:return False
        completed=set(local.get('folders_done',[]))
        config=await r.io(r.brain.configuration);roots=set(config.get('folders',[]))
        # A documentation page and a folder page occupy separate loop steps.
        if one_page and read_repository and not roots<=completed:return False
        for step in range(1 if one_page else 1000):
            if r.stop_event.is_set():raise asyncio.CancelledError()
            if roots<=completed:break
            await r.runtime(status='running',phase='Collecting selected folders')
            result=await r.io(r.brain.scan_folders,max_files=40)
            for c in result.get('coverage',[]):
                if c.get('source')=='folder' and (not c.get('remaining') or c.get('status')=='unavailable'):completed.add(c.get('path'))
            local['folders_done']=sorted(completed);await r.io(self.bank.update,ident,local_sources=local)
            if roots<=completed:break
        else:
            if not one_page:raise ValueError('Selected folders exceeded the bounded initial sweep')
        if not roots<=completed:return False
        local['done']=True;await r.io(self.bank.update,ident,local_sources=local)
        return True

    async def run(self,ident):
        r=self.runner
        try:
            while not r.stop_event.is_set():
                local_done=await self.refresh_local(ident,one_page=True)
                run=await r.io(self.bank.get,ident);stats=await r.io(knowledge_stats,self.store)
                config=await r.io(r.brain.configuration)
                if config.get('economical') and not run.get('progress',{}).get('catalogue_ready'):
                    from .knowledge_quality import KnowledgePreparation
                    from .knowledge_domains import organize_domains
                    await r.runtime(phase='Identifying domains and clusters with AI')
                    await r.io(KnowledgePreparation(self.store).prepare,archive=True)
                    await organize_domains(r,ident,force=True)
                    snapshot=await r.io(r.brain.state)
                    queue=[]
                    for cluster in snapshot['clusters']:
                        if cluster.get('status')=='archived' or cluster.get('parent_id'):continue
                        descendants=[c for c in snapshot['clusters'] if c.get('parent_id')==cluster['id'] and c.get('status')!='archived']
                        members=list(dict.fromkeys([*cluster.get('item_ids',[]),*(i for child in descendants for i in child.get('item_ids',[]))]))
                        if members:queue.append({'id':cluster['id'],'title':cluster['title'],'remaining':members})
                    run=await r.io(self.bank.update,ident,progress={**run.get('progress',{}),'catalogue_ready':True,'cluster_queue':queue,'clusters_reviewed':0},stage='cluster_review')
                queue=run.get('progress',{}).get('cluster_queue',[]) if config.get('economical') else []
                focus_ids=None
                if queue:
                    from .knowledge_quality import eligible
                    snapshot=await r.io(r.brain.state)
                    valid={i['id'] for i in snapshot['items'] if i.get('status')!='archived' and i.get('quality',{}).get('organize',False)}
                    while queue and not (set(queue[0]['remaining'])&valid):queue=queue[1:]
                    if queue:
                        focus_ids=[i for i in queue[0]['remaining'] if i in valid][:40]
                        await r.runtime(phase='Reviewing cluster with AI: '+queue[0]['title'])
                    run=await r.io(self.bank.update,ident,progress={**run.get('progress',{}),'cluster_queue':queue})
                await r.io(self.bank.update,ident,**{k:stats[k] for k in ('total','analyzed','pending')})
                if stats['pending']==0 and not queue and run.get('capture_complete') and local_done:
                    await r.io(r.brain.clean)
                    if config.get('economical'):
                        from .knowledge_domains import organize_domains
                        await organize_domains(r,ident,force=True)
                    gaps=run.get('capture_coverage',[])
                    summary='Initial eligible evidence excerpts are AI-organized. Preferences, history and extraction gaps remain recorded separately; bounded reading is not full-document verification.'
                    await r.io(self.bank.complete,ident,summary)
                    break
                if run['remaining_seconds']<120 and not run.get('completion_driven'):
                    await r.io(self.bank.pause,ident,'The initialization allowance is used; progress is saved','budget_paused');break
                if stats['pending'] or focus_ids:
                    # Keep the smaller size for this subject after a settled
                    # timeout, including across resume. Do not replay the same
                    # oversized batch after every successful partial pass.
                    batch_scope=queue[0]['id'] if queue else 'remaining-evidence'
                    saved_retry=run.get('progress',{}).get('batch_retry',{})
                    retry_level=(saved_retry.get('level',0) if saved_retry.get('scope')==batch_scope else 0)
                    if retry_level not in (0,1,2):retry_level=0
                    batch_limit,semantic_characters=((40,40000) if config.get('economical') else (24,24000),
                                                      (8,12000),(2,4000))[retry_level]
                    await r.io(self.bank.update,ident,stage='analyzing',status='running' if run.get('capture_complete') else 'collecting')
                    outcome=await r.execute(None,None,False,refresh_sources=False,initialization_id=ident,max_passes=1,batch_limit=batch_limit,semantic_characters=semantic_characters,revisit=False,focus_ids=focus_ids)
                    if focus_ids and outcome.get('covered_ids'):
                        done=set(outcome['covered_ids']);queue[0]['remaining']=[i for i in queue[0]['remaining'] if i not in done]
                        reviewed=run.get('progress',{}).get('clusters_reviewed',0)
                        if not queue[0]['remaining']:queue=queue[1:];reviewed+=1
                        await r.io(self.bank.update,ident,progress={**run.get('progress',{}),'cluster_queue':queue,'clusters_reviewed':reviewed})
                    after=await r.io(self.bank.get,ident)
                    if not r.fenced and (outcome.get('status')=='paused_budget' or (not after.get('completion_driven') and after['remaining_seconds']<120 and outcome.get('status') not in ('completed','partial'))):
                        await r.io(self.bank.pause,ident,outcome.get('summary'),'budget_paused');break
                    if outcome.get('status')=='paused' and not r.fenced:
                        await r.io(self.bank.pause,ident,outcome.get('summary'),'paused');break
                    if outcome.get('status') not in ('completed','partial'):
                        if not r.fenced and retry_level<2 and not r.stop_event.is_set() and outcome.get('status')=='failed':
                            # Any rejected or timed-out answer is retried with a smaller
                            # batch; only the smallest size failing again stops the build.
                            await r.io(self.bank.update,ident,progress={**after.get('progress',{}),
                                'batch_retry':{'scope':batch_scope,'level':retry_level+1},'batch_success_streak':0},
                                gaps=['A confirmed stopped pass will be retried with a smaller evidence batch.'])
                            continue
                        await r.io(self.bank.pause,ident,outcome.get('summary') or 'A knowledge pass needs attention','interrupted' if r.fenced else 'failed');break
                    if not outcome.get('covered_items'):
                        await r.io(self.bank.pause,ident,'A pass did not cover its selected evidence; progress is saved for review','failed');break
                    if retry_level:
                        # Three settled successes at a smaller size earn one step back
                        # up, so one old timeout cannot keep every later batch small.
                        latest=await r.io(self.bank.get,ident);progress=latest.get('progress',{})
                        streak=progress.get('batch_success_streak',0)+1
                        retry={'scope':batch_scope,'level':retry_level}
                        if streak>=3:retry['level']-=1;streak=0
                        progress={**progress,'batch_success_streak':streak}
                        if retry['level']>0:progress['batch_retry']=retry
                        else:progress.pop('batch_retry',None)
                        await r.io(self.bank.update,ident,progress=progress)
                else:
                    await r.io(self.bank.update,ident,stage='collecting',status='collecting')
                    if not local_done:continue
                    await r.runtime(status='running',phase='Waiting for source collection · keep the app open')
                    await asyncio.sleep(2)
            if r.stop_event.is_set():
                await r.io(self.bank.pause,ident,'Initialization paused by you','interrupted' if r.fenced else 'paused')
        except asyncio.CancelledError:
            await r.io(self.bank.pause,ident,'Initialization paused; saved progress can be resumed','interrupted' if r.fenced else 'paused')
        except Exception as exc:
            await r.io(self.bank.pause,ident,str(exc),'interrupted' if r.fenced else 'failed')
        finally:
            run=await r.io(self.bank.get,ident);r.initialization_id=None
            config=await r.io(r.brain.configuration)
            from .brain_runtime import next_due
            await r.runtime(status='interrupted' if r.fenced else 'idle',phase=run.get('phase','Initialization paused'),error=run.get('error') if run['status'] in ('failed','interrupted') else None,initialization_id=None,continuation_after=None,next_run=next_due(config) if config.get('enabled') and config.get('daily_enabled') and not r.fenced else None)
