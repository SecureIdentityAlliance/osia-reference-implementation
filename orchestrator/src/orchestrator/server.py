import ssl
import logging
import json

import aiohttp
from aiohttp import web

import asyncio

from sqlalchemy.orm import Session, make_transient
from sqlalchemy import select
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession


import orchestrator
import orchestrator.model

import livemetrics
import livemetrics.publishers.aiohttp


# An exception class to propagate web.Response
class ResponseException(BaseException):
    def __init__(self, response):
        self.response = response


# [---CUSTO---]
# Additional imports
import uuid
import datetime

import orchestrator.model
from orchestrator.workflow import WorkflowFactory
# [---CUSTO---]

routes = web.RouteTableDef()

if 'is_healthy' not in globals():
    def is_healthy():
        return True

if 'is_ready' not in globals():
    def is_ready():
        return True

LM = livemetrics.LiveMetrics(json.dumps(dict(version=orchestrator.__version__)), "orchestrator", is_healthy, is_ready)

def ok_status(ret):
    return str(ret.status)


# _____________________________________________________________________________
@web.middleware
async def error_middleware(request, handler):
    try:
        response = await handler(request)
        if response is None:
            raise Exception("Missing reponse. Did you forget a return statement?")
        if response.status >= 400:
            logging.info(f"Request failed with HTTP error {response.status}")
        return response
    # [---CUSTO---]
    # Manage additional exceptions
    # [---CUSTO---]
    # 
    except ResponseException as resp:
        return resp.response
    # 
    except aiohttp.web_exceptions.HTTPException:
        raise
    except Exception as exc:
        logging.exception(f"Exception caught in middleware: [{exc!s}]")
        return web.json_response(dict(code=0, message=str(exc)), status=500)


# _____________________________________________________________________________
def get_ssl_context():

    if not orchestrator.args.server_certfile:
        return None

    logging.debug("Setup SSL context for this server: %s - %s", orchestrator.args.server_certfile, orchestrator.args.server_keyfile)

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)

    # TLS 1.2 minimum
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2

    # Certificat du serveur
    ctx.load_cert_chain(
        certfile=orchestrator.args.server_certfile,
        keyfile=orchestrator.args.server_keyfile,
        password=orchestrator.args.server_keyfile_password
    )
    logging.debug("certfile/keyfile loaded for SSL Context")

    if orchestrator.args.server_ca_certfile:
        logging.debug("SSL context setup for cafile: %s", orchestrator.args.server_ca_certfile)

        # Client certificate authority
        ctx.load_verify_locations(
            cafile=orchestrator.args.server_ca_certfile
        )

        # Mutual Authentification is required
        ctx.verify_mode = ssl.CERT_REQUIRED

    else:
        ctx.verify_mode = ssl.CERT_NONE

    logging.debug(
        "SSL context: min=%s max=%s verify=%s",
        ctx.minimum_version,
        ctx.maximum_version,
        ctx.verify_mode
    )
    return ctx

  

# _____________________________________________________________________________
async def _strip_server(req, res):
    if 'Server' in res.headers:
        del res.headers['Server']


# _____________________________________________________________________________
async def start_monitoring(app):
    app2 = web.Application(middlewares=[error_middleware])
    app2.add_routes(livemetrics.publishers.aiohttp.routes(LM))
    if orchestrator.args.loglevel=='DEBUG':
        runner = web.AppRunner(app2)
    else:
        runner = web.AppRunner(app2, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, host=orchestrator.args.ip, port=orchestrator.args.monitoring_port)
    await site.start()

# _____________________________________________________________________________
def get_app():
    app = web.Application(client_max_size=orchestrator.args.input_max_size*1024*1024,
                          middlewares=[error_middleware])
    if 'on_startup' in globals():
        app.on_startup.append(on_startup)
    if 'on_shutdown' in globals():
        app.on_shutdown.append(on_shutdown)
    app.add_routes(routes)
    if orchestrator.args.monitoring_port<=0 or orchestrator.args.monitoring_port==orchestrator.args.port:
        app.add_routes(livemetrics.publishers.aiohttp.routes(LM))
    else:
        app.on_startup.append(start_monitoring)
    # Remove Server header for security reason
    app.on_response_prepare.append(_strip_server)

    return app


