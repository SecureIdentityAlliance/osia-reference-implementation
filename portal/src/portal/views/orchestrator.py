import json
# import pprint

from django.shortcuts import render, reverse
from django.http import HttpResponseRedirect, HttpResponse, JsonResponse

import requests

from portal.views import orch_url

def index(request):
    if request.method == "POST":
        name = request.POST.get("name")
        params = request.POST.get("params")
        params = json.loads(params)
        req = requests.post(orch_url()+f"v1/orchestrator/{name}/create", json=params, verify=False)

    req = requests.get(orch_url()+"v1/orchestrator", verify=False)
    if req.status_code!=200:
        raise Exception("Failed to contact Orchestrator Server (HTTP code: %s)" % req.status_code)
    workflows = req.json()
    # pprint.pprint(workflows)
    return render(request, "portal/orchestrator/index.html", dict(workflows=workflows))

def all_tasks(request):
    req = requests.get(orch_url()+"v1/orchestrator/tasks", verify=False)
    if req.status_code!=200:
        raise Exception("Failed to contact Orchestrator Server (HTTP code: %s)" % req.status_code)
    tasks = req.json()
    # pprint.pprint(tasks)
    return render(request, "portal/orchestrator/tasks.html", dict(tasks=tasks))

def tasks(request, id):
    req = requests.get(orch_url()+f"v1/orchestrator/{id}", verify=False)
    if req.status_code!=200:
        raise Exception("Failed to contact Orchestrator Server (HTTP code: %s)" % req.status_code)
    w = req.json()
    # pprint.pprint(tasks)
    return render(request, "portal/orchestrator/tasks.html", dict(tasks=w['tasks'], wkf=w))

def delete(request, id):
    req = requests.delete(orch_url()+f"v1/orchestrator/{id}", verify=False)
    if req.status_code!=204:
        raise Exception("Failed to contact Orchestrator Server (HTTP code: %s)" % req.status_code)
    return HttpResponseRedirect(reverse("orchestrator:index"))

def task_resume(request, id):
    # XXX enter parameters
    req = requests.post(orch_url()+f"v1/orchestrator/{id}/resume", json={}, verify=False)
    return HttpResponseRedirect(reverse("orchestrator:index"))

def task_retry(request, id):
    req = requests.post(orch_url()+f"v1/orchestrator/{id}/retry", json={}, verify=False)
    return HttpResponseRedirect(reverse("orchestrator:index"))

def abort(request, id):
    req = requests.post(orch_url()+f"v1/orchestrator/{id}/abort", json={}, verify=False)
    return HttpResponseRedirect(reverse("orchestrator:index"))
