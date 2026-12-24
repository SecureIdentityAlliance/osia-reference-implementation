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


import notification
import notification.model

import livemetrics
import livemetrics.publishers.aiohttp


# An exception class to propagate web.Response
class ResponseException(BaseException):
    def __init__(self, response):
        self.response = response


# [---CUSTO---]
# Additional imports
import os
import uuid
import base64

import notification.tasks
# [---CUSTO---]

routes = web.RouteTableDef()

if 'is_healthy' not in globals():
    def is_healthy():
        return True

if 'is_ready' not in globals():
    def is_ready():
        return True

LM = livemetrics.LiveMetrics(json.dumps(dict(version=notification.__version__)), "notification", is_healthy, is_ready)

def ok_status(ret):
    return str(ret.status)


# _____________________________________________________________________________
@web.middleware
async def error_middleware(request, handler):
    try:
        response = await handler(request)
        if response.status >= 400:
            logging.info("Request failed with HTTP error %d", response.status)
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
        logging.exception("Exception caught in middleware: [%s]", str(exc))
        return web.json_response(dict(code=0, message=str(exc)), status=500)


# _____________________________________________________________________________
def get_ssl_context():

    if not notification.args.server_certfile:
        return None

    logging.debug("Setup SSL context for this server: %s - %s", notification.args.server_certfile, notification.args.server_keyfile)

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)

    # TLS 1.2 minimum
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2

    # Certificat du serveur
    ctx.load_cert_chain(
        certfile=notification.args.server_certfile,
        keyfile=notification.args.server_keyfile,
        password=notification.args.server_keyfile_password
    )
    logging.debug("certfile/keyfile loaded for SSL Context")

    if notification.args.server_ca_certfile:
        logging.debug("SSL context setup for cafile: %s", notification.args.server_ca_certfile)

        # Client certificate authority
        ctx.load_verify_locations(
            cafile=notification.args.server_ca_certfile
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
    if notification.args.loglevel=='DEBUG':
        runner = web.AppRunner(app2)
    else:
        runner = web.AppRunner(app2, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, host=notification.args.ip, port=notification.args.monitoring_port)
    await site.start()

# _____________________________________________________________________________
def get_app():
    app = web.Application(client_max_size=notification.args.input_max_size*1024*1024,
                          middlewares=[error_middleware])
    if 'on_startup' in globals():
        app.on_startup.append(on_startup)
    if 'on_shutdown' in globals():
        app.on_shutdown.append(on_shutdown)
    app.add_routes(routes)
    if notification.args.monitoring_port<=0 or notification.args.monitoring_port==notification.args.port:
        app.add_routes(livemetrics.publishers.aiohttp.routes(LM))
    else:
        app.on_startup.append(start_monitoring)
    # Remove Server header for security reason
    app.on_response_prepare.append(_strip_server)

    return app


# _____________________________________________________________________________
def serve():
    app = get_app()
    if notification.args.do_not_start:
        logging.warning('Not starting the application')
        return
    logging.info('Starting application...')
    web.run_app(app, host=notification.args.ip, port=notification.args.port, access_log=None, ssl_context=get_ssl_context())

    logging.info('Closing application...')
    if notification.aengine:
        # proper cleanup of async engine
        asyncio.run(notification.aengine.dispose())
        logging.info('Async engine closed')



# _____________________________________________________________________________
def gauge_nb_topics():
    if not notification.engine:
        return 0
    with Session(notification.engine) as session, session.begin():
        return session.query(notification.model.Topic).count()
LM.gauge('nb_topics', gauge_nb_topics)

# _____________________________________________________________________________
def gauge_nb_subscriptions():
    if not notification.engine:
        return 0
    with Session(notification.engine) as session, session.begin():
        return session.query(notification.model.Subscription).count()
LM.gauge('nb_subscriptions', gauge_nb_subscriptions)

# _____________________________________________________________________________
def gauge_nb_events():
    if not notification.engine:
        return 0
    with Session(notification.engine) as session, session.begin():
        return session.query(notification.model.Event).count()
LM.gauge('nb_events', gauge_nb_events)



# [---CUSTO---]

# _____________________________________________________________________________
# Subscriber services
# _____________________________________________________________________________

# _____________________________________________________________________________
@routes.post('/v1/subscriptions')
@LM.timer("subscribe", ok_status, "error")
async def subscribe(request):
    topic = request.query['topic']
    protocol = request.query.get('protocol', 'http')
    address = request.query['address']
    policy = request.query.get('policy', '3600,168')

    logging.info("Subscribe for [%s] for %s", topic, address)

    # Check input parameters
    if protocol not in ['http', 'https']:
        return web.json_response(dict(code=1, message="Invalid protocol (only http or https is supported in this implementation)"), status=400)

    try:
        countdown,max = [int(x) for x in policy.split(',')]
        if countdown<0:
            raise Exception()
    except:
        return web.json_response(dict(code=2, message="Invalid policy. Accepting only 2 integers, first one must be positive"), status=400)

    async with AsyncSession(notification.aengine) as session, session.begin():
        t = await notification.model.Topic.afind_one(session, topic)
        if not t:
            return web.json_response(dict(code=3, message=f"Topic {topic} does not exists"), status=400)
        for s in t.subscriptions:
            if s.address==address and s.protocol==protocol:
                logging.info('Subscription already done for this address')
                LM.mark("subscribe","ALREADY")
                ns = dict(
                    uuid=s.id,
                    topic=s.topic_id,
                    address=s.address,
                    protocol=s.protocol,
                    policy=s.policy,
                    active=s.active)
                return web.json_response(ns, status=200)

        # New subscription
        s = dict(uuid=str(uuid.uuid4()),topic=topic, address=address, protocol=protocol, policy=policy,active=False)
        new_sub = notification.model.Subscription(
            id=s['uuid'],
            topic_id=t.id,
            protocol=s['protocol'],
            address=s['address'],
            policy=s['policy'],
            active=s['active']
        )
        session.add(new_sub)

    # Generate token & ask for confirmation
    token = base64.b64encode(json.dumps({'uuid': s['uuid'], 'address': s['address']}).encode('UTF-8')).decode('ascii')
    # remove padding
    while token[-1]=='=':
        token = token[:-1]
    if 'TEST_MODE' in os.environ:
        await notification.tasks.arequest_confirmation(s['protocol'],s['address'],token,topic,s['uuid'], s['policy'])
    else:
        notification.tasks.request_confirmation.delay(s['protocol'],s['address'],token,topic,s['uuid'], s['policy'])
    LM.mark("subscribe","OK")

    return web.json_response(s, status=200)

# _____________________________________________________________________________
@routes.get('/v1/subscriptions')
@LM.timer("listSubscription", ok_status, "error")
async def listSubscription(request):
    logging.info("List subscriptions")

    S = []
    async with AsyncSession(notification.aengine) as session, session.begin():
        res = await session.scalars(select(notification.model.Subscription))
        for s in res.all():
            S.append( dict(
                uuid=s.id,
                topic=s.topic_id,
                protocol=s.protocol,
                address=s.address,
                policy=s.policy,
                active=s.active) )
    return web.json_response(S, status=200)

# _____________________________________________________________________________
@routes.delete('/v1/subscriptions/{uuid}')
@LM.timer("unsubscribe", ok_status, "error")
async def unsubscribe(request):
    id = request.match_info['uuid']
    logging.info("Unsubscribe for [%s]", id)

    async with AsyncSession(notification.aengine) as session, session.begin():
        res = await session.scalars(select(notification.model.Subscription).where(notification.model.Subscription.id==id))
        for s in res.all():
            await session.delete(s)
            LM.mark("unsubscribe","OK")
            return web.Response(status=204, body="")
    LM.mark("unsubscribe","ERROR")
    return web.Response(status=404, body="")


# _____________________________________________________________________________
@routes.get('/v1/subscriptions/confirm')
@LM.timer("confirm", ok_status, "error")
async def confirm(request):
    token = request.query['token']
    logging.info("Confirm subscription for token [%s]", token)

    try:
        T = token + (4-len(token)%4)*'='
        token = json.loads(base64.b64decode(T).decode('UTF-8'))
    except:
        return web.json_response(dict(code=1, message="Invalid token"), status=400)

    async with AsyncSession(notification.aengine) as session, session.begin():
        res = await session.scalars(select(notification.model.Subscription))
        for s in res.all():
            if s.id==token['uuid'] and s.address==token['address']:
                if not s.active:
                    # Activate the subscription & save
                    s.active = True
                    session.add(s)
                    logging.info('Subscription confirmed from address %s', s.address)
                else:
                    logging.info('Subscription already confirmed from address %s', s.address)
                return web.Response(status=200, body="")
    logging.error('Token not associated to any subscription')
    return web.json_response(dict(code=2, message="Invalid token"), status=400)

# _____________________________________________________________________________
# Publisher services
# _____________________________________________________________________________

# _____________________________________________________________________________
@routes.post('/v1/topics')
@LM.timer("createTopic", ok_status, "error")
async def createTopic(request):
    name = request.query['name']

    logging.info(f"Create topic {name}")

    async with AsyncSession(notification.aengine) as session, session.begin():
        # check if topic already exists
        res = await notification.model.Topic.afind_by_name(session, name)
        if res:
            logging.info(f"Topic already exists for name {name}")
            LM.mark("createTopic","ALREADY")
            t = dict(
                uuid=res[0].id,
                name=res[0].name
            )
            return web.json_response(t, status=200)

        # Create a new one
        t = dict(uuid=str(uuid.uuid4()), name=name)
        new_topic = notification.model.Topic(
            id=t['uuid'],
            name=t['name']
        )
        session.add(new_topic)
    LM.mark("createTopic","OK")
    logging.debug("Topic <%s> created (uuid: %s)",name,t['uuid'])
    return web.json_response(t, status=200)

# _____________________________________________________________________________
@routes.get('/v1/topics')
@LM.timer("listTopics", ok_status, "error")
async def listTopics(request):
    logging.info("List topics")

    T = []
    async with AsyncSession(notification.aengine) as session, session.begin():
        res = await session.scalars(select(notification.model.Topic))
        for t in res.all():
            T.append( dict(uuid=t.id, name=t.name) )
    return web.json_response(T, status=200)

# _____________________________________________________________________________
@routes.delete('/v1/topics/{uuid}')
@LM.timer("deleteTopic", ok_status, "error")
async def deleteTopic(request):
    id = request.match_info['uuid']
    logging.info("Delete topic [%s]", id)

    async with AsyncSession(notification.aengine) as session, session.begin():
        # check if topic already exists
        t = await notification.model.Topic.afind_one(session, id)
        if not t:
            LM.mark("deleteTopic","ERROR")
            return web.Response(status=404, body="")
        await session.delete(t)
        LM.mark("deleteTopic","OK")
        return web.Response(status=204, body="")

# _____________________________________________________________________________
@routes.post('/v1/topics/{uuid}/publish')
@LM.timer("publish", ok_status, "error")
async def publish(request):
    id = request.match_info['uuid']
    subject = request.query.get('subject', '')
    logging.info("Publish on topic [%s]", id)

    bodyb = await request.read()
    body = bodyb.decode('latin-1')

    async with AsyncSession(notification.aengine) as session, session.begin():
        # check if topic already exists
        t = await notification.model.Topic.afind_one(session, id)
        if not t:
#            logging.error('Topic not found')
            return web.Response(status=404, body="")

        # Record event in database
        ev = notification.model.Event(
            id=str(uuid.uuid4()),
            topic=t.id,
            subject=subject,
            message=bodyb
        )
        session.add(ev)

        for s in t.subscriptions:
            if s.active:
                if 'TEST_MODE' in os.environ:
                    await notification.tasks.anotify(s.protocol,s.address,subject,body,t.name, s.id,s.policy)
                else:
                    notification.tasks.notify.delay(s.protocol,s.address,subject,body,t.name, s.id,s.policy)
                logging.debug('Notification triggered @%s', s.address)
    return web.Response(status=200, body="")

# _____________________________________________________________________________
# Extended services for admin
# _____________________________________________________________________________

# _____________________________________________________________________________
@routes.post('/ext/subscriptions/{uuid}/switch')
async def subscribe_switch(request):
    uuid = request.match_info['uuid']

    async with AsyncSession(notification.aengine) as session, session.begin():
        res = await session.scalars(select(notification.model.Subscription))
        for s in res.all():
            if s.id==uuid:
                if not s.active:
                    # Activate the subscription & save
                    s.active = True
                    session.add(s)
                    logging.debug('Subscription activated')
                else:
                    # Deactivate the subscription & save
                    s.active = False
                    session.add(s)
                    logging.debug('Subscription deactivated')
                return web.Response(status=200, body="")
    return web.json_response(dict(code=0, message="Subscription not found"), status=404)

# _____________________________________________________________________________
@routes.get('/ext/events/{uuid}')
async def events(request):
    uuid = request.match_info['uuid']

    E = []
    async with AsyncSession(notification.aengine) as session, session.begin():
        res = await session.scalars(select(notification.model.Event).where(notification.model.Event.topic==uuid))
        for ev in res.all():
            E.append( dict(
                uuid=ev.id,
                topic=ev.topic,
                subject=ev.subject,
                message=base64.b64encode(ev.message).decode('ascii')
                ))
    return web.json_response(E, status=200)

# _____________________________________________________________________________
@routes.post('/ext/events/{uuid}/resend')
async def event_resend(request):
    uuid = request.match_info['uuid']

    async with AsyncSession(notification.aengine) as session, session.begin():
        res = await session.scalars(select(notification.model.Event).where(notification.model.Event.id==uuid))
        for ev in res.all():
            t = await notification.model.Topic.afind_one(session, ev.topic)
            body = ev.message.decode('latin-1')
            for s in t.subscriptions:
                if s.active:
                    if 'TEST_MODE' in os.environ:
                        await notification.tasks.anotify(s.protocol,s.address,ev.subject,body,t.name, s.id,s.policy)
                    else:
                        notification.tasks.notify.delay(s.protocol,s.address,ev.subject,body,t.name, s.id,s.policy)
                    logging.debug('Notification triggered @%s', s.address)

    return web.Response(status=200, body="")

# [---CUSTO---]
