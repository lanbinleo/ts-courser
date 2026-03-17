from django.urls import path

from . import views

app_name = 'notifications'

urlpatterns = [
    path('', views.notification_list, name='list'),
    path('latest/', views.latest_notifications, name='latest'),
    path('mark-latest-read/', views.mark_latest_notifications_read, name='mark_latest_read'),
]
