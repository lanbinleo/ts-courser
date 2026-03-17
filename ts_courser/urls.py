"""
URL configuration for ts_courser project.
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('notebooks/', include('courses.urls')),
    path('notifications/', include('notifications.urls')),
    path('api/', include('progress.urls')),
    path('creator/', include('teacher.urls')),
    path('', RedirectView.as_view(url='/notebooks/', permanent=False)),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