# _____________________________________________________________________________
def serve():
    app = get_app()
    if orchestrator.args.do_not_start:
        logging.warning('Not starting the application')
        return
    logging.info('Starting application...')
    web.run_app(app, host=orchestrator.args.ip, port=orchestrator.args.port, access_log=None, ssl_context=get_ssl_context())

    logging.info('Closing application...')
    if orchestrator.aengine:
        # proper cleanup of async engine
        asyncio.run(orchestrator.aengine.dispose())
        logging.info('Async engine closed')



# _____________________________________________________________________________
def gauge_nb_workflows():
    if not orchestrator.engine:
        return 0
    with Session(orchestrator.engine) as session, session.begin():
        return session.query(orchestrator.model.Workflow).count()
LM.gauge('nb_workflows', gauge_nb_workflows)

# _____________________________________________________________________________
def gauge_nb_tasks():
    if not orchestrator.engine:
        return 0
    with Session(orchestrator.engine) as session, session.begin():
        return session.query(orchestrator.model.Task).count()
LM.gauge('nb_tasks', gauge_nb_tasks)



# [---CUSTO---]

# on startup: load from the database, start the worker to make sure there is enough executing instances

TG_MAX_SIZE = 1000   # max concurrent execution
EXEC_MAX_TIME = 3600 # max seconds in EXECUTING state
WORKER_SLEEP_TIME = 0.5

W = None
TG = None
class TaskGroup:
    def __init__(self):
        self._tasks = {}

    def __len__(self):
        return len(self._tasks)

    def execute(self, w):
        if w.id in self._tasks:
            return
        t = asyncio.create_task(w.execute())
        t.add_done_callback(self._on_task_done)
        self._tasks[w.id] = (t, w)

    def _on_task_done(self, task):
        for k,v in self._tasks.items():
            if v[0]==task:
                del self._tasks[k]
                return

    def cancel(self, wid):
        logging.info(f"Cancel execution task for workflow {wid} - TEST only")
        t,w = self._tasks[wid]
        del self._tasks[wid]
        t.cancel()

    def get_expired(self):
        return [wid for wid,o in self._tasks.items() if o[1].exec_time>=EXEC_MAX_TIME]
    
async def worker():
    global TG
    TG = TaskGroup()
    while True:
        await asyncio.sleep(WORKER_SLEEP_TIME)

        # Cancel workflows executing for too long. They will be restarted from a query in the db
        for wid, w in TG.get_expired():
            TG.cancel(wid)

        if len(TG)>=TG_MAX_SIZE:
            continue
        try:
            async with AsyncSession(orchestrator.aengine) as session, session.begin():
                # Global lock
                if not await orchestrator.model.WorkflowLock.lock(session):
                    continue
                res = await session.scalars(select(orchestrator.model.Workflow).where(
                    orchestrator.model.Workflow.me.has(orchestrator.model.Task.status==orchestrator.model.ExecStatus.EXECUTING),
                    orchestrator.model.Workflow.me.has(orchestrator.model.Task.updated_ts<=(datetime.datetime.now()-datetime.timedelta(seconds=EXEC_MAX_TIME)).astimezone())
                    ))
                for w in res.all():
                    logging.info(f"Re-Executing workflow {w.id}")
                    w2 = orchestrator.workflow.WorkflowFactory.get(w.me.name, w.id)
                    await w2.restart()
                    TG.execute(w2)
                    if len(TG)>=TG_MAX_SIZE:
                        break

                if len(TG)>=TG_MAX_SIZE:
                    continue

                res = await session.scalars(select(orchestrator.model.Workflow).where(orchestrator.model.Workflow.me.has(orchestrator.model.Task.status==orchestrator.model.ExecStatus.READY)))
                for w in res.all():
                    logging.info(f"Executing workflow {w.id}")
                    w2 = orchestrator.workflow.WorkflowFactory.get(w.me.name, w.id)
                    TG.execute(w2)
                    if len(TG)>=TG_MAX_SIZE:
                        break
        except Exception as exc:
            # make it robust to any connection problem
            logging.error(f"Exception caught in worker: {exc!s}")

        
