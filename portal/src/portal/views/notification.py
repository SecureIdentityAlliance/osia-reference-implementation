import base64

from django.shortcuts import render, reverse
from django.http import HttpResponseRedirect, HttpResponse, JsonResponse

import requests

from portal.views import notif_url

def index(request):
    req = requests.get(notif_url()+"v1/topics", verify=False)
    if req.status_code!=200:
        raise Exception("Failed to contact Notification Server (HTTP code: %s)" % req.status_code)
    topics = req.json()

    req = requests.get(notif_url()+"v1/subscriptions", verify=False)
    if req.status_code!=200:
        raise Exception("Failed to contact Notification Server (HTTP code: %s)" % req.status_code)
    subscriptions = req.json()
    for sub in subscriptions:
        for t in topics:
            if t['uuid']==sub['topic']:
                t.setdefault('subscriptions', []).append(sub)
                break

    return render(request, "portal/notification/index.html", dict(topics=topics))

def switch_subscription(request, uuid):
    req = requests.post(notif_url()+f"ext/subscriptions/{uuid}/switch", verify=False)
    return HttpResponseRedirect(reverse("notification:index"))

def events(request, uuid):
    req = requests.get(notif_url()+"v1/topics", verify=False)
    if req.status_code!=200:
        raise Exception("Failed to contact Notification Server (HTTP code: %s)" % req.status_code)
    topics = req.json()
    for t in topics:
        if t['uuid']==uuid:
            topic = t
            break

    req = requests.get(notif_url()+f"ext/events/{uuid}", verify=False)
    if req.status_code!=200:
        raise Exception("Failed to contact Notification Server (HTTP code: %s)" % req.status_code)
    events = req.json()
    for ev in events:
        ev['message'] = base64.b64decode(ev['message']).decode('latin-1')
    return render(request, "portal/notification/events.html", dict(events=events, topic=topic))

def event_resend(request, uuid, event_uuid):
    req = requests.post(notif_url()+f"ext/events/{event_uuid}/resend", verify=False)
    return HttpResponseRedirect(reverse("notification:events", args=[uuid]))
    