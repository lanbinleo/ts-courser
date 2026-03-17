from django.contrib.auth import get_user_model
from django.utils import timezone

from ts_courser.i18n import translate

from .models import Notification, NotificationBroadcast, NotificationTemplate


User = get_user_model()


class SafeContext(dict):
    def __missing__(self, key):
        return ''


def ensure_notification_templates():
    NotificationTemplate.ensure_defaults()


def render_text(template, context):
    return template.format_map(SafeContext(context or {}))


def get_template_by_key(key):
    ensure_notification_templates()
    return NotificationTemplate.objects.get(key=key)


def send_notification(*, user, key=None, template=None, context=None, category=None, title=None, body=None):
    ensure_notification_templates()

    template_obj = template or (get_template_by_key(key) if key else None)
    payload = context or {}
    final_title = title
    final_body = body
    final_category = category or 'system'

    if template_obj is not None:
        final_title = final_title or render_text(template_obj.title_template, payload)
        final_body = final_body or render_text(template_obj.body_template, payload)
        final_category = category or template_obj.category

    return Notification.objects.create(
        user=user,
        template=template_obj,
        category=final_category,
        title=final_title or '',
        body=final_body or '',
        context=payload,
    )


def send_localized_notification(*, user, title_key, body_key, context=None, category='system'):
    payload = context or {}
    language = getattr(user, 'preferred_language', 'zh-hans') or 'zh-hans'
    return send_notification(
        user=user,
        category=category,
        title=translate(language, title_key, **payload),
        body=translate(language, body_key, **payload),
        context=payload,
    )


def send_notification_to_users(*, users, key=None, template=None, context=None, category=None, title=None, body=None):
    recipients = list(users)
    for user in recipients:
        send_notification(
            user=user,
            key=key,
            template=template,
            context=context,
            category=category,
            title=title,
            body=body,
        )
    return len(recipients)


def notify_admins(*, key, context):
    users = User.objects.filter(is_staff=True).order_by('id')
    return send_notification_to_users(users=users, key=key, context=context)


def mark_notifications_read(*, user, limit=None):
    queryset = user.notifications.filter(is_read=False).order_by('-created_at', '-id')
    if limit:
        unread_ids = list(queryset.values_list('id', flat=True)[:limit])
        queryset = user.notifications.filter(id__in=unread_ids, is_read=False)
    queryset.update(is_read=True, read_at=timezone.now())


def build_union_recipient_queryset(filters):
    combined = User.objects.none()

    id_from = filters.get('id_from')
    id_to = filters.get('id_to')
    if id_from or id_to:
        queryset = User.objects.all()
        if id_from:
            queryset = queryset.filter(id__gte=id_from)
        if id_to:
            queryset = queryset.filter(id__lte=id_to)
        combined = combined | queryset

    email_terms = [term.strip() for term in (filters.get('email_contains') or []) if term.strip()]
    for term in email_terms:
        combined = combined | User.objects.filter(email__icontains=term)

    email_regex = (filters.get('email_regex') or '').strip()
    if email_regex:
        combined = combined | User.objects.filter(email__regex=email_regex)

    roles = [value for value in (filters.get('roles') or []) if value]
    if roles:
        combined = combined | User.objects.filter(role__in=roles)

    creator_statuses = [value for value in (filters.get('creator_statuses') or []) if value]
    if creator_statuses:
        combined = combined | User.objects.filter(creator_access_status__in=creator_statuses)

    moderation_statuses = [value for value in (filters.get('moderation_statuses') or []) if value]
    if moderation_statuses:
        combined = combined | User.objects.filter(moderation_status__in=moderation_statuses)

    favorite_tag_ids = [value for value in (filters.get('favorite_tag_ids') or []) if value]
    if favorite_tag_ids:
        combined = combined | User.objects.filter(favorite_tags__id__in=favorite_tag_ids)

    return combined.distinct().order_by('id')


def create_broadcast(*, created_by, users, title, body, filters, template=None):
    recipient_count = send_notification_to_users(
        users=users,
        template=template,
        key='admin_broadcast' if template is None else None,
        context={'title': title, 'body': body},
        category='broadcast',
        title=title,
        body=body,
    )
    return NotificationBroadcast.objects.create(
        created_by=created_by,
        template=template,
        title=title,
        body=body,
        filter_spec=filters,
        recipient_count=recipient_count,
    )
