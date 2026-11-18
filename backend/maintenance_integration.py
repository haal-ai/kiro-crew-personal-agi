"""Async action layer cached in the native gateway; route and UI wiring stay separate."""
import asyncio
from .maintenance_runner import MaintenanceRunner

CACHE_KEY = 'personal-hub-maintenance-runners'
STOP_KEY = 'personal-hub-maintenance-stops'
ACTION_NAMES = frozenset(('maintenance_config', 'maintenance_plan', 'maintenance_start',
    'maintenance_status', 'maintenance_stop', 'maintenance_scope', 'maintenance_wake',
    'maintenance_cleanup', 'maintenance_archive', 'maintenance_restore', 'maintenance_discovery', 'maintenance_reconcile'))


def get_runner(store, ctx):
    if ctx.http_app is None: raise ValueError('Native app lifecycle context unavailable')
    cache = ctx.http_app.setdefault(CACHE_KEY, {})
    key = str(store.path.resolve())
    if key not in cache: cache[key] = MaintenanceRunner(store, ctx)
    return cache[key]


def _envelope(run):
    return {'run': run, 'pending': run['status'] in ('starting', 'running', 'stopping')}


async def _queue_stop(runner, ctx, plan_id):
    key = (str(runner.store.path.resolve()), plan_id)
    tasks = ctx.http_app.setdefault(STOP_KEY, {})
    prior = tasks.get(key)
    if prior and not prior.done():
        return _envelope(await runner._io(runner._read, plan_id))
    run = await runner._io(runner._read, plan_id)
    if run['status'] not in ('starting', 'running', 'stopping', 'fenced'):
        return _envelope(run)
    await runner._io(runner._update, plan_id, status='stopping', stop_requested=True)
    async def stop():
        try: return await runner.stop(plan_id)
        except Exception as exc:
            return await runner._io(runner._update, plan_id, status='fenced', error='Stop failed: ' + str(exc))
    tasks[key] = asyncio.create_task(stop())
    return _envelope(await runner._io(runner._read, plan_id))


async def handle_action(store, ctx, action, data, *, method='POST'):
    if action not in ACTION_NAMES: raise ValueError('Unknown maintenance action')
    runner = get_runner(store, ctx)
    if action == 'maintenance_config':
        settings = await runner._io(runner.maintenance.settings, data if method == 'POST' else None)
        if method == 'POST':
            state = await runner.status()
            for run in state['runs']:
                if not settings[run['mode']]['enabled'] and run['status'] in ('starting', 'running', 'stopping', 'fenced'):
                    await _queue_stop(runner, ctx, run['id'])
        return {'settings': settings}
    if action == 'maintenance_plan':
        return {'plan': await runner.plan(data['mode'], data['subject_ids'], web=data.get('web', False), provider=data.get('provider','native'))}
    if action == 'maintenance_start':
        return _envelope(await runner.start(data['plan_id'], data['operation_id'], seconds=data.get('seconds', 60), provider=data.get('provider')))
    if action == 'maintenance_status': return await runner.status(data.get('plan_id'))
    if action == 'maintenance_stop': return await _queue_stop(runner, ctx, data['plan_id'])
    if action == 'maintenance_reconcile': return _envelope(await runner.reconcile(data['plan_id']))
    if action == 'maintenance_scope': return await runner.configure_schedule(data['mode'], data['plan_id'])
    if action == 'maintenance_wake': return _envelope(await runner.wake(data['mode']))
    if action == 'maintenance_cleanup':
        run = await runner._io(runner._read, data['plan_id'])
        if run['mode'] != 'cleaning': raise ValueError('Cleaning plan required')
        candidates = await runner._io(runner._cleaning_preview, run)
        run = await runner._io(runner._update, run['id'], candidates=candidates)
        return {'plan': run, 'candidates': candidates}
    if action == 'maintenance_archive': return {'archived': await runner.archive_selected(data['plan_id'], data['ids'])}
    if action == 'maintenance_restore': return {'restored': await runner.restore(data['kind'], data['id'])}
    return await runner._io(runner.maintenance.discovery, data.get('include_archived', True))


async def on_shutdown(ctx):
    """Declare backend.hooks.on_shutdown='backend.maintenance_integration:on_shutdown'."""
    if ctx.http_app is None: return
    from .brain_runtime import shutdown
    await shutdown(ctx)
    from .knowledge_wiki import TopicPagesService
    if ctx.http_app is not None and TopicPagesService.KEY in ctx.http_app:
        await ctx.http_app.pop(TopicPagesService.KEY).close()
    cache = ctx.http_app.get(CACHE_KEY, {})
    outcomes = await asyncio.gather(*(r.shutdown() for r in list(cache.values())), return_exceptions=True)
    pending = [t for t in ctx.http_app.get(STOP_KEY, {}).values() if not t.done()]
    if pending: await asyncio.gather(*pending, return_exceptions=True)
    errors = [r for r in outcomes if isinstance(r, BaseException)]
    if errors: raise RuntimeError('Maintenance shutdown incomplete; durable fence retained: ' + str(errors[0]))
    # Keep fenced records on disk. Drop only this process's completed cache.
    cache.clear()
