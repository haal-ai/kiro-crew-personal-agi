"""Disposable localhost source preview; explicitly NOT an installed Crew app.

Run with the existing Crew Python interpreter. No live host data is accessible.
"""
import argparse
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from aiohttp import web

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.routes import dispatch, register_routes


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=58731);args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='personal-hub-source-preview-') as data:
        ctx=SimpleNamespace(data_dir=Path(data))
        @web.middleware
        async def auth(request,handler):
            if request.path.startswith('/api/'):
                if request.headers.get('X-Personal-Hub-Preview')!='fixture-only':
                    return web.json_response({'error':'source preview header required'},status=401)
                request['user']='local-preview-fixture'
            return await handler(request)
        app=web.Application(middlewares=[auth],client_max_size=1000000)
        async def handle(request):return await dispatch(request,ctx)
        for route in register_routes(ctx):app.router.add_route(route.method,'/api/apps/personal-hub'+route.path,handle)
        async def unavailable(request):return web.json_response({'error':'Integration unavailable in isolated source preview; no live host requests are made.'},status=503)
        app.router.add_route('*','/api/{rest:.*}',unavailable)
        app.router.add_static('/',Path(__file__).resolve().parents[1]/'proof/preview',show_index=True)
        print('SOURCE-ONLY PREVIEW: temporary fixture data, no live host/model/speech/artifact/connector integration.',flush=True)
        web.run_app(app,host='127.0.0.1',port=args.port,print=print)


if __name__=='__main__':main()
