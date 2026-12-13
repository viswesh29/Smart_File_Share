from django.contrib import admin
from access_control.models import AccessRequest, FilePermission, GroupMembership, UserGroup

admin.site.register(UserGroup)
admin.site.register(GroupMembership)
admin.site.register(FilePermission)
admin.site.register(AccessRequest)
