from django.contrib import admin
from security_monitor.models import SecurityEvent

admin.site.register(SecurityEvent)
