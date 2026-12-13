from django.urls import path
from access_control import views

urlpatterns = [
    path("access/requests/", views.access_requests_view, name="access_requests"),
    path("access/requests/<int:req_id>/decide/", views.access_request_decide_view, name="access_request_decide"),
    path("access/permissions/<int:file_id>/", views.file_permissions_view, name="file_permissions"),
    path("access/permissions/<int:perm_id>/revoke/", views.permission_revoke_view, name="permission_revoke"),
    path("access/groups/", views.groups_view, name="groups"),
    path("access/groups/<int:group_id>/", views.group_detail_view, name="group_detail"),
    path("graph/", views.access_graph_view, name="access_graph"),
    path("api/graph/analyze/", views.api_graph_analyze, name="api_graph_analyze"),
]
