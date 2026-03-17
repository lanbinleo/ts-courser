from django.contrib.auth.models import AbstractUser
from django.db import models
import os


class User(AbstractUser):
    """
    Custom user model for the notebook-sharing platform.
    Legacy role fields are retained for compatibility while all
    authenticated users can create content in Alpha.
    """

    ROLE_CHOICES = [
        ('student', 'Student'),
        ('teacher', 'Teacher'),
        ('admin', 'Admin'),
    ]
    LANGUAGE_CHOICES = [
        ('zh-hans', 'Simplified Chinese'),
        ('en', 'English'),
    ]

    email = models.EmailField(unique=True, help_text='Email address for login')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='student')
    is_verified_teacher = models.BooleanField(
        default=False,
        help_text='Whether this teacher has been verified by an admin',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    display_name = models.CharField(max_length=100, blank=True, help_text='Display name shown to other users')
    bio = models.TextField(max_length=500, blank=True, help_text='Personal bio or introduction')
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True, help_text='User profile avatar')
    favorite_tags = models.ManyToManyField(
        'courses.Tag',
        blank=True,
        related_name='favorited_by',
        help_text='User preferred learning directions such as tracks.',
    )
    preferred_language = models.CharField(max_length=10, choices=LANGUAGE_CHOICES, default='zh-hans')

    email_verification_code = models.CharField(max_length=6, blank=True, help_text='6-digit verification code')
    email_verification_sent_at = models.DateTimeField(null=True, blank=True, help_text='When verification code was sent')
    is_email_verified = models.BooleanField(default=False, help_text='Whether email has been verified')
    creator_access_status = models.CharField(
        max_length=12,
        choices=[
            ('none', 'No Access'),
            ('pending', 'Pending'),
            ('approved', 'Approved'),
            ('rejected', 'Rejected'),
        ],
        default='none',
        help_text='Whether the user can access creator features.',
    )
    moderation_status = models.CharField(
        max_length=12,
        choices=[
            ('normal', 'Normal'),
            ('warning', 'Warning'),
            ('restricted', 'Restricted'),
        ],
        default='normal',
        help_text='Moderation state for platform safety.',
    )
    is_trusted_creator = models.BooleanField(default=False, help_text='Trusted creators can publish without manual review.')
    can_upload_files = models.BooleanField(default=True, help_text='Whether this user can upload files.')
    auth_source = models.CharField(
        max_length=16,
        choices=[
            ('local', 'Local'),
            ('microsoft', 'Microsoft 365'),
        ],
        default='local',
        help_text='Primary identity verification source for this account.',
    )
    microsoft_account_id = models.CharField(max_length=255, blank=True, help_text='Microsoft Entra object ID.')
    last_seen_at = models.DateTimeField(null=True, blank=True, help_text='Most recent lightweight activity timestamp.')

    def __str__(self):
        return f"{self.username} ({self.role})"

    @property
    def is_student(self):
        return self.role == 'student'

    @property
    def is_creator(self):
        return self.can_create_notebooks

    @property
    def is_teacher(self):
        return self.role == 'teacher' and self.is_verified_teacher

    @property
    def is_admin(self):
        return self.role == 'admin' or self.is_staff

    @property
    def can_create_notebooks(self):
        return self.is_authenticated and self.creator_access_status == 'approved' and self.moderation_status != 'restricted'

    @property
    def requires_review(self):
        return not (self.is_admin or self.is_trusted_creator)

    @property
    def get_display_name(self):
        return self.display_name if self.display_name else self.username

    @property
    def preferred_tracks(self):
        return self.favorite_tags.filter(category='track').order_by('name')

    @property
    def preferred_subjects(self):
        return self.favorite_tags.exclude(category='track').order_by('category', 'name')

    def get_avatar_url(self):
        if self.avatar:
            return self.avatar.url
        return '/static/images/default-avatar.png'

    def delete_old_avatar(self):
        if self.avatar and os.path.isfile(self.avatar.path):
            os.remove(self.avatar.path)


class CreatorApplication(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('withdrawn', 'Withdrawn'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='creator_applications')
    statement = models.TextField(max_length=2000)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='pending')
    review_note = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_creator_applications',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} - {self.status}"
