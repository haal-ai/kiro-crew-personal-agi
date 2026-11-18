"""External AppRoute contract. All local I/O off the gateway event loop."""
import asyncio
import hashlib
import io
import json
import sqlite3
from pathlib import Path
import zipfile

from aiohttp import web
from kiro_crew.apps.route_registry import AppRoute
from .store import Store
from . import repo_export
from .library import Library
from .maintenance_integration import ACTION_NAMES, handle_action


def _store(ctx, user):
    # Each authenticated identity owns a namespace. Never browse host databases.
    identity = json.dumps(user, sort_keys=True, default=str)
    owner = hashlib.sha256(identity.encode()).hexdigest()[:24]
    return Store(Path(ctx.data_dir) / owner)


async def dispatch(request, ctx):
    user = request.get('user')
    if user is None:
        return web.json_response({'error': 'unauthorized'}, status=401)
    action = request.match_info.get('action', 'state')
    try:
        # Reject ambiguous JSON before it can reach a checksummed import parser.
        def unique_pairs(items):
            value={}
            for key,item in items:
                if key in value: raise ValueError('Duplicate JSON key')
                value[key]=item
            return value
        def parse_json(value):
            return json.loads(value,object_pairs_hook=unique_pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))
        data = await request.json(loads=parse_json) if request.method == 'POST' else {}
        if not isinstance(data, dict):
            raise ValueError('Expected JSON object')
        if request.method == 'GET' and action not in ('state','library','draft','library_input','maintenance_config','maintenance_status','maintenance_discovery','repository_sources','maintenance_schedule_status','knowledge_exposure_status','knowledge_exposure','brain_state','topics_status','initiatives'):
            raise ValueError('This action requires POST')
        if action == 'coding_history':
            from kiro_crew.dashboard.handlers.source_providers import is_owner_dashboard_request
            # Match the host's owner-session boundary, not caller-supplied scope.
            if (request.get('internal_auth') or request.get('app')
                    or request.get('is_dashboard_user') is not True
                    or request.get('auth_from_query_token') is not False
                    or not is_owner_dashboard_request(request)):
                return web.json_response({'error': 'Local coding history requires the signed-in dashboard owner.'}, status=403)
            from .coding_history import CodingHistory
            store = await asyncio.to_thread(_store, ctx, user)
            return web.json_response(await asyncio.to_thread(CodingHistory(store, scrub=ctx.scrub).action, data))
        if action == 'initiative_mapping_suggest':
            from .initiative_mapping import InitiativeMapping
            store = await asyncio.to_thread(_store, ctx, user)
            result = await asyncio.wait_for(InitiativeMapping(store).suggest(data), timeout=90)
            return web.json_response(result)
        if action in ('discovery','problem_analysis','lifecycle_history'):
            from .brain_runtime import service
            store = await asyncio.to_thread(_store, ctx, user)
            runner = await service(ctx).runner(store)
            controller={'discovery':runner.discovery,'problem_analysis':runner.problem_analysis,
                        'lifecycle_history':runner.lifecycle_history}[action]
            return web.json_response(await controller.action(data))
        if action.startswith('topics_'):
            from .brain_runtime import service
            from .knowledge_wiki import TopicPagesService, cleanup
            store = await asyncio.to_thread(_store, ctx, user)
            pages = TopicPagesService.of(ctx)
            if action == 'topics_status': return web.json_response(await asyncio.to_thread(pages.status, store))
            if action == 'topics_stop': return web.json_response(await asyncio.to_thread(pages.stop, store))
            runner = await service(ctx).runner(store)
            busy = bool(runner.task and not runner.task.done())
            if action == 'topics_build': return web.json_response(pages.start(store, busy=busy))
            if action in ('topics_update', 'topics_tidy'):
                from .knowledge_wiki import topics_published
                if busy: raise ValueError('Stop the previous knowledge build first')
                if not await asyncio.to_thread(topics_published, store): raise ValueError('Build topic pages first')
                return web.json_response(pages.start_daily(store, allow_tidy=False) if action == 'topics_update' else pages.start_tidy(store))
            if action == 'topics_cleanup':
                if data.get('confirm') is not True: raise ValueError('Confirm removal of the previous clusters and reports')
                if pages.status(store).get('status') != 'completed': raise ValueError('Build topic pages before removing the previous data')
                if busy or runner.fenced: raise ValueError('Check interrupted work before removing the previous data')
                from .brain_recovery import BrainRecovery
                if (await asyncio.to_thread(BrainRecovery(store, None).metadata))['active_reservations']:
                    raise ValueError('An AI run has not settled yet; check interrupted work first')
                return web.json_response({'removed': await asyncio.to_thread(cleanup, store)})
            raise ValueError('Unknown topic pages action')
        if action.startswith('brain_'):
            from .brain_runtime import service
            store = await asyncio.to_thread(_store, ctx, user)
            runner = await service(ctx).runner(store)
            if action == 'brain_state': return web.json_response(await runner.state())
            if action == 'brain_initialize': return web.json_response(await runner.initialization.action(data))
            if action == 'brain_quality':
                from .knowledge_quality import KnowledgePreparation
                async with runner.start_lock:
                    if runner.fenced or (runner.task and not runner.task.done()):raise ValueError('Stop and settle current work before applying content triage')
                    if data.get('action','preview') not in ('preview','apply'):raise ValueError('Choose preview or apply')
                    apply=data.get('action')=='apply'
                    result=await runner.io(KnowledgePreparation(store).prepare,archive=apply)
                    if apply:await runner.io(runner.brain.configure,{'economical':True})
                    return web.json_response({'quality':result,'applied':apply})
            if action == 'brain_config':
                initial=await runner.initialization.current()
                if initial and initial['status'] in ('collecting','running') and set(data)&{'artifacts','sessions','memories','folders','focus_supporting','excluded_artifacts','economical'}:
                    current=(await runner.io(runner.brain.state))['config']
                    if any(data[key]!=current.get(key) for key in set(data)&{'artifacts','sessions','memories','folders','focus_supporting','excluded_artifacts','economical'}):raise ValueError('Stop initialization before changing source choices')
                config = await runner.io(runner.brain.configure, data)
                from .brain_runtime import next_due
                await runner.runtime(next_run=next_due(config) if config.get('enabled') and config.get('daily_enabled') and not runner.fenced else None)
                return web.json_response({'config': config})
            if action == 'brain_capture':
                initial=await runner.initialization.current()
                if data.get('initialization_id'):
                    from .initialization_runner import capture_lease
                    await runner.io(capture_lease,store,data['initialization_id'],data.get('capture_owner'))
                elif initial and initial['status'] in ('collecting','running'):
                    return web.json_response({'items':[],'counts':{'new':0,'updated':0},'ignored':len(data.get('items',[])),'paused':True,'reason':'initialization_active'})
                return web.json_response(await runner.io(runner.brain.capture, data))
            if action == 'brain_run': return web.json_response(await runner.start())
            if action == 'brain_ask': return web.json_response(await runner.start(question=data.get('question',''),follows=data.get('follows')))
            if action == 'brain_stop': return web.json_response(await runner.stop())
            if action == 'brain_recover': return web.json_response(await runner.recover())
            if action == 'brain_session_status':
                # Only for a conversation already cited by this user's own evidence.
                from urllib.parse import quote
                key=data.get('key')
                if not isinstance(key,str) or not 1<=len(key)<=200 or any(ord(c)<33 for c in key):raise ValueError('A conversation key is required')
                url='/chat?sid='+quote(key,safe='')
                def cited():
                    with store.read() as db:
                        return db.execute("SELECT 1 FROM records WHERE kind='brain-item' AND json_extract(body,'$.url')=? LIMIT 1",(url,)).fetchone() is not None
                if not await asyncio.to_thread(cited):raise ValueError('This conversation is not part of your evidence')
                state=ctx.http_app.get('state') if ctx.http_app is not None else None
                live=bool(state is not None and state.get_slot(key) is not None)
                return web.json_response({'open':live})
            raise ValueError('Unknown knowledge action')
        if action in ACTION_NAMES:
            store = await asyncio.to_thread(_store, ctx, user)
            return web.json_response(await handle_action(store, ctx, action, data, method=request.method))
        def perform():
            store = _store(ctx, user)
            if action == 'initiative_mapping_review':
                from .initiative_mapping import InitiativeMapping
                return InitiativeMapping(store).review(data)
            if action in ('initiatives','initiative_save','initiative_folder_save'):
                from .initiatives import Initiatives
                initiatives = Initiatives(store)
                if action == 'initiatives':
                    return initiatives.view()
                return (initiatives.save if action == 'initiative_save' else initiatives.save_folder)(data)
            library=Library(store)
            if action in ('topic_group_preview','topic_group_apply','topic_group_undo'):
                from .topic_groups import TopicGroups
                groups=TopicGroups(store)
                return {'topic_group_preview':groups.preview,'topic_group_apply':groups.apply,'topic_group_undo':groups.undo}[action](data)
            if action in ('knowledge_status','knowledge_propose','knowledge_review'):
                from .topic_knowledge import TopicKnowledge
                knowledge=TopicKnowledge(store)
                return {'knowledge_status':knowledge.status,'knowledge_propose':knowledge.propose,'knowledge_review':knowledge.review}[action](data)
            if action in ('knowledge_export','knowledge_import_preview','knowledge_import_apply'):
                from .portable_knowledge import PortableKnowledge
                portable=PortableKnowledge(store)
                return {'knowledge_export':portable.export,'knowledge_import_preview':portable.preview,'knowledge_import_apply':portable.apply}[action](data)
            if action in ('knowledge_exposure_status','knowledge_exposure_config','knowledge_exposure','brain_state'):
                from .knowledge_exposure import KnowledgeExposure
                exposure=KnowledgeExposure(store)
                if action=='knowledge_exposure_status': return exposure.status()
                if action=='knowledge_exposure_config': return exposure.configure(data)
                if data or request.query: raise ValueError('Exposure accepts no caller selection/database selector')
                return exposure.read()
            if action=='maintenance_schedule_status':
                from .schedule_status import schedule_status
                return schedule_status(store,ctx)
            if action=='cleanup':
                if data.get('operation') in ('start','resume','scan'):
                    raise ValueError('Standalone Cleaning is disabled; use shared daily-budget maintenance_plan/maintenance_start. Reading, exact reviewed archive and Undo remain available.')
                from .cleanup import Cleanup
                return Cleanup(store).action(data)
            if action in ('exploration','exploration_edge'):
                if action=='exploration' and data.get('operation') in ('start','resume','reserve'):
                    raise ValueError('Standalone subject refresh is disabled; use shared daily-budget Dreaming maintenance_plan/maintenance_start. Existing pending turns must still be stopped/settled explicitly.')
                from .exploration import Exploration
                explorer=Exploration(store)
                return explorer.action(data) if action=='exploration' else explorer.edge(data)
            if action=='library':return library.view(data.get('query',''), include_archived=data.get('include_archived',False))
            if action=='relation_review':return {'relation':library.review_relation(data['id'],data['action'],data.get('rationale',''))}
            if action=='library_input':return library.input(data if request.method=='POST' else None)
            if action=='subject':return library.save(data)
            if action=='topic_reference':return library.reference(data)
            if action=='relate':return library.relate(data)
            if action=='reviewed':return library.reviewed(data['id'])
            if action=='subject_export':return library.export(data)
            if action=='subject_native_output':return library.native_output(data)
            if action=='daily_question':return library.question(data)
            if action=='run_control':
                with store.db() as db:
                    r=store._get(db,'run',data['id'])
                    if r.get('portable_import'): raise ValueError('Imported run is historical only; start a fresh run')
                    if r['workflow']['id'] not in ('consolidate','briefing','compare','presentation'):raise ValueError('Automatic progression is limited to the read-only library methods')
                    if data.get('state') not in ('running','paused','error','review_pending'):raise ValueError('Invalid progression state')
                    r['progression']={'state':data['state'],'reason':str(data.get('reason',''))[:2000],'position':len(r['outputs'])}
                    return store._put(db,'run',r)
            if action == 'state':
                return store.state()
            if action == 'capture':
                return store.capture(data)
            if action == 'source_equivalence':
                return {'assessment': store.assess_equivalence(data)}
            if action == 'repository_sources':
                from .repository_sources import RepositorySources
                return RepositorySources(store).action(data)
            if action == 'draft':
                return store.capture_draft(data if request.method == 'POST' else None)
            if action == 'withdraw':
                return store.withdraw(data['id'])
            if action == 'search':
                return {'hits': store.search(data.get('query', ''), data.get('subject', '')),
                        'answer_kind': 'retrieved_sources_not_synthesized_answer'}
            if action == 'workflow':
                return store.workflow(data)
            if action == 'start':
                return store.start(data)
            if action == 'prompt':
                return store.prompt(data['id'])
            if action == 'launch':
                return store.stage_launch(data['id'], data.get('model', ''))
            if action == 'usage':
                return store.usage(data['id'], data.get('payload'), data['slot'])
            if action == 'stage_failure':
                return store.stage_failure(data['id'], data.get('reason','Unavailable; details unknown'))
            if action == 'complete':
                return store.complete_stage(data['id'], data)
            if action == 'decision':
                return store.decision(data['id'], data['state'], data['rationale'])
            if action == 'prepare_pr':
                return repo_export.prepare(store,data)
            if action == 'pr_handoff':
                return repo_export.handoff(store,data['bundle'],data.get('mode','plan'))
            if action in ('export','repo_export'):
                out = io.BytesIO()
                with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
                    files=store.export(data['id']) if action=='export' else repo_export.export_files(store,data['bundle'])
                    for name, text in files.items():
                        z.writestr(name, text)
                return out.getvalue()
            raise ValueError('Unknown action')
        result = await asyncio.wait_for(asyncio.to_thread(perform), timeout=15)
        if action in ('export','repo_export'):
            return web.Response(body=result, content_type='application/zip', headers={'Content-Disposition': 'attachment; filename="personal-hub-review.zip"'})
        return web.json_response(result)
    except asyncio.TimeoutError:
        return web.json_response({'error': 'Local operation timed out; refresh to check whether it completed before retrying.'}, status=504)
    except sqlite3.OperationalError as exc:
        # A reservation or write must never be replayed from a generic retry.
        # The browser only retries explicitly read-only progress requests.
        code=getattr(exc,'sqlite_errorcode',None)
        if (isinstance(code,int) and code&255 in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED)) or any(message in str(exc).lower() for message in ('database is locked','database table is locked')):
            return web.json_response({'error': 'Knowledge is being saved. Please try again shortly. Check the saved status before repeating an action.',
                                      'code': 'knowledge_store_busy', 'retry_after_seconds': 2},
                                     status=503, headers={'Retry-After':'2'})
        raise
    except (ValueError, KeyError, TypeError, IndexError, RecursionError) as exc:
        return web.json_response({'error': str(exc)}, status=400)


def register_routes(ctx):
    from .brain_runtime import service
    if getattr(ctx, 'http_app', None) is not None: service(ctx)
    return [AppRoute(method='GET', path='/{action}', handler=dispatch),
            AppRoute(method='POST', path='/{action}', handler=dispatch)]
