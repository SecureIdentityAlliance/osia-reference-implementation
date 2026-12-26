
"""
Bootstrap mocks used for unit tests
"""

import unittest
import time
import threading
import asyncio
import os

from aiohttp import web

import orchestrator
import orchestrator.__main__
import orchestrator.server

LOOP = None
PORT = '8080'
HOSTNAME = 'localhost'

# [---CUSTO---]
# Custom code used for testing
import json
import logging
import aiohttp

MESSAGE = None

@orchestrator.server.routes.post('/v1/topics')
async def topics(request):
    return web.json_response(data=[], status=200)

@orchestrator.server.routes.post('/v1/subscriptions')
async def subscriptions(request):
    return web.json_response(data=[], status=200)

@orchestrator.server.routes.post('/test_call/{arg}')
async def test_call(request):
    arg = request.match_info['arg']
    transaction_id = request.query['transactionId']
    data = await request.json()
    logging.info(f"[{transaction_id}] test_call received with arg [{arg!r}] and data {data!r}")
    return web.json_response(data=data, status=200)

@orchestrator.server.routes.get('/ping')
async def test_ping(request):
    return web.Response(status=200)

# [---CUSTO---]

async def runner():
    # Setup the global args variable (from the env variables)
    orchestrator.__main__.main(['--do-not-start'])
    app = orchestrator.server.get_app()
    runner = web.AppRunner(app)
    await runner.setup()

    site = web.TCPSite(runner, 'localhost', int(PORT), reuse_address=True, ssl_context=orchestrator.server.get_ssl_context())
    await site.start()

def run_server(handler):
    global LOOP
    loop = asyncio.new_event_loop()
    LOOP = loop
    asyncio.set_event_loop(loop)
    loop.run_until_complete(handler)

    try:
        loop.run_forever()

    finally:
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.close()

#_______________________________________________________________________________
class TestOrchestrator(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        global LOOP
        # Create one test server only for the first test running. Will be reused for the other tests
        if LOOP: return
        cls.t = threading.Thread(target=run_server, args=(runner(),), daemon=True)
        cls.t.start()
        time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        # Clean up to release the socket address for the other tests
        pass
        # global LOOP
        # LOOP.stop()

    @property
    def url(self):
        if orchestrator.args.server_certfile:
            return "https://" + os.environ.get('TEST_SERVER_HOSTNAME', HOSTNAME)+":"+os.environ.get('TEST_SERVER_PORT', PORT)+"/"
        else:
            return "http://" + os.environ.get('TEST_SERVER_HOSTNAME', HOSTNAME)+":"+os.environ.get('TEST_SERVER_PORT', PORT)+"/"

    @property
    def mon_url(self):
        if int(os.environ.get('ORCHESTRATOR_MONITORING_PORT', 0))>0:
            return "http://" + os.environ.get('TEST_SERVER_HOSTNAME', HOSTNAME)+":"+os.environ.get('ORCHESTRATOR_MONITORING_PORT', PORT)+"/"
        else:
            return self.url

    # [---CUSTO---]
    # [---CUSTO---]