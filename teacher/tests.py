from django.test import TestCase
from django.urls import reverse

from accounts.models import CreatorApplication, User
from courses.models import Course, Episode, NoteDraft, Section


class CreatorCenterTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username='owner',
            email='owner-creator@example.com',
            password='safe-password-123',
            creator_access_status='approved',
        )
        self.other_user = User.objects.create_user(
            username='other',
            email='other-creator@example.com',
            password='safe-password-123',
            creator_access_status='approved',
        )
        self.reader = User.objects.create_user(
            username='reader',
            email='reader@example.com',
            password='safe-password-123',
            creator_access_status='none',
        )
        self.admin = User.objects.create_user(
            username='admin',
            email='admin@example.com',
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

    def test_admin_can_see_all_notebooks_in_creator_center(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse('creator:dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Owner Notebook')
        self.assertContains(response, 'Other Notebook')
        self.assertContains(response, reverse('creator:admin_dashboard'))

    def test_reader_sees_application_state_in_creator_center(self):
        self.client.force_login(self.reader)

        response = self.client.get(reverse('creator:dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '提交申请')
        self.assertContains(response, '最低字数')
        self.assertNotContains(response, 'Owner Notebook')

    def test_rejected_creator_application_shows_review_note(self):
        CreatorApplication.objects.create(
            user=self.reader,
            statement='I want to help with chemistry notes for the next exam season.',
            status='rejected',
            review_note='Please explain what subjects you want to cover first.',
        )
        self.reader.creator_access_status = 'rejected'
        self.reader.save(update_fields=['creator_access_status'])
        self.client.force_login(self.reader)

        response = self.client.get(reverse('creator:dashboard'))

        self.assertContains(response, 'Please explain what subjects you want to cover first.')

    def test_creator_application_submission_sets_pending_status(self):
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

    def test_approved_creator_creates_hidden_notebook_by_default(self):
        self.client.force_login(self.other_user)

        response = self.client.post(
            reverse('creator:notebook_create'),
            {
                'title': 'Fresh Notebook',
                'description': 'Created from creator center',
            },
        )

        created = Course.objects.get(title='Fresh Notebook')
        self.assertEqual(created.creator, self.other_user)
        self.assertFalse(created.is_published)
        self.assertEqual(created.review_status, 'draft')
        self.assertRedirects(response, reverse('creator:notebook_edit', args=[created.id]))

    def test_publish_requested_notebook_enters_review(self):
        self.client.force_login(self.other_user)

        self.client.post(
            reverse('creator:notebook_create'),
            {
                'title': 'Ready Notebook',
                'description': 'Prepared for publication',
                'publish_requested': 'on',
            },
        )

        created = Course.objects.get(title='Ready Notebook')
        self.assertTrue(created.is_published)
        self.assertEqual(created.review_status, 'pending')

    def test_user_cannot_edit_someone_elses_notebook(self):
        self.client.force_login(self.other_user)

        response = self.client.get(reverse('creator:notebook_edit', args=[self.owner_course.id]))

        self.assertEqual(response.status_code, 403)

    def test_regular_user_navigation_does_not_show_admin_link(self):
        self.client.force_login(self.owner)

        response = self.client.get(reverse('creator:dashboard'))

        self.assertNotContains(response, reverse('admin:index'))
        self.assertNotContains(response, reverse('creator:admin_dashboard'))

    def test_note_editor_includes_internal_note_suggestions(self):
        section = Section.objects.create(course=self.owner_course, title='Week 1', order=0)
        note = Episode.objects.create(
            section=section,
            title='Main Note',
            type='material',
            order=0,
            review_status='published',
        )
        Episode.objects.create(section=section, title='Quiz Review', type='quiz', order=1, review_status='draft')
        self.client.force_login(self.owner)

        response = self.client.get(reverse('creator:note_edit', args=[note.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'noteSuggestionsData')
        self.assertContains(response, 'Quiz Review')

    def test_notebook_editor_shows_add_quiz_action(self):
        Section.objects.create(course=self.owner_course, title='Week 1', order=0)
        self.client.force_login(self.owner)

        response = self.client.get(reverse('creator:notebook_edit', args=[self.owner_course.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '添加 Quiz')

    def test_save_draft_keeps_published_note_unchanged(self):
        self.owner.is_trusted_creator = True
        self.owner.save(update_fields=['is_trusted_creator'])
        section = Section.objects.create(course=self.owner_course, title='Week 1', order=0)
        note = Episode.objects.create(
            section=section,
            title='Main Note',
            type='material',
            order=0,
            review_status='published',
            info_page_content='public content',
        )
        self.client.force_login(self.owner)

        response = self.client.post(
            reverse('creator:note_edit', args=[note.id]),
            {
                'title': 'Main Note',
                'type': 'material',
                'order': 0,
                'info_page_content': 'draft content',
                'action': 'save_draft',
            },
        )

        note.refresh_from_db()
        draft = NoteDraft.objects.get(episode=note)
        self.assertRedirects(response, reverse('creator:note_edit', args=[note.id]))
        self.assertEqual(note.info_page_content, 'public content')
        self.assertEqual(draft.info_page_content, 'draft content')
        self.assertEqual(draft.review_status, 'draft')

    def test_publish_publishes_immediately_for_trusted_creator(self):
        self.owner.is_trusted_creator = True
        self.owner.save(update_fields=['is_trusted_creator'])
        section = Section.objects.create(course=self.owner_course, title='Week 1', order=0)
        note = Episode.objects.create(
            section=section,
            title='Main Note',
            type='material',
            order=0,
            review_status='draft',
        )
        self.client.force_login(self.owner)

        self.client.post(
            reverse('creator:note_edit', args=[note.id]),
            {
                'title': 'Published Draft',
                'type': 'material',
                'order': 0,
                'info_page_content': 'published content',
                'action': 'publish',
            },
        )

        note.refresh_from_db()
        self.assertEqual(note.review_status, 'published')
        self.assertEqual(note.info_page_content, 'published content')
