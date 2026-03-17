from django.contrib import admin

from .models import Announcement, Course, Episode, NoteDraft, Section, SystemConfiguration, Tag


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ['title', 'is_active', 'updated_at']
    list_filter = ['is_active', 'updated_at']
    search_fields = ['title', 'body']


@admin.register(SystemConfiguration)
class SystemConfigurationAdmin(admin.ModelAdmin):
    list_display = ['singleton_key', 'auth_mode', 'creator_applications_open', 'uploads_enabled', 'review_required_for_untrusted']
    readonly_fields = ['singleton_key']


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'created_at']
    list_filter = ['category']
    search_fields = ['name']


class SectionInline(admin.TabularInline):
    model = Section
    extra = 1
    fields = ['title', 'order']


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ['title', 'creator', 'review_status', 'is_published', 'created_at']
    list_filter = ['review_status', 'is_published', 'created_at', 'tags']
    search_fields = ['title', 'description']
    filter_horizontal = ['tags']
    inlines = [SectionInline]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.creator = request.user
        super().save_model(request, obj, form, change)


class EpisodeInline(admin.TabularInline):
    model = Episode
    extra = 1
    fields = ['title', 'type', 'order', 'info_page_content', 'content_pdf', 'answer_pdf']


@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):
    list_display = ['title', 'course', 'order', 'created_at']
    list_filter = ['course']
    search_fields = ['title']
    inlines = [EpisodeInline]


@admin.register(Episode)
class EpisodeAdmin(admin.ModelAdmin):
    list_display = ['title', 'section', 'type', 'review_status', 'order', 'has_content', 'created_at']
    list_filter = ['type', 'review_status', 'section__course']
    search_fields = ['title', 'section__title']
    readonly_fields = ['created_at', 'updated_at']


@admin.register(NoteDraft)
class NoteDraftAdmin(admin.ModelAdmin):
    list_display = ['episode', 'review_status', 'updated_at']
    list_filter = ['review_status', 'updated_at']
    search_fields = ['episode__title', 'title', 'info_page_content']
