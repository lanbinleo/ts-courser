from .i18n import DEFAULT_UI_LANGUAGE, UI_TRANSLATIONS


class UILanguageMiddleware:
    """Lightweight session-based UI language selection."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        selected = request.GET.get('lang') or request.session.get('ui_language') or DEFAULT_UI_LANGUAGE
        if selected not in UI_TRANSLATIONS:
            selected = DEFAULT_UI_LANGUAGE
        request.ui_language = selected
        request.session['ui_language'] = selected
        return self.get_response(request)
