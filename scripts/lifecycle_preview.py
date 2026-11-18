"""Loopback-only integration fixture: real app routes, isolated data, fake model.

Never imports installed app modules or uses personal evidence/authentication.
"""
import argparse
import asyncio
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from aiohttp import web
from backend import routes
from backend.brain import Brain, CLUSTER
from backend.brain_runtime import BrainRunner
from backend.lifecycle_canvas import publication
from backend.lifecycle_history import LifecycleHistory
from backend.routes import _store
from test_lifecycle_history import report


class FixtureTransport:
    async def open(self, key): pass
    async def launch(self, key, prompt): return {'key': key, 'prompt': prompt}
    async def result(self, handle):
        await asyncio.sleep(.15)
        body = handle['prompt'].split('FROZEN_PACKET: ', 1)[1]
        packet, _ = json.JSONDecoder().raw_decode(body)
        return report({'packet': packet}, 'Original intent for ' + packet['target']['title'])
    async def cancel(self, key): return True
    async def release(self, key): pass


def build_app(data_dir, canvas_source):
    runners = {}
    ctx = SimpleNamespace(data_dir=data_dir / 'personal', http_app=None)
    async def runner(store):
        key = str(store.path)
        if key not in runners:
            runners[key] = BrainRunner(store, ctx, FixtureTransport())
        return runners[key]
    import backend.brain_runtime as runtime
    runtime.service = lambda _: SimpleNamespace(runner=runner)

    @web.middleware
    async def identity(request, handler):
        account = request.headers.get('X-Preview-User')
        if account:
            request['user'] = account
        return await handler(request)
    app = web.Application(middlewares=[identity], client_max_size=2 * 1024 * 1024)
    async def dispatch(request): return await routes.dispatch(request, ctx)
    for route in routes.register_routes(ctx):
        app.router.add_route(route.method, '/api/apps/personal-hub' + route.path, dispatch)

    # Seed only clearly synthetic evidence. Each account gets its own database.
    store = _store(ctx, 'alpha')
    brain = Brain(store)
    item = brain.capture({'items': [{'key': 'fixture:source', 'title': 'Sample app original',
        'text': 'On 2026-01-01 the user requested a sample app. A fix was attempted but no acceptance is recorded.',
        'revision': '1', 'url': '/fixture/original', 'origin': {'app': 'sample-app', 'source_session': 'fixture-original'}}]})['items'][0]
    with store.db() as db:
        for ident, parent in [('root', None), ('child', 'root')]:
            store._put(db, CLUSTER, {'id': ident, 'key': ident, 'title': 'Sample ' + ident, 'status': 'active',
                                     'parent_id': parent, 'item_ids': [item['id']]})

    async def change(request):
        if request.get('user') != 'alpha':
            raise web.HTTPForbidden()
        brain.capture({'items': [{'key': 'fixture:source', 'title': 'Sample app original',
            'text': 'On 2026-02-01 a second requirement was recorded. Final acceptance remains unknown.',
            'revision': '2', 'url': '/fixture/original', 'origin': {'app': 'sample-app', 'source_session': 'fixture-original'}}]})
        return web.json_response({'changed': True})
    app.router.add_post('/fixture/change', change)

    # Canvas runs from its source in the same isolated server for API integration.
    name = 'canvas_fixture_backend'
    spec = importlib.util.spec_from_file_location(name, canvas_source / 'backend/__init__.py',
                                                submodule_search_locations=[str(canvas_source / 'backend')])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    canvas_routes = importlib.import_module(name + '.routes')
    canvas_ctx = SimpleNamespace(data_dir=data_dir / 'canvas', app_dir=canvas_source, logger=SimpleNamespace(warning=lambda *a: None))
    for route in canvas_routes.register_routes(canvas_ctx):
        async def handler(request, fn=route.handler): return await fn(request, canvas_ctx)
        app.router.add_route(route.method, '/api/apps/canvas' + route.path, handler)

    async def index(request): return web.FileResponse(ROOT / 'test-results/lifecycle-preview/index.html')
    app.router.add_get('/', index)
    app.router.add_static('/static/', ROOT / 'test-results/lifecycle-preview')
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--data-dir', type=Path, required=True)
    parser.add_argument('--canvas-source', type=Path, required=True)
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    app = build_app(args.data_dir, args.canvas_source)
    web.run_app(app, host='127.0.0.1', port=args.port)
