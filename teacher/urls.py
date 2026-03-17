from django.urls import path
from . import views

app_name = 'creator'

urlpatterns = [
    path('', views.course_list, name='dashboard'),
    path('notebooks/create/', views.course_create, name='notebook_create'),
    path('notebooks/<int:course_id>/edit/', views.course_edit, name='notebook_edit'),
    path('sections/create/', views.section_create, name='section_create'),
    path('sections/reorder/', views.section_reorder, name='section_reorder'),
    path('notes/create/', views.episode_create, name='note_create'),
    path('notes/<int:episode_id>/edit/', views.episode_edit, name='note_edit'),
    path('notes/reorder/', views.episode_reorder, name='episode_reorder'),
    path('tags/create/', views.tag_create, name='tag_create'),
]
