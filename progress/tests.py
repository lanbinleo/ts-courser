from django.test import TestCase
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from io import BytesIO

from PIL import Image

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
            review_status='draft',
        )
        section = Section.objects.create(course=self.draft_course, title='Section', order=0)
        self.episode = Episode.objects.create(
            section=section,
            title='Draft Note',
            type='material',
            order=0,
            review_status='draft',
            info_page_content='draft',
        )

    def test_mark_episode_rejects_private_notebook_access(self):
        self.client.force_login(self.outsider)

        response = self.client.post(
            reverse('progress:mark_episode'),
            {'episode_id': self.episode.id, 'is_read': 'true'},
        )

        self.assertEqual(response.status_code, 403)

    def test_image_upload_endpoint_accepts_pasted_images(self):
        self.client.force_login(self.owner)
        image = Image.new('RGB', (8, 8), color='purple')
        buffer = BytesIO()
        image.save(buffer, format='PNG')
        buffer.seek(0)
        upload = SimpleUploadedFile('paste.png', buffer.read(), content_type='image/png')

        response = self.client.post(reverse('progress:vditor_upload'), {'file[]': upload})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 0)
        uploaded_url = next(iter(response.json()['data']['succMap'].values()))
        self.assertTrue(uploaded_url.startswith('/media/'))

    def test_image_upload_endpoint_rejects_non_images(self):
        self.client.force_login(self.owner)
        upload = SimpleUploadedFile('note.txt', b'not-an-image', content_type='text/plain')

        response = self.client.post(reverse('progress:vditor_upload'), {'file[]': upload})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 1)

    def test_image_upload_endpoint_rejects_users_without_upload_permission(self):
        self.owner.can_upload_files = False
        self.owner.save(update_fields=['can_upload_files'])
        self.client.force_login(self.owner)
        image = Image.new('RGB', (8, 8), color='purple')
        buffer = BytesIO()
        image.save(buffer, format='PNG')
        buffer.seek(0)
        upload = SimpleUploadedFile('paste.png', buffer.read(), content_type='image/png')

        response = self.client.post(reverse('progress:vditor_upload'), {'file[]': upload})

        self.assertEqual(response.status_code, 403)
