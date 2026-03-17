from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from courses.models import Course, Episode, Section


class ProgressSecurityTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username='owner',
            email='owner-progress@example.com',
            password='safe-password-123',
        )
        self.outsider = User.objects.create_user(
            username='outsider',
            email='outsider-progress@example.com',
            password='safe-password-123',
        )
        self.draft_course = Course.objects.create(
            title='Draft Notebook',
            description='Private draft',
            creator=self.owner,
            is_published=False,
        )
        section = Section.objects.create(course=self.draft_course, title='Section', order=0)
        self.episode = Episode.objects.create(
            section=section,
            title='Draft Note',
            type='material',
            order=0,
            info_page_content='draft',
        )

    def test_mark_episode_rejects_private_notebook_access(self):
        self.client.force_login(self.outsider)

        response = self.client.post(
            reverse('progress:mark_episode'),
            {'episode_id': self.episode.id, 'is_read': 'true'},
        )

        self.assertEqual(response.status_code, 403)
