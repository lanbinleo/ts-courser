from django.db import models
from django.conf import settings
import uuid
import os


class Tag(models.Model):
    """
    Tags for categorizing courses (e.g., AP Calculus, A-Level Physics).
    """
    CATEGORY_CHOICES = [
        ('track', 'Track'),  # e.g., AP, A-Level
        ('subject', 'Subject'),  # e.g., Math, Physics
    ]

    name = models.CharField(max_length=50, unique=True)
    category = models.CharField(max_length=10, choices=CATEGORY_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.category})"

    class Meta:
        ordering = ['category', 'name']
        verbose_name = 'catalog tag'
        verbose_name_plural = 'catalog tags'


class Announcement(models.Model):
    title = models.CharField(max_length=120)
    body = models.TextField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class SystemConfiguration(models.Model):
    singleton_key = models.BooleanField(default=True, unique=True, editable=False)
    creator_applications_open = models.BooleanField(default=True)
    uploads_enabled = models.BooleanField(default=True)
    review_required_for_untrusted = models.BooleanField(default=True)
    max_markdown_length = models.PositiveIntegerField(default=50000)
    max_image_upload_mb = models.PositiveIntegerField(default=10)
    upload_rate_limit_per_minute = models.PositiveIntegerField(default=20)
    write_rate_limit_per_minute = models.PositiveIntegerField(default=30)
    verification_rate_limit_per_hour = models.PositiveIntegerField(default=8)

    def __str__(self):
        return 'System Configuration'

    @classmethod
    def get_solo(cls):
        return cls.objects.get_or_create(singleton_key=True)[0]


class Course(models.Model):
    """
    Main course model containing sections and episodes.
    """
    title = models.CharField(max_length=200)
    description = models.TextField()
    thumbnail = models.ImageField(
        upload_to='course_thumbnails/',
        null=True,
        blank=True
    )
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='created_courses'
    )
    tags = models.ManyToManyField(Tag, related_name='courses', blank=True)
    is_published = models.BooleanField(default=False)
    review_status = models.CharField(
        max_length=16,
        choices=[
            ('draft', 'Draft'),
            ('pending', 'Pending Review'),
            ('published', 'Published'),
            ('rejected', 'Rejected'),
        ],
        default='draft',
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'notebook'
        verbose_name_plural = 'notebooks'

    def can_edit(self, user):
        return bool(user.is_authenticated and (user.is_admin or self.creator_id == user.id))

    @property
    def is_visible_to_public(self):
        return self.is_published and self.review_status == 'published'

    @property
    def publication_state(self):
        if self.is_visible_to_public:
            return 'visible'
        if self.is_published:
            return 'requested'
        return 'hidden'

    def can_view(self, user):
        return self.is_visible_to_public or self.can_edit(user)

    def mark_published(self):
        self.review_status = 'published'
        self.is_published = True

    def mark_pending(self):
        self.review_status = 'pending'
        self.is_published = True

    def mark_draft(self):
        self.review_status = 'draft'
        self.is_published = False


class Section(models.Model):
    """
    A section within a course, containing multiple episodes.
    """
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='sections'
    )
    title = models.CharField(max_length=200)
    order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.course.title} - {self.title}"

    class Meta:
        ordering = ['order']
        verbose_name = 'notebook section'
        verbose_name_plural = 'notebook sections'


def episode_pdf_path(instance, filename):
    """Generate unique filename for episode PDFs."""
    ext = os.path.splitext(filename)[1]
    unique_filename = f"{uuid.uuid4()}_{instance.id}{ext}"
    return os.path.join('episode_pdfs', unique_filename)


def answer_pdf_path(instance, filename):
    """Generate unique filename for answer PDFs."""
    ext = os.path.splitext(filename)[1]
    unique_filename = f"{uuid.uuid4()}_{instance.id}{ext}"
    return os.path.join('answer_pdfs', unique_filename)


class Episode(models.Model):
    """
    Individual learning unit - either material (content) or quiz (practice).
    """
    TYPE_CHOICES = [
        ('material', 'Material'),
        ('quiz', 'Quiz'),
    ]

    section = models.ForeignKey(
        Section,
        on_delete=models.CASCADE,
        related_name='episodes'
    )
    title = models.CharField(max_length=200)
    type = models.CharField(max_length=10, choices=TYPE_CHOICES)
    order = models.IntegerField(default=0)
    review_status = models.CharField(
        max_length=16,
        choices=[
            ('draft', 'Draft'),
            ('pending', 'Pending Review'),
            ('published', 'Published'),
            ('rejected', 'Rejected'),
        ],
        default='draft',
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)

    # Content fields
    info_page_content = models.TextField(
        null=True,
        blank=True,
        help_text='Markdown content for the info page'
    )
    content_pdf = models.FileField(
        upload_to=episode_pdf_path,
        null=True,
        blank=True,
        help_text='Main content PDF file'
    )
    answer_pdf = models.FileField(
        upload_to=answer_pdf_path,
        null=True,
        blank=True,
        help_text='Answer PDF (for quizzes only)'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.section.title} - {self.title} ({self.type})"

    class Meta:
        ordering = ['order', 'id']
        verbose_name = 'note'
        verbose_name_plural = 'notes'

    @property
    def has_content(self):
        """Check if episode has any content."""
        return bool(self.info_page_content or self.content_pdf)

    @property
    def course(self):
        """Get the parent course."""
        return self.section.course

    def can_view(self, user):
        return self.review_status == 'published' or self.course.can_edit(user)


class NoteDraft(models.Model):
    REVIEW_STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('pending', 'Pending Review'),
        ('rejected', 'Rejected'),
    ]

    episode = models.OneToOneField(Episode, on_delete=models.CASCADE, related_name='draft')
    title = models.CharField(max_length=200)
    type = models.CharField(max_length=10, choices=Episode.TYPE_CHOICES)
    order = models.IntegerField(default=0)
    info_page_content = models.TextField(blank=True)
    review_status = models.CharField(max_length=16, choices=REVIEW_STATUS_CHOICES, default='draft')
    review_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        verbose_name = 'note draft'
        verbose_name_plural = 'note drafts'

    def __str__(self):
        return f"Draft for {self.episode_id}"
