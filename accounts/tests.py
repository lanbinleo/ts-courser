from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from courses.models import SystemConfiguration

from .models import User


class RegistrationTests(TestCase):
    def setUp(self):
        self.config = SystemConfiguration.get_solo()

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
            },
        )

        self.assertRedirects(response, reverse('courses:course_list'))
        user = User.objects.get(username='creator1')
        self.assertEqual(user.role, 'student')
        self.assertTrue(user.is_email_verified)
        self.assertEqual(user.auth_source, 'local')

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

    def test_oauth_mode_register_page_shows_microsoft_entry(self):
        self.config.auth_mode = 'microsoft_oauth'
        self.config.allowed_email_domains = 'school.edu'
        self.config.save()

        response = self.client.get(reverse('accounts:register'))

        self.assertContains(response, 'Microsoft 365')
        self.assertContains(response, reverse('accounts:microsoft_login'))
        self.assertNotContains(response, 'Send Verification Code')

    def test_send_verification_code_is_disabled_in_oauth_mode(self):
        self.config.auth_mode = 'microsoft_oauth'
        self.config.save()

        response = self.client.post(reverse('accounts:send_verification_code'), {'email': 'user@school.edu'})

        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(response.content, {'success': False, 'error': 'Microsoft OAuth mode does not use email verification codes.'})

    @patch('accounts.views.exchange_code_for_microsoft_profile')
    def test_microsoft_callback_redirects_new_school_user_to_completion_step(self, mocked_exchange):
        self.config.auth_mode = 'microsoft_oauth'
        self.config.allowed_email_domains = 'school.edu'
        self.config.microsoft_tenant_id = 'organizations'
        self.config.microsoft_client_id = 'client-id'
        self.config.microsoft_client_secret = 'client-secret'
        self.config.save()
        mocked_exchange.return_value = {
            'email': 'fresh@school.edu',
            'display_name': 'Fresh User',
            'microsoft_account_id': 'oid-123',
        }

        session = self.client.session
        session['microsoft_oauth_state'] = 'state-123'
        session.save()

        response = self.client.get(
            reverse('accounts:microsoft_callback'),
            {'state': 'state-123', 'code': 'code-123'},
        )

        self.assertRedirects(response, reverse('accounts:microsoft_complete'))
        self.assertEqual(self.client.session['oauth_profile']['email'], 'fresh@school.edu')

    def test_microsoft_complete_creates_user_with_verified_school_email(self):
        self.config.auth_mode = 'microsoft_oauth'
        self.config.allowed_email_domains = 'school.edu'
        self.config.save()

        session = self.client.session
        session['oauth_profile'] = {
            'email': 'fresh@school.edu',
            'display_name': 'Fresh User',
            'microsoft_account_id': 'oid-123',
        }
        session.save()

        response = self.client.post(
            reverse('accounts:microsoft_complete'),
            {
                'username': 'freshuser',
                'password': 'safe-password-123',
                'password_confirm': 'safe-password-123',
            },
        )

        self.assertRedirects(response, reverse('courses:course_list'))
        user = User.objects.get(email='fresh@school.edu')
        self.assertTrue(user.is_email_verified)
        self.assertEqual(user.auth_source, 'microsoft')
        self.assertEqual(user.microsoft_account_id, 'oid-123')

    @patch('accounts.views.exchange_code_for_microsoft_profile')
    def test_microsoft_callback_rejects_email_outside_allowed_domain(self, mocked_exchange):
        self.config.auth_mode = 'microsoft_oauth'
        self.config.allowed_email_domains = 'school.edu'
        self.config.microsoft_tenant_id = 'organizations'
        self.config.microsoft_client_id = 'client-id'
        self.config.microsoft_client_secret = 'client-secret'
        self.config.save()
        mocked_exchange.return_value = {
            'email': 'outsider@example.com',
            'display_name': 'Outside User',
            'microsoft_account_id': 'oid-123',
        }

        session = self.client.session
        session['microsoft_oauth_state'] = 'state-123'
        session.save()

        response = self.client.get(
            reverse('accounts:microsoft_callback'),
            {'state': 'state-123', 'code': 'code-123'},
            follow=True,
        )

        self.assertRedirects(response, reverse('accounts:login'))
        self.assertFalse(User.objects.filter(email='outsider@example.com').exists())

    @patch('accounts.views.send_verification_email')
    def test_outlook_verification_mode_uses_email_sender(self, mocked_sender):
        self.config.auth_mode = 'outlook_email_code'
        self.config.allowed_email_domains = 'school.edu'
        self.config.outlook_smtp_username = 'mailer@school.edu'
        self.config.outlook_smtp_password = 'password'
        self.config.outlook_from_email = 'mailer@school.edu'
        self.config.save()

        response = self.client.post(reverse('accounts:send_verification_code'), {'email': 'reader@school.edu'})

        self.assertEqual(response.status_code, 200)
        mocked_sender.assert_called_once()
