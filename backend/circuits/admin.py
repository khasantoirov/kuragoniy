from django.contrib import admin

from .models import Circuit


@admin.register(Circuit)
class CircuitAdmin(admin.ModelAdmin):
    list_display = ('title', 'owner', 'fan', 'shared', 'updated_at')
    list_filter = ('fan', 'shared')
    search_fields = ('title', 'owner__name')
