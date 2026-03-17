from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import CreatorApplication, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """
    Custom user admin with role and profile fields.
    """
    list_display = ['username', 'email', 'role', 'is_staff', 'is_active', 'created_at']
    list_filter = ['role', 'is_staff', 'is_active', 'is_email_verified', 'creator_access_status', 'moderation_status', 'is_trusted_creator']
    search_fields = ['username', 'email', 'first_name', 'last_name']

    fieldsets = BaseUserAdmin.fieldsets + (
        ('Additional Info', {
            'fields': (
                'role',
                'is_verified_teacher',
                'display_name',
                'bio',
                'avatar',
                'favorite_tags',
                'is_email_verified',
                'creator_access_status',
                'moderation_status',
                'is_trusted_creator',
                'can_upload_files',
                'created_at',
            )
        }),
    )
    readonly_fields = ['created_at']
    filter_horizontal = ['favorite_tags', 'groups', 'user_permissions']


@admin.register(CreatorApplication)
class CreatorApplicationAdmin(admin.ModelAdmin):
    list_display = ['user', 'status', 'created_at', 'reviewed_at']
    list_filter = ['status', 'created_at']
    search_fields = ['user__username', 'user__email', 'statement', 'review_note']
