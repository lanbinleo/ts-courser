from django.test import TestCase
from django.urls import reverse

from accounts.models import CreatorApplication, User
from courses.models import Course, Episode, NoteDraft, Section, Tag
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
