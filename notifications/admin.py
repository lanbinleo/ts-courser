from django.contrib import admin

from .models import Notification, NotificationBroadcast, NotificationTemplate


@admin.register(NotificationTemplate)
class NotificationTemplateAdmin(admin.ModelAdmin):
    list_display = ['key', 'name', 'category', 'is_active', 'updated_at']
    list_filter = ['category', 'is_active']
    search_fields = ['key', 'name', 'title_template', 'body_template']


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ['user', 'category', 'title', 'is_read', 'created_at']
    list_filter = ['category', 'is_read', 'created_at']
    search_fields = ['user__username', 'user__email', 'title', 'body']
    readonly_fields = ['created_at', 'read_at']


@admin.register(NotificationBroadcast)
class NotificationBroadcastAdmin(admin.ModelAdmin):
    list_display = ['id', 'created_by', 'recipient_count', 'created_at']
    search_fields = ['title', 'body', 'created_by__username', 'created_by__email']
    readonly_fields = ['created_at']
