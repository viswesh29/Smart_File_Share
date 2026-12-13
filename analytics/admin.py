from django.contrib import admin
from analytics.models import ActivityLog, StorageSnapshot

admin.site.register(ActivityLog)
admin.site.register(StorageSnapshot)
