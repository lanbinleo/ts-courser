from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from .services import ensure_notification_templates, mark_notifications_read


@login_required
@require_GET
def notification_list(request):
    ensure_notification_templates()
    notifications = request.user.notifications.select_related('template').order_by('-created_at', '-id')
    return render(request, 'notifications/list.html', {'notifications': notifications})


@login_required
@require_GET
def latest_notifications(request):
    ensure_notification_templates()
    notifications = list(request.user.notifications.select_related('template').order_by('-created_at', '-id')[:6])
    return JsonResponse(
        {
            'unread_count': request.user.notifications.filter(is_read=False).count(),
            'notifications': [
                {
                    'id': item.id,
                    'title': item.title,
                    'body': item.body,
                    'category': item.category,
                    'is_read': item.is_read,
                    'created_at': item.created_at.strftime('%Y-%m-%d %H:%M'),
                }
                for item in notifications
            ],
        }
    )


@login_required
@require_POST
def mark_latest_notifications_read(request):
    mark_notifications_read(user=request.user, limit=6)
    return JsonResponse({'success': True, 'unread_count': request.user.notifications.filter(is_read=False).count()})
