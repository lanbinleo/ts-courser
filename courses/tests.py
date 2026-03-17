from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from .models import Announcement, Course, Episode, Section


class NotebookAccessTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username='owner',
            email='owner@example.com',
            password='safe-password-123',
            creator_access_status='approved',
        )
        self.viewer = User.objects.create_user(
            username='viewer',
            email='viewer@example.com',
            password='safe-password-123',
        )

        self.published_course = Course.objects.create(
            title='Published Notebook',
            description='Visible to everyone',
            creator=self.owner,
            is_published=True,
            review_status='published',
        )
        published_section = Section.objects.create(course=self.published_course, title='Week 1', order=0)
        self.published_episode = Episode.objects.create(
            section=published_section,
            title='Published Note',
            type='material',
            order=0,
            review_status='published',
            info_page_content='<script>alert("x")</script>\n# Safe Heading',
        )

        self.draft_course = Course.objects.create(
            title='Private Draft Notebook',
            description='Only owner can see this',
            creator=self.owner,
            is_published=False,
            review_status='draft',
        )
        draft_section = Section.objects.create(course=self.draft_course, title='Drafts', order=0)
        Episode.objects.create(
            section=draft_section,
            title='Hidden Note',
            type='material',
            order=0,
            review_status='draft',
            info_page_content='Secret',
        )
        Announcement.objects.create(
            title='Exam Week',
            body='Upload your best review notes this week.',
            is_active=True,
        )

    def test_library_only_shows_published_notebooks(self):
        self.client.force_login(self.viewer)

        response = self.client.get(reverse('courses:course_list'))

        self.assertContains(response, 'Published Notebook')
        self.assertNotContains(response, 'Private Draft Notebook')
        self.assertContains(response, 'Exam Week')
        self.assertContains(response, reverse('accounts:user_detail', args=[self.owner.username]))
        self.assertContains(response, 'bi-journal-bookmark-fill')
        self.assertContains(response, '当前在线')

    def test_library_respects_lightweight_i18n_choice(self):
        session = self.client.session
        session['ui_language'] = 'en'
        session.save()
        self.client.force_login(self.viewer)

        response = self.client.get(reverse('courses:course_list'))

        self.assertContains(response, 'Notebook Library')

    def test_owner_can_view_draft_notebook_overview(self):
        self.client.force_login(self.owner)

        response = self.client.get(reverse('courses:course_overview', args=[self.draft_course.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Private Draft Notebook')
        self.assertContains(response, reverse('accounts:user_detail', args=[self.owner.username]))
        self.assertContains(response, 'summary-shell')
        self.assertNotContains(response, 'card bg-light')

    def test_non_owner_cannot_view_draft_notebook_overview(self):
        self.client.force_login(self.viewer)

        response = self.client.get(reverse('courses:course_overview', args=[self.draft_course.id]))

        self.assertEqual(response.status_code, 403)

    def test_learning_interface_uses_escaped_markdown_source(self):
        self.client.force_login(self.viewer)

        response = self.client.get(
            reverse('courses:learning_interface_episode', args=[self.published_course.id, self.published_episode.id])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            r"\u0026lt\u003Bscript\u0026gt\u003Balert(\u0026quot\u003Bx\u0026quot\u003B)\u0026lt\u003B/script\u0026gt\u003B",
            html=False,
        )

    def test_quiz_note_is_labeled_in_reader(self):
        self.published_episode.type = 'quiz'
        self.published_episode.save(update_fields=['type'])
        self.client.force_login(self.viewer)

        response = self.client.get(
            reverse('courses:learning_interface_episode', args=[self.published_course.id, self.published_episode.id])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '测验')
        self.assertContains(response, 'TSNoteMarkdown.renderMarkdown')
