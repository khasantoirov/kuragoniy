from django.contrib import admin

from .models import ParentCode, ParentLink, ParentNotice

admin.site.register(ParentCode)
admin.site.register(ParentLink)
admin.site.register(ParentNotice)
