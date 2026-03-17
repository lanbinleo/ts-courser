from django.conf import settings
from django.db import models


DEFAULT_NOTIFICATION_TEMPLATES = {
    'creator_application_submitted': {
        'name': '创作者申请提交',
        'category': 'account',
        'title_template': '收到新的创作者申请',
        'body_template': '{username} 提交了创作者申请，请前往管理面板审核。',
        'description': '发送给管理员，提醒有新的创作者申请待处理。',
    },
    'creator_application_approved': {
        'name': '创作者申请通过',
        'category': 'account',
        'title_template': '你的创作者申请已通过',
        'body_template': '管理员已通过你的创作者申请，你现在可以进入创作者中心发布笔记。',
        'description': '发送给申请人。',
    },
    'creator_application_rejected': {
        'name': '创作者申请拒绝',
        'category': 'account',
        'title_template': '你的创作者申请未通过',
        'body_template': '管理员暂未通过你的创作者申请。审核备注：{review_note}',
        'description': '发送给申请人。',
    },
    'notebook_review_requested': {
        'name': '笔记本送审提醒',
        'category': 'review',
        'title_template': '有新的笔记本待审核',
        'body_template': '《{course_title}》已提交发布申请，请前往管理面板处理。',
        'description': '发送给管理员。',
    },
    'notebook_review_approved': {
        'name': '笔记本审核通过',
        'category': 'review',
        'title_template': '你的笔记本《{course_title}》已通过审核',
        'body_template': '《{course_title}》已经可以在笔记库中展示了。',
        'description': '发送给笔记本作者。',
    },
    'notebook_review_rejected': {
        'name': '笔记本审核拒绝',
        'category': 'review',
        'title_template': '你的笔记本《{course_title}》未通过审核',
        'body_template': '《{course_title}》暂未通过审核。审核备注：{review_note}',
        'description': '发送给笔记本作者。',
    },
    'note_review_requested': {
        'name': '笔记送审提醒',
        'category': 'review',
        'title_template': '有新的笔记待审核',
        'body_template': '笔记《{note_title}》已提交审核，请前往管理面板处理。',
        'description': '发送给管理员。',
    },
    'note_review_approved': {
        'name': '笔记审核通过',
        'category': 'review',
        'title_template': '你的笔记《{note_title}》已通过审核',
        'body_template': '笔记《{note_title}》现在已经可以被读者查看了。',
        'description': '发送给笔记作者。',
    },
    'note_review_rejected': {
        'name': '笔记审核拒绝',
        'category': 'review',
        'title_template': '你的笔记《{note_title}》未通过审核',
        'body_template': '笔记《{note_title}》暂未通过审核。审核备注：{review_note}',
        'description': '发送给笔记作者。',
    },
    'admin_broadcast': {
        'name': '管理员群发通知',
        'category': 'broadcast',
        'title_template': '{title}',
        'body_template': '{body}',
        'description': '管理员手动群发时使用。',
    },
}


class NotificationTemplate(models.Model):
    CATEGORY_CHOICES = [
        ('review', 'Review'),
        ('account', 'Account'),
        ('system', 'System'),
        ('broadcast', 'Broadcast'),
    ]

    key = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='system')
    title_template = models.CharField(max_length=200)
    body_template = models.TextField()
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['category', 'key']

    def __str__(self):
        return f'{self.name} ({self.key})'

    @classmethod
    def ensure_defaults(cls):
        for key, payload in DEFAULT_NOTIFICATION_TEMPLATES.items():
            cls.objects.get_or_create(
                key=key,
                defaults=payload,
            )


class Notification(models.Model):
    CATEGORY_CHOICES = NotificationTemplate.CATEGORY_CHOICES

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    template = models.ForeignKey(
        NotificationTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifications',
    )
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='system')
    title = models.CharField(max_length=200)
    body = models.TextField()
    context = models.JSONField(default=dict, blank=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.user} - {self.title}'


class NotificationBroadcast(models.Model):
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notification_broadcasts',
    )
    template = models.ForeignKey(
        NotificationTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='broadcasts',
    )
    title = models.CharField(max_length=200)
    body = models.TextField()
    filter_spec = models.JSONField(default=dict, blank=True)
    recipient_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Broadcast {self.id} ({self.recipient_count})'
