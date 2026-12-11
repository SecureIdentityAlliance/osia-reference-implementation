
import os
import logging
import datetime
import asyncio

import os
import urllib.parse
import aiohttp
from notification.celery import app

async def arequest_confirmation(protocol,address,token,topicId, subscriptionId, policy):
    logging.info("arequest_confirmation: Parameters: %s",(protocol,address,token) )

    # Build confirmation URL
    sub_url = os.environ.get("ROOT_URL","http://localhost:8080")
    if sub_url and sub_url[-1]=='/':
        sub_url += "v1/subscriptions/confirm"
    else:
        sub_url += "/v1/subscriptions/confirm"

    # Build the message
    m = dict(type="SubscriptionConfirmation",
             token=token,
             topic=topicId,
             message="",
             messageId="",
             subject="",
             subscribeURL=sub_url+'?' + urllib.parse.urlencode({'token':token}),
             timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat())
    # headers
    h = {
        'Message-Type': 'SubscriptionConfirmation',
        'Subscription-Id': subscriptionId,
        'Message-Id': "",
        'Topic-Id': topicId
    }

    async with aiohttp.ClientSession(raise_for_status=True) as session:
        async with session.post(address,headers=h,json=m, ssl=False) as resp:
            await resp.text()


async def anotify(protocol,address,subject,body,topicId, subscriptionId, policy):
    logging.debug("anotify: Parameters: %s",(protocol, address, subject,body) )

    # Build the message
    m = dict(type="Notification",
             topic=topicId,
             message=body,
             messageId="",
             subject=subject,
             timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat())
    # headers
    h = {
        'Message-Type': 'Notification',
        'Subscription-Id': subscriptionId,
        'Message-Id': "",
        'Topic-Id': topicId
    }

    async with aiohttp.ClientSession(raise_for_status=True) as session:
        async with session.post(address,headers=h,json=m, ssl=False) as resp:
            await resp.text()


@app.task(bind=True)
def request_confirmation(self,protocol,address,token,topicId, subscriptionId, policy):
    logging.info("request_confirmation: Parameters: %s",(protocol,address,token,policy) )
    countdown,max = [int(x) for x in policy.split(',')]
    try:
        asyncio.run( arequest_confirmation(protocol,address,token,topicId, subscriptionId, policy) )
    except Exception as exc2:
        # error while sending the result
        logging.error("Unable to send the request for confirmation at %s - will retry later", address)
        raise self.retry(countdown=countdown,max_retries=max,exc=exc2)

@app.task(bind=True)
def notify(self,protocol,address,subject,body,topicId, subscriptionId,policy):
    logging.debug("Notify: Parameters: %s",(protocol, address, subject,body,policy) )
    countdown,max = [int(x) for x in policy.split(',')]
    try:
        asyncio.run( anotify(protocol,address,subject, body, topicId, subscriptionId, policy) )
    except Exception as exc2:
        # error while sending the result
        logging.error("Unable to send the notification at %s - will retry later", address)
        raise self.retry(countdown=countdown,max_retries=max,exc=exc2)

