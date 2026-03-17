from django.utils import timezone

from .i18n import DEFAULT_UI_LANGUAGE, UI_TRANSLATIONS


class UILanguageMiddleware:
    """Lightweight session-based UI language selection."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user_language = None
        if getattr(request, 'user', None) and request.user.is_authenticated:
            user_language = getattr(request.user, 'preferred_language', None)
        selected = request.GET.get('lang') or request.session.get('ui_language') or user_language or DEFAULT_UI_LANGUAGE
        if selected not in UI_TRANSLATIONS:
            selected = DEFAULT_UI_LANGUAGE
        request.ui_language = selected
        request.session['ui_language'] = selected
        return self.get_response(request)


class ActiveUserMiddleware:
    """Persist a lightweight last-seen timestamp without Redis."""

    SESSION_KEY = 'last_presence_write_at'

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if getattr(user, 'is_authenticated', False):
            now = timezone.now()
            last_written = request.session.get(self.SESSION_KEY)
            should_write = True

            if last_written:
                try:
                    should_write = now - timezone.datetime.fromisoformat(last_written) >= timezone.timedelta(minutes=5)
                except ValueError:
                    should_write = True

            if should_write:
                user.last_seen_at = now
                user.save(update_fields=['last_seen_at'])
                request.session[self.SESSION_KEY] = now.isoformat()

        return self.get_response(request)
