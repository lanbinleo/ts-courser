from django.test import TestCase
from django.urls import reverse

from accounts.models import CreatorApplication, User
from courses.models import Course, Episode, NoteDraft, Section, SystemConfiguration, Tag
from notifications.models import Notification, NotificationBroadcast


class CreatorCenterTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username='owner',
            email='owner-creator@school.edu',
            password='safe-password-123',
            creator_access_status='approved',
        )
        self.other_user = User.objects.create_user(
            username='other',
            email='other-creator@school.edu',
            password='safe-password-123',
            creator_access_status='approved',
        )
        self.reader = User.objects.create_user(
            username='reader',
            email='reader@school.edu',
            password='safe-password-123',
            creator_access_status='none',
        )
        self.admin = User.objects.create_user(
            username='admin',
            email='admin@school.edu',
            password='safe-password-123',
            role='admin',
            is_staff=True,
            creator_access_status='approved',
        )

        self.owner_course = Course.objects.create(
            title='Owner Notebook',
            description='Owned by the first creator',
            creator=self.owner,
            is_published=True,
            review_status='published',
        )
        self.other_course = Course.objects.create(
            title='Other Notebook',
            description='Owned by someone else',
            creator=self.other_user,
            is_published=False,
            review_status='draft',
        )

    def test_creator_center_lists_only_own_notebooks_for_regular_creator(self):
        self.client.force_login(self.owner)

        response = self.client.get(reverse('creator:dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Owner Notebook')
        self.assertNotContains(response, 'Other Notebook')

    def test_admin_dashboard_uses_tab_navigation(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse('creator:admin_dashboard'))

        self.assertContains(response, '认证与配置')
        self.assertContains(response, '审核队列')
        self.assertContains(response, '用户管理')
        self.assertContains(response, '站内信')

    def test_configuration_update_persists_auth_entry_flags(self):
        self.client.force_login(self.admin)
        config = SystemConfiguration.get_solo()

        response = self.client.post(
            reverse('creator:configuration_update'),
            {
                'creator_applications_open': 'on',
                'uploads_enabled': 'on',
                'review_required_for_untrusted': 'on',
                'max_markdown_length': str(config.max_markdown_length),
                'max_image_upload_mb': str(config.max_image_upload_mb),
                'upload_rate_limit_per_minute': str(config.upload_rate_limit_per_minute),
                'write_rate_limit_per_minute': str(config.write_rate_limit_per_minute),
                'verification_rate_limit_per_hour': str(config.verification_rate_limit_per_hour),
                'verification_code_ttl_minutes': str(config.verification_code_ttl_minutes),
                'presence_window_minutes': str(config.presence_window_minutes),
                'auth_mode': 'outlook_email_code',
                'allow_email_code_registration': 'on',
                'allow_microsoft_oauth_login': 'on',
                'allowed_email_domains': 'school.edu',
                'outlook_smtp_host': config.outlook_smtp_host,
                'outlook_smtp_port': str(config.outlook_smtp_port),
                'outlook_smtp_username': '',
                'outlook_smtp_password': '',
                'outlook_from_email': '',
                'outlook_from_name': '',
                'microsoft_tenant_id': '',
                'microsoft_client_id': '',
                'microsoft_client_secret': '',
                'microsoft_redirect_uri': '',
                'microsoft_scope': config.microsoft_scope,
            },
        )

        self.assertRedirects(response, f"{reverse('creator:admin_dashboard')}?tab=configuration")
        config.refresh_from_db()
        self.assertEqual(config.auth_mode, 'outlook_email_code')
        self.assertTrue(config.allow_email_code_registration)
        self.assertFalse(config.allow_password_login)
        self.assertTrue(config.allow_microsoft_oauth_login)
        self.assertEqual(config.allowed_email_domains, 'school.edu')

    def test_creator_application_submission_sets_pending_status_and_notifies_admin(self):
        self.client.force_login(self.reader)

        response = self.client.post(
            reverse('creator:application_submit'),
            {'statement': 'I want to share calculus notes and quiz explanations for classmates.'},
        )

        self.reader.refresh_from_db()
        application = CreatorApplication.objects.get(user=self.reader)
        self.assertRedirects(response, reverse('creator:dashboard'))
        self.assertEqual(self.reader.creator_access_status, 'pending')
        self.assertEqual(application.status, 'pending')
        self.assertTrue(Notification.objects.filter(user=self.admin, title__contains='创作者申请').exists())

    def test_notebook_review_approval_sends_notification_to_creator(self):
        self.other_course.review_status = 'pending'
        self.other_course.is_published = True
        self.other_course.save(update_fields=['review_status', 'is_published'])
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse('creator:notebook_review_action', args=[self.other_course.id]),
            {'action': 'approve', 'review_note': 'Looks good'},
        )

        self.assertRedirects(response, f"{reverse('creator:admin_dashboard')}?tab=reviews")
        self.assertTrue(Notification.objects.filter(user=self.other_user, title__contains='已通过审核').exists())

    def test_note_review_approval_sends_notification_to_creator(self):
        section = Section.objects.create(course=self.owner_course, title='Week 1', order=0)
        episode = Episode.objects.create(
            section=section,
            title='Draft Note',
            type='material',
            order=0,
            review_status='draft',
        )
        draft = NoteDraft.objects.create(
            episode=episode,
            title='Draft Note',
            type='material',
            order=0,
            info_page_content='content',
            review_status='pending',
        )
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse('creator:note_review_action', args=[draft.id]),
            {'action': 'approve', 'review_note': 'Approved'},
        )

        self.assertRedirects(response, f"{reverse('creator:admin_dashboard')}?tab=reviews")
        self.assertTrue(Notification.objects.filter(user=self.owner, title__contains='笔记').exists())

    def test_broadcast_union_filters_deduplicate_recipients(self):
        tag = Tag.objects.create(name='Math', category='subject')
        self.owner.favorite_tags.add(tag)
        self.other_user.favorite_tags.add(tag)
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse('creator:notification_broadcast_create'),
            {
                'id_from': str(self.owner.id),
                'id_to': str(self.owner.id),
                'email_contains': 'other-creator',
                'favorite_tag_ids': [str(tag.id)],
                'title': 'Exam Week',
                'body': 'Please review the latest notebook guidelines.',
            },
        )

        self.assertRedirects(response, f"{reverse('creator:admin_dashboard')}?tab=notifications")
        broadcast = NotificationBroadcast.objects.get()
        self.assertEqual(broadcast.recipient_count, 2)
        self.assertEqual(Notification.objects.filter(title='Exam Week').count(), 2)

    def test_reader_sees_application_state_in_creator_center(self):
        self.client.force_login(self.reader)

        response = self.client.get(reverse('creator:dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '提交申请')
        self.assertContains(response, '最低字数')
        self.assertNotContains(response, 'Owner Notebook')

    def test_note_editor_preview_panel_has_scroll_height_cap(self):
        section = Section.objects.create(course=self.owner_course, title='Week 1', order=0)
        episode = Episode.objects.create(
            section=section,
            title='Long Note',
            type='material',
            order=0,
            review_status='draft',
        )
        self.client.force_login(self.owner)

        response = self.client.get(reverse('creator:note_edit', args=[episode.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'max-height: 70vh;')
        self.assertContains(response, 'overflow-y: auto;')
