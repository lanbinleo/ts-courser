from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from courses.models import Course


class CreatorCenterTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username='owner',
            email='owner-creator@example.com',
            password='safe-password-123',
        )
        self.other_user = User.objects.create_user(
            username='other',
            email='other-creator@example.com',
            password='safe-password-123',
        )
        self.admin = User.objects.create_user(
            username='admin',
            email='admin@example.com',
            password='safe-password-123',
            role='admin',
            is_staff=True,
        )

        self.owner_course = Course.objects.create(
            title='Owner Notebook',
            description='Owned by the first creator',
            creator=self.owner,
            is_published=True,
        )
        self.other_course = Course.objects.create(
            title='Other Notebook',
            description='Owned by someone else',
            creator=self.other_user,
            is_published=False,
        )

    def test_creator_center_lists_only_own_notebooks_for_regular_user(self):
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

    def test_user_cannot_edit_someone_elses_notebook(self):
        self.client.force_login(self.other_user)

        response = self.client.get(reverse('creator:notebook_edit', args=[self.owner_course.id]))

        self.assertEqual(response.status_code, 403)

    def test_any_logged_in_user_can_create_notebook(self):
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
        self.assertRedirects(response, reverse('creator:notebook_edit', args=[created.id]))
