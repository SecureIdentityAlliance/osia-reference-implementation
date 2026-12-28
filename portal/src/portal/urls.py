from django.urls import path, include

import portal.views.osia
import portal.views.notification
import portal.views.enrollment
import portal.views.pr
import portal.views.orchestrator

osia_patterns = ([
    path("", portal.views.osia.index, name="index"),
],
"osia",
)

notification_patterns = ([
    path("", portal.views.notification.index, name="index"),
    path("switch-sub/<str:uuid>", portal.views.notification.switch_subscription, name="switch-subscription"),
    path("events/<str:uuid>", portal.views.notification.events, name="events"),
    path("events-resend/<str:uuid>/<str:event_uuid>", portal.views.notification.event_resend, name="event-resend"),
],
"notification",
)

orchestrator_patterns = ([
    path("", portal.views.orchestrator.index, name="index"),
    path("tasks", portal.views.orchestrator.all_tasks, name="all-tasks"),
    path("tasks/<str:id>", portal.views.orchestrator.tasks, name="tasks"),
    path("delete/<str:id>", portal.views.orchestrator.delete, name="delete"),
    path("task-resume/<str:id>", portal.views.orchestrator.task_resume, name="task-resume"),
    path("task-retry/<str:id>", portal.views.orchestrator.task_retry, name="task-retry"),
    path("abort/<str:id>", portal.views.orchestrator.abort, name="abort"),
],
"orchestrator",
)

enrollment_patterns = ([
    path("", portal.views.enrollment.index, name="index"),
    path("list-ids/", portal.views.enrollment.list_ids, name="list-ids"),
    path("card/<str:enrollment_id>/", portal.views.enrollment.card, name="card"),
    path("portrait-image/<str:enrollment_id>/", portal.views.enrollment.portrait_image, name="portrait-image"),
],
"enrollment",
)

pr_patterns = ([
    path("", portal.views.pr.index, name="index"),
    path("portrait/<str:person_id>/<str:identity_id>/", portal.views.pr.portrait, name="portrait"),
    path("portrait-image/<str:person_id>/<str:identity_id>/", portal.views.pr.portrait_image, name="portrait-image"),
    path("add_dummy", portal.views.pr.add_dummy, name="add_dummy"),
    path("<str:person_id>/", portal.views.pr.person, name="person"),
],
"pr",
)

urlpatterns = [
    path("osia/", include(osia_patterns, namespace="osia")),
    path("notification/", include(notification_patterns, namespace="notification")),
    path("orchestrator/", include(orchestrator_patterns, namespace="orchestrator")),
    path("enrollment/", include(enrollment_patterns, namespace="enrollment")),
    path("pr/", include(pr_patterns, namespace="pr")),
]
