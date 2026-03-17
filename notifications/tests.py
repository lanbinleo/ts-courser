from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from notifications.models import Notification


class NotificationViewsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='reader',
            email='reader@school.edu',
            password='safe-password-123',
        )
        Notification.objects.create(user=self.user, title='First', body='First body', category='system')
        Notification.objects.create(user=self.user, title='Second', body='Second body', category='review')

    def test_notification_list_renders_messages(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('notifications:list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'First')
        self.assertContains(response, 'Second')

    def test_latest_notifications_returns_unread_count(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('notifications:latest'))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['unread_count'], 2)
        self.assertEqual(len(payload['notifications']), 2)

    def test_mark_latest_read_marks_notifications_read(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse('notifications:mark_latest_read'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.user.notifications.filter(is_read=False).count(), 0)
