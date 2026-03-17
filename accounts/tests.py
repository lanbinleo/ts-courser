from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from courses.models import Course, Section, SystemConfiguration, Tag
from notifications.models import Notification
from progress.models import CourseEnrollment

from .models import User


class RegistrationTests(TestCase):
    def setUp(self):
        self.config = SystemConfiguration.get_solo()
        self.config.allowed_email_domains = 'school.edu'
        self.config.save()

    def seed_verification_session(self, *, email):
        session = self.client.session
        session['verification_code'] = '123456'
        session['verification_email'] = email
        session['code_sent_at'] = timezone.now().isoformat()
        session.save()

    def test_register_uses_unified_account_role_and_sends_welcome_notification(self):
        session = self.client.session
        session['ui_language'] = 'en'
        session.save()
        self.seed_verification_session(email='creator@school.edu')

        response = self.client.post(
            reverse('accounts:register'),
            {
                'email': 'creator@school.edu',
                'verification_code': '123456',
                'username': 'creator1',
                'display_name': 'Campus Creator',
                'password': 'safe-password-123',
                'password_confirm': 'safe-password-123',
                'role': 'teacher',
            },
        )

        self.assertRedirects(response, reverse('courses:course_list'))
        user = User.objects.get(username='creator1')
        self.assertEqual(user.role, 'student')
        self.assertEqual(user.display_name, 'Campus Creator')
        self.assertEqual(user.preferred_language, 'en')
        self.assertTrue(user.is_email_verified)
        self.assertEqual(user.auth_source, 'local')
        self.assertTrue(
            Notification.objects.filter(
                user=user,
                category='account',
                title='Welcome to TS Notes',
            ).exists()
        )

    def test_language_switch_persists_choice_in_session_and_user_profile(self):
        user = User.objects.create_user(
            username='reader',
            email='reader@school.edu',
            password='safe-password-123',
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse('accounts:set_language'),
            {
                'language': 'en',
                'next': reverse('accounts:login'),
            },
        )

        self.assertRedirects(response, reverse('accounts:login'))
        self.assertEqual(self.client.session['ui_language'], 'en')
        user.refresh_from_db()
        self.assertEqual(user.preferred_language, 'en')

    def test_outlook_registration_mode_keeps_local_registration_and_microsoft_login_visible(self):
        self.config.auth_mode = 'outlook_email_code'
        self.config.allow_email_code_registration = True
        self.config.allow_password_login = True
        self.config.allow_microsoft_oauth_login = True
        self.config.save()
        session = self.client.session
        session['ui_language'] = 'en'
        session.save()

        login_response = self.client.get(reverse('accounts:login'))
        register_response = self.client.get(reverse('accounts:register'))

        self.assertContains(login_response, 'Continue with Microsoft 365')
        self.assertContains(login_response, 'Username')
        self.assertContains(register_response, 'Send Verification Code')
        self.assertContains(register_response, 'Register with Microsoft 365')
        self.assertContains(register_response, 'Allowed domains: school.edu')

    def test_send_verification_code_is_disabled_when_public_email_registration_is_hidden(self):
        self.config.allow_email_code_registration = False
        self.config.save()

        response = self.client.post(reverse('accounts:send_verification_code'), {'email': 'user@school.edu'})

        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {'success': False, 'error': 'Email code registration is currently unavailable.'},
        )

    def test_send_verification_code_is_disabled_in_oauth_mode(self):
        self.config.auth_mode = 'microsoft_oauth'
        self.config.save()

        response = self.client.post(reverse('accounts:send_verification_code'), {'email': 'user@school.edu'})

        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {'success': False, 'error': 'Microsoft OAuth mode does not use email verification codes.'},
        )

    @patch('accounts.views.exchange_code_for_microsoft_profile')
    def test_microsoft_callback_redirects_new_school_user_to_completion_step(self, mocked_exchange):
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

    def test_microsoft_complete_creates_user_with_custom_display_name_and_notification(self):
        session = self.client.session
        session['ui_language'] = 'en'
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
                'display_name': 'Fresh Display',
                'password': 'safe-password-123',
                'password_confirm': 'safe-password-123',
            },
        )

        self.assertRedirects(response, reverse('courses:course_list'))
        user = User.objects.get(email='fresh@school.edu')
        self.assertTrue(user.is_email_verified)
        self.assertEqual(user.auth_source, 'microsoft')
        self.assertEqual(user.microsoft_account_id, 'oid-123')
        self.assertEqual(user.display_name, 'Fresh Display')
        self.assertEqual(user.preferred_language, 'en')
        self.assertTrue(
            Notification.objects.filter(
                user=user,
                category='account',
                title='Welcome to TS Notes',
            ).exists()
        )

    @patch('accounts.views.exchange_code_for_microsoft_profile')
    def test_microsoft_callback_existing_local_user_can_log_in_directly(self, mocked_exchange):
        user = User.objects.create_user(
            username='reader',
            email='reader@school.edu',
            password='safe-password-123',
        )
        mocked_exchange.return_value = {
            'email': 'reader@school.edu',
            'display_name': 'Reader Name',
            'microsoft_account_id': 'oid-321',
        }

        session = self.client.session
        session['microsoft_oauth_state'] = 'state-123'
        session.save()

        response = self.client.get(
            reverse('accounts:microsoft_callback'),
            {'state': 'state-123', 'code': 'code-123'},
        )

        self.assertRedirects(response, reverse('courses:course_list'))
        self.assertNotIn('oauth_profile', self.client.session)
        user.refresh_from_db()
        self.assertTrue(user.is_email_verified)
        self.assertEqual(user.auth_source, 'microsoft')
        self.assertEqual(user.microsoft_account_id, 'oid-321')
        self.assertEqual(user.display_name, 'Reader Name')

    @patch('accounts.views.exchange_code_for_microsoft_profile')
    def test_microsoft_callback_rejects_email_outside_allowed_domain(self, mocked_exchange):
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


class ProfileTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username='owner',
            email='owner@school.edu',
            password='safe-password-123',
            display_name='Owner Display',
            bio='I share revision notes.',
            creator_access_status='approved',
        )
        self.viewer = User.objects.create_user(
            username='viewer',
            email='viewer@school.edu',
            password='safe-password-123',
        )
        self.track_tag = Tag.objects.create(name='A-Level', category='track')
        self.subject_tag = Tag.objects.create(name='Physics', category='subject')
        self.owner.favorite_tags.add(self.track_tag, self.subject_tag)
        self.published_course = Course.objects.create(
            title='Public Notebook',
            description='Shared publicly.',
            creator=self.owner,
            is_published=True,
            review_status='published',
        )
        Section.objects.create(course=self.published_course, title='Week 1', order=0)
        self.learning_course = Course.objects.create(
            title='Learning Notebook',
            description='Learning list item.',
            creator=self.viewer,
            is_published=True,
            review_status='published',
        )
        CourseEnrollment.objects.create(user=self.owner, course=self.learning_course)

    def test_public_user_page_masks_email_and_shows_learning_sections(self):
        self.client.force_login(self.viewer)

        response = self.client.get(reverse('accounts:user_detail', args=[self.owner.username]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Owner Display')
        self.assertContains(response, 'ow***@school.edu')
        self.assertNotContains(response, 'owner@school.edu')
        self.assertContains(response, 'Public Notebook')
        self.assertContains(response, 'Learning Notebook')
        self.assertContains(response, 'A-Level')
        self.assertContains(response, 'Physics')

    def test_own_profile_shows_real_email(self):
        self.client.force_login(self.owner)

        response = self.client.get(reverse('accounts:profile'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'owner@school.edu')
        self.assertContains(response, 'Public Notebook')

    def test_profile_edit_updates_language_and_track_tags(self):
        new_track = Tag.objects.create(name='IB', category='track')
        self.client.force_login(self.owner)

        response = self.client.post(
            reverse('accounts:profile_edit'),
            {
                'display_name': 'Updated Owner',
                'bio': 'Updated bio.',
                'preferred_language': 'en',
                'track_tag_ids': [str(new_track.id)],
            },
        )

        self.assertRedirects(response, reverse('accounts:profile'))
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.display_name, 'Updated Owner')
        self.assertEqual(self.owner.bio, 'Updated bio.')
        self.assertEqual(self.owner.preferred_language, 'en')
        self.assertEqual(self.client.session['ui_language'], 'en')
        self.assertQuerySetEqual(self.owner.preferred_tracks, [new_track], transform=lambda item: item)
        self.assertFalse(self.owner.favorite_tags.filter(category='subject').exists())


class NotificationLanguageTests(TestCase):
    def test_notification_list_uses_user_preferred_language(self):
        user = User.objects.create_user(
            username='reader_en',
            email='reader_en@school.edu',
            password='safe-password-123',
            preferred_language='en',
        )
        Notification.objects.create(user=user, title='Welcome', body='Body', category='system')

        self.client.force_login(user)
        response = self.client.get(reverse('notifications:list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Notifications')
        self.assertContains(response, 'Review updates, system reminders, and admin broadcasts.')
        self.assertContains(response, 'Welcome')