# _____________________________________________________________________________
async def on_startup(app):
    global W
    W = asyncio.create_task(worker())

    # Register with the notification engine to get some events from CR and Enrollment
    asyncio.create_task(register_topic(app))

# _____________________________________________________________________________
async def register_topic(app):
    await asyncio.sleep(5)

    # XXX Retry mechanism?
    try:
        async with aiohttp.ClientSession() as clt_session:
            logging.info("Register for events from topic [CR]")
            params = {'topic':'CR', 'address': orchestrator.args.my_url+'cr_event', 'policy': '3,10'}
            async with clt_session.post(orchestrator.args.notification_url+"v1/topics", params={'name':'CR'}, ssl=False) as response:
                if response.status == 200:
                    await response.read()
                else:
                    logging.error("Failed to create topic [CR]")
            async with clt_session.post(orchestrator.args.notification_url+"v1/subscriptions", params=params, ssl=False) as response:
                if response.status == 200:
                    await response.read()
                else:
                    logging.error("Failed to subscribe on topic [CR]")

            logging.info("Register for events from topic [enrollment]")
            params = {'topic':'enrollment', 'address': orchestrator.args.my_url+'enrollment_event', 'policy': '3,10'}
            async with clt_session.post(orchestrator.args.notification_url+"v1/topics", params={'name':'enrollment'}, ssl=False) as response:
                if response.status == 200:
                    await response.read()
                else:
                    logging.error("Failed to create topic [enrollment]")
            async with clt_session.post(orchestrator.args.notification_url+"v1/subscriptions", params=params, ssl=False) as response:
                if response.status == 200:
                    await response.read()
                else:
                    logging.error("Failed to subscribe on topic [enrollment]")
    except:
        logging.exception("Could not subscribe on topics CR and/or enrollment")

# _____________________________________________________________________________
@routes.post('/cr_event')
@LM.timer("cr_event", ok_status, "error")
async def cr_event(request):
    logging.debug('Receiving notification')
    m = await request.json()

    if m['type']=='SubscriptionConfirmation':
        logging.info("Confirming subscription (CR)")
        logging.debug('Headers: '+str(request.headers))
        logging.debug(str(m))
        async with aiohttp.ClientSession() as clt_session:
            async with clt_session.get(m['subscribeURL'], ssl=False) as response:
                if response.status == 200:
                    logging.info("Subscription confirmed (CR)")
                    await response.read()
                else:
                    logging.error("Failed to confirm subscription %s", m['subscribeURL'])
                    return web.Response(status=400, body='')
    else:
        logging.debug("Notification")
        logging.debug('Headers: '+str(request.headers))
        logging.debug(str(m))

        wid = str(uuid.uuid4())

        # Must be a dict of param
        data = json.loads(m['message'])
        name = m['subject']

        try:
            wkf = WorkflowFactory.create(name, wid)
            await wkf.init(**data)
            logging.info(f"[{wid}] - created workflow {name!r}")
        except KeyError:
            # No workflow registered for this event
            logging.info("Ignoring event [%s]", m['subject'])

    return web.Response(status=200, body='')

# _____________________________________________________________________________
@routes.post('/enrollment_event')
@LM.timer("enrollment_event", ok_status, "error")
async def enrollment_event(request):
    logging.debug('Receiving notification')
    m = await request.json()

    if m['type']=='SubscriptionConfirmation':
        logging.info("Confirming subscription (enrollment)")
        logging.debug('Headers: '+str(request.headers))
        logging.debug(str(m))
        async with aiohttp.ClientSession() as clt_session:
            async with clt_session.get(m['subscribeURL'], ssl=False) as response:
                if response.status == 200:
                    logging.info("Subscription confirmed (enrollment)")
                    await response.read()
                else:
                    logging.error("Failed to confirm subscription %s", m['subscribeURL'])
                    return web.Response(status=400, body='')
    else:
        logging.debug("Notification")
        logging.debug('Headers: '+str(request.headers))
        logging.debug(str(m))

        wid = str(uuid.uuid4())

        # Must be a dict of param
        data = json.loads(m['message'])
        name = m['subject']

        try:
            wkf = WorkflowFactory.create(name, wid)
            await wkf.init(**data)
            logging.info(f"[{wid}] - created workflow {name!r}")
        except KeyError:
            # No workflow registered for this event
            logging.info("Ignoring event [%s]", m['subject'])
    return web.Response(status=200, body='')

