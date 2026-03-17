"""Custom context processors for the project."""

from django.conf import settings

from .i18n import UI_TRANSLATIONS, build_ui_text, get_ui_language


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
