from django.urls import path

from . import views

app_name = 'creator'

urlpatterns = [
    path('', views.course_list, name='dashboard'),
    path('applications/submit/', views.creator_application_submit, name='application_submit'),
    path('admin/dashboard/', views.admin_dashboard, name='admin_dashboard'),
    path('admin/applications/<int:application_id>/review/', views.creator_application_review, name='application_review'),
    path('admin/users/<int:user_id>/moderation/', views.user_moderation_update, name='user_moderation_update'),
    path('admin/notebooks/<int:course_id>/review/', views.notebook_review_action, name='notebook_review_action'),
    path('admin/drafts/<int:draft_id>/review/', views.note_review_action, name='note_review_action'),
    path('admin/configuration/', views.configuration_update, name='configuration_update'),
    path('admin/notifications/broadcast/', views.notification_broadcast_create, name='notification_broadcast_create'),
    path('admin/notifications/templates/<int:template_id>/', views.notification_template_update, name='notification_template_update'),
    path('notebooks/create/', views.course_create, name='notebook_create'),
    path('notebooks/<int:course_id>/edit/', views.course_edit, name='notebook_edit'),
    path('sections/create/', views.section_create, name='section_create'),
    path('sections/reorder/', views.section_reorder, name='section_reorder'),
    path('notes/create/', views.episode_create, name='note_create'),
    path('notes/<int:episode_id>/edit/', views.episode_edit, name='note_edit'),
    path('notes/reorder/', views.episode_reorder, name='episode_reorder'),
    path('tags/create/', views.tag_create, name='tag_create'),
]