# _____________________________________________________________________________
# XXX on_shutdown: look at the future in memory and cancel them. Put all workflow in status READY?

# _____________________________________________________________________________
@routes.post('/v1/orchestrator/{name}/create')
@LM.timer("create", ok_status, "error")
async def create(request):   # NOSONAR
    name = request.match_info['name']
    def_id = str(uuid.uuid4())
    # id is optional
    wid = request.query.get('id', def_id)

    # Must be a dict of param
    data = await request.json()

    logging.info(f"[{wid}] - create workflow {name!r}")
    try:
        wkf = WorkflowFactory.create(name, wid)
        await wkf.init(**data)
    except KeyError:
        return web.Response(status=404)

    return web.json_response(data=wkf.id, status=200)

# _____________________________________________________________________________
@routes.get('/v1/orchestrator')
@LM.timer("read_workflow", ok_status, "error")
async def read_workflows(request):   # NOSONAR
    logging.info(f"read workflows")

    async with AsyncSession(orchestrator.aengine) as session, session.begin():
        sel = select(orchestrator.model.Workflow)
        for k, v in request.query.items():
            if k=='exec_status':
                sel = sel.where(orchestrator.model.Workflow.me.has(orchestrator.model.Task.status==orchestrator.model.ExecStatus[v]))
            elif k=='status':
                sel = sel.where(orchestrator.model.Workflow.status==v)
            else:
                sel = sel.where(orchestrator.model.Workflow.context[k].as_string()==v)
            
        res = await session.scalars(sel)
        l = []
        for w in res.all():
            l.append(w.to_dict())
        return web.json_response(data=l, status=200)

# _____________________________________________________________________________
@routes.get('/v1/orchestrator/{id}')
@LM.timer("read_one", ok_status, "error")
async def read_one(request):   # NOSONAR
    id = request.match_info['id']

    logging.info(f"read workflow [{id}]")

    async with AsyncSession(orchestrator.aengine) as session, session.begin():
        w = await orchestrator.model.Workflow.afind_by_id(session, id)
        if w:
            return web.json_response(data=w.to_dict(), status=200)
        return web.Response(status=404)

# _____________________________________________________________________________
@routes.delete('/v1/orchestrator/{id}')
@LM.timer("delete_one", ok_status, "error")
async def delete_one(request):   # NOSONAR
    id = request.match_info['id']

    logging.info(f"delete workflow [{id}]")

    async with AsyncSession(orchestrator.aengine) as session, session.begin():
        w = await orchestrator.model.Workflow.afind_by_id(session, id)
        if w:
            await session.delete(w)
            return web.Response(status=204)
        return web.Response(status=404)

# _____________________________________________________________________________
@routes.get('/v1/orchestrator/tasks')
@LM.timer("read_tasks", ok_status, "error")
async def read_tasks(request):   # NOSONAR
    logging.info(f"read tasks")
    status = request.query.get('status', None)
    owner = request.query.get('owner', None)
    id = request.query.get('id', None)

    async with AsyncSession(orchestrator.aengine) as session, session.begin():
        sel = select(orchestrator.model.Task).where(orchestrator.model.Task.myself_id == None)
        if id:
            sel = sel.where(orchestrator.model.Task.workflow_id==id)
        if status:
            sel = sel.where(orchestrator.model.Task.status==orchestrator.model.ExecStatus[status])
        if owner:
            sel = sel.where(orchestrator.model.Task.owner==owner)
        res = await session.scalars(sel)
        l = []
        for t in res.all():
            l.append(t.to_dict())
        return web.json_response(data=l, status=200)

# Admin operations

