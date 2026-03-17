from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import User


class RegistrationTests(TestCase):
    def test_register_uses_unified_account_role(self):
        session = self.client.session
        session['verification_code'] = '123456'
        session['verification_email'] = 'creator@example.com'
        session['code_sent_at'] = timezone.now().isoformat()
        session.save()

        response = self.client.post(
            reverse('accounts:register'),
            {
                'email': 'creator@example.com',
                'verification_code': '123456',
                'username': 'creator1',
                'password': 'safe-password-123',
                'password_confirm': 'safe-password-123',
                'role': 'teacher',
            }
        )

        self.assertRedirects(response, reverse('courses:course_list'))
        user = User.objects.get(username='creator1')
        self.assertEqual(user.role, 'student')
        self.assertTrue(user.is_email_verified)

    def test_language_switch_persists_choice_in_session(self):
        response = self.client.post(
            reverse('accounts:set_language'),
            {
                'language': 'en',
                'next': reverse('accounts:login'),
            },
        )

        self.assertRedirects(response, reverse('accounts:login'))
        self.assertEqual(self.client.session['ui_language'], 'en')
