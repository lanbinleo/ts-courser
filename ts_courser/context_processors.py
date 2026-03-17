"""Custom context processors for the project."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from courses.models import SystemConfiguration
from notifications.models import NotificationTemplate
from .i18n import UI_TRANSLATIONS, build_ui_text, get_ui_language


User = get_user_model()


def version_context(request):
    """Add shared metadata and UI translations to all templates."""
    language = get_ui_language(request)
    return {
        'VERSION': settings.VERSION,
        'UI_LANGUAGE': language,
        'UI_TEXT': build_ui_text(language),
        'UI_LANGUAGE_OPTIONS': [
            {'code': code, 'label': build_ui_text(language).get(f'language_{code.replace("-", "_")}', code)}
            for code in UI_TRANSLATIONS.keys()
        ],
    }


def platform_context(request):
    config = SystemConfiguration.get_solo()
    NotificationTemplate.ensure_defaults()

    unread_count = 0
    if getattr(request, 'user', None) and request.user.is_authenticated:
        unread_count = request.user.notifications.filter(is_read=False).count()

    active_users_count = 0
    if config.presence_window_minutes > 0:
        active_users_count = User.objects.filter(
            last_seen_at__gte=timezone.now() - timezone.timedelta(minutes=config.presence_window_minutes)
        ).count()

    return {
        'SYSTEM_CONFIG': config,
        'AUTH_MODE': config.auth_mode,
        'UNREAD_NOTIFICATION_COUNT': unread_count,
        'ACTIVE_USERS_COUNT': active_users_count,
    }