# _____________________________________________________________________________
@routes.post('/v1/orchestrator/{id}/retry')
@LM.timer("retry", ok_status, "error")
async def retry(request):   # NOSONAR
    id = request.match_info['id']

    logging.info(f"retry workflow [{id}]")

    async with AsyncSession(orchestrator.aengine) as session, session.begin():
        # accept task id or workflow id
        wid, wname = await orchestrator.model.Workflow.aretrieve(session, id)
        if wname:
            w = orchestrator.workflow.WorkflowFactory.get(wname, wid)
            if w:
                if await w.retry():
                    return web.Response(status=204)
                return web.Response(status=400)
    return web.Response(status=404)

# _____________________________________________________________________________
@routes.post('/v1/orchestrator/{id}/resume')
@LM.timer("resume", ok_status, "error")
async def resume(request):   # NOSONAR
    id = request.match_info['id']

    data = await request.json()

    logging.info(f"resume workflow [{id}] with data {data!r}")

    async with AsyncSession(orchestrator.aengine) as session, session.begin():
        # accept task id or workflow id
        wid, wname = await orchestrator.model.Workflow.aretrieve(session, id)
        if wname:
            w = orchestrator.workflow.WorkflowFactory.get(wname, wid)
            if w:
                if await w.resume(data):
                    return web.Response(status=204)
                return web.Response(status=400)
    return web.Response(status=404)

# _____________________________________________________________________________
@routes.post('/v1/orchestrator/{id}/abort')
@LM.timer("abort", ok_status, "error")
async def abort(request):   # NOSONAR
    id = request.match_info['id']

    logging.info(f"abort workflow [{id}]")

    async with AsyncSession(orchestrator.aengine) as session, session.begin():
        # accept task id or workflow id
        wid, wname = await orchestrator.model.Workflow.aretrieve(session, id)
        if wname:
            w = orchestrator.workflow.WorkflowFactory.get(wname, wid)
            if w:
                if await w.abort():
                    return web.Response(status=204)
                return web.Response(status=400)
    return web.Response(status=404)

# _____________________________________________________________________________
@routes.post('/v1/orchestrator/{id}/lock')
@LM.timer("lock", ok_status, "error")
async def lock(request):   # NOSONAR
    id = request.match_info['id']
    owner = request.query['owner']

    logging.info(f"lock workflow [{id}] for owner {owner}")

    async with AsyncSession(orchestrator.aengine) as session, session.begin():
        # accept task id or workflow id
        wid, wname = await orchestrator.model.Workflow.aretrieve(session, id)
        if wname:
            w = orchestrator.workflow.WorkflowFactory.get(wname, wid)
            if w:
                if await w.lock(owner):
                    return web.Response(status=204)
                return web.Response(status=400)
    return web.Response(status=404)

# _____________________________________________________________________________
@routes.post('/v1/orchestrator/{id}/release')
@LM.timer("release", ok_status, "error")
async def release(request):   # NOSONAR
    id = request.match_info['id']
    owner = request.query['owner']

    logging.info(f"release workflow [{id}] for owner {owner}")

    async with AsyncSession(orchestrator.aengine) as session, session.begin():
        # accept task id or workflow id
        wid, wname = await orchestrator.model.Workflow.aretrieve(session, id)
        if wname:
            w = orchestrator.workflow.WorkflowFactory.get(wname, wid)
            if w:
                if await w.release(owner):
                    return web.Response(status=204)
                return web.Response(status=400)
    return web.Response(status=404)

#______________________________________________________________________________
#
# This is a simple workflow which can be used as functional health check
#
class PingTask:

    @orchestrator.workflow.Workflow.task("ping")
    async def ping(self, url):
        logging.info(f"ping({url})")
        # Call the provided URL (simple get)
        async with aiohttp.ClientSession(raise_for_status=True) as session:
            async with session.get(url,ssl=False) as resp:
                pass
        # and then wait for an answer
        raise orchestrator.workflow.Workflow.SuspendException()

@orchestrator.workflow.Workflow.workflow("Ping")
class Ping(orchestrator.workflow.Workflow):

    async def run(self, url):
        self.status = 'INIT'
        task = PingTask()
        await task.ping(url)
        self.context = dict(ok=1)
        self.status = 'DONE'

# [---CUSTO---]
