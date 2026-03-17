import json
import os
import uuid
from functools import wraps

import magic
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.db import models, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from accounts.models import CreatorApplication, User
from courses.models import Course, Episode, NoteDraft, Section, SystemConfiguration, Tag
from notifications.models import NotificationBroadcast, NotificationTemplate
from notifications.services import build_union_recipient_queryset, create_broadcast, ensure_notification_templates, notify_admins, send_notification
from ts_courser.security import RateLimitExceeded, enforce_rate_limit, get_system_configuration


def creator_required(view_func):
    """Require a logged-in approved creator or an admin."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("accounts:login")
        if request.user.is_admin or request.user.can_create_notebooks:
            return view_func(request, *args, **kwargs)
        messages.warning(request, "Creator access is required for this action.")
        return redirect("creator:dashboard")

    return wrapper


def staff_required(view_func):
    """Require a logged-in admin/staff member."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("accounts:login")
        if not request.user.is_admin:
            raise PermissionDenied("Admin access is required.")
        return view_func(request, *args, **kwargs)

    return wrapper


def admin_dashboard_redirect(tab):
    return redirect(f"{reverse('creator:admin_dashboard')}?tab={tab}")


def parse_text_terms(raw_value):
    normalized = (raw_value or '').replace(',', '\n').replace('\r', '\n')
    return [term.strip() for term in normalized.split('\n') if term.strip()]


def parse_optional_int(value):
    try:
        return int(value) if value not in (None, '') else None
    except (TypeError, ValueError):
        return None


def build_broadcast_filters(request):
    return {
        'id_from': parse_optional_int(request.POST.get('id_from')),
        'id_to': parse_optional_int(request.POST.get('id_to')),
        'email_contains': parse_text_terms(request.POST.get('email_contains', '')),
        'email_regex': request.POST.get('email_regex', '').strip(),
        'roles': request.POST.getlist('roles'),
        'creator_statuses': request.POST.getlist('creator_statuses'),
        'moderation_statuses': request.POST.getlist('moderation_statuses'),
        'favorite_tag_ids': request.POST.getlist('favorite_tag_ids'),
    }


def enforce_writer_limit(user):
    config = get_system_configuration()
    enforce_rate_limit(
        key=f"writer:{user.id}",
        limit=config.write_rate_limit_per_minute,
        window_seconds=60,
    )
    return config


def validate_image_upload(uploaded_file, *, max_size_mb):
    if uploaded_file.size > max_size_mb * 1024 * 1024:
        return False, f"Image size must be under {max_size_mb}MB."

    ext = os.path.splitext(uploaded_file.name)[1].lower()
    if ext not in {".jpg", ".jpeg", ".png", ".gif", ".webp"}:
        return False, "Only JPG, PNG, GIF, and WebP images are allowed."

    try:
        mime = magic.Magic(mime=True)
        detected = mime.from_buffer(uploaded_file.read(2048))
        uploaded_file.seek(0)
    except Exception:
        return False, "Could not validate image type."

    if detected not in {"image/jpeg", "image/png", "image/gif", "image/webp"}:
        return False, "Only JPG, PNG, GIF, and WebP images are allowed."
    return True, ""


def get_editable_course_or_404(request, course_id):
    course = get_object_or_404(Course.objects.prefetch_related("tags"), id=course_id)
    if not course.can_edit(request.user):
        raise PermissionDenied("You can only manage your own notebooks.")
    return course


def get_editable_section_or_404(request, section_id):
    section = get_object_or_404(Section.objects.select_related("course"), id=section_id)
    if not section.course.can_edit(request.user):
        raise PermissionDenied("You can only manage your own notebooks.")
    return section


def get_editable_episode_or_404(request, episode_id):
    episode = get_object_or_404(
        Episode.objects.select_related("section__course").prefetch_related("section__course__tags"),
        id=episode_id,
    )
    if not episode.section.course.can_edit(request.user):
        raise PermissionDenied("You can only manage your own notebooks.")
    return episode


def should_require_review(user, config):
    return config.review_required_for_untrusted and user.requires_review


def get_or_create_note_draft(episode):
    return NoteDraft.objects.get_or_create(
        episode=episode,
        defaults={
            "title": episode.title,
            "type": episode.type,
            "order": episode.order,
            "info_page_content": episode.info_page_content or "",
            "review_status": "draft",
            "review_note": "",
        },
    )[0]


def apply_draft_to_episode(draft, *, review_note="", reviewed_at=None):
    episode = draft.episode
    reviewed_at = reviewed_at or timezone.now()
    episode.title = draft.title
    episode.type = draft.type
    episode.order = draft.order
    episode.info_page_content = draft.info_page_content
    episode.review_status = "published"
    episode.review_note = review_note
    episode.reviewed_at = reviewed_at
    episode.save()

    draft.review_status = "draft"
    draft.review_note = review_note
    draft.save(update_fields=["review_status", "review_note", "updated_at"])
    return episode


def draft_has_unpublished_changes(episode, draft):
    return any(
        [
            episode.title != draft.title,
            episode.type != draft.type,
            episode.order != draft.order,
            (episode.info_page_content or "") != (draft.info_page_content or ""),
            episode.review_status != "published",
        ]
    )


def episode_has_public_content(episode):
    return bool(episode.info_page_content or episode.content_pdf or episode.answer_pdf)


def update_course_publication(course, *, user, config, publish_requested):
    now = timezone.now()

    if not publish_requested:
        course.mark_draft()
        course.submitted_at = None
        course.reviewed_at = None
        course.review_note = ""
        return

    course.is_published = True
    course.review_note = ""
    course.submitted_at = now

    if should_require_review(user, config):
        course.review_status = "pending"
    else:
        course.review_status = "published"
        course.reviewed_at = now


def queue_course_note_reviews(course, *, user, config):
    episodes = Episode.objects.filter(section__course=course).select_related("draft")
    for episode in episodes:
        draft = get_or_create_note_draft(episode)
        if not draft_has_unpublished_changes(episode, draft):
            continue

        if should_require_review(user, config):
            draft.review_status = "pending"
            draft.review_note = ""
            draft.save(update_fields=["review_status", "review_note", "updated_at"])
            if not episode_has_public_content(episode):
                episode.review_status = "pending"
                episode.review_note = ""
                episode.submitted_at = timezone.now()
                episode.save(update_fields=["review_status", "review_note", "submitted_at", "updated_at"])
        else:
            apply_draft_to_episode(draft, reviewed_at=timezone.now())


def build_note_suggestions(course, current_episode_id):
    return [
        {
            "title": sibling.title,
            "type": sibling.get_type_display(),
            "section": sibling.section.title,
            "url": reverse("courses:learning_interface_episode", args=[course.id, sibling.id]),
            "search": f"{sibling.title} {sibling.section.title}".lower(),
        }
        for sibling in Episode.objects.filter(section__course=course)
        .exclude(id=current_episode_id)
        .select_related("section")
        .order_by("section__order", "order", "id")
    ]


@login_required
def course_list(request):
    """Creator dashboard with application state and admin review links."""
    config = get_system_configuration()
    courses = Course.objects.prefetch_related("tags", "creator")
    if not request.user.is_admin:
        courses = courses.filter(creator=request.user)

    latest_application = request.user.creator_applications.first()

    context = {
        "courses": courses.order_by("-updated_at"),
        "config": config,
        "latest_application": latest_application,
        "creator_application_min_length": 20,
        "pending_course_reviews": Course.objects.filter(is_published=True, review_status="pending").count()
        if request.user.is_admin
        else 0,
        "pending_note_reviews": NoteDraft.objects.filter(review_status="pending").count() if request.user.is_admin else 0,
        "pending_creator_applications": CreatorApplication.objects.filter(status="pending").count()
        if request.user.is_admin
        else 0,
    }
    return render(request, "teacher/course_list.html", context)


@login_required
def creator_application_submit(request):
    if request.method != "POST":
        return redirect("creator:dashboard")

    config = get_system_configuration()
    if not config.creator_applications_open and not request.user.is_admin:
        messages.error(request, "Creator applications are currently closed.")
        return redirect("creator:dashboard")

    statement = request.POST.get("statement", "").strip()
    if len(statement) < 20:
        messages.error(request, "Please provide at least 20 characters so we can understand your plan.")
        return redirect("creator:dashboard")

    latest_application = request.user.creator_applications.first()
    if latest_application and latest_application.status == "pending":
        messages.info(request, "Your creator application is already pending review.")
        return redirect("creator:dashboard")

    CreatorApplication.objects.create(
        user=request.user,
        statement=statement,
        status="pending",
    )
    request.user.creator_access_status = "pending"
    request.user.save(update_fields=["creator_access_status"])
    notify_admins(key="creator_application_submitted", context={"username": request.user.username})
    messages.success(request, "Your creator application has been submitted.")
    return redirect("creator:dashboard")


@staff_required
def admin_dashboard(request):
    config = SystemConfiguration.get_solo()
    ensure_notification_templates()
    active_tab = request.GET.get("tab", "configuration")
    context = {
        "config": config,
        "active_tab": active_tab,
        "pending_applications": CreatorApplication.objects.select_related("user").filter(status="pending"),
        "pending_courses": Course.objects.select_related("creator").filter(is_published=True, review_status="pending"),
        "pending_drafts": NoteDraft.objects.select_related("episode__section__course", "episode__section__course__creator").filter(
            review_status="pending"
        ),
        "managed_users": User.objects.order_by("username"),
        "notification_templates": NotificationTemplate.objects.order_by("category", "key"),
        "recent_broadcasts": NotificationBroadcast.objects.select_related("created_by").order_by("-created_at")[:10],
        "favorite_tags": Tag.objects.order_by("category", "name"),
        "auth_mode_choices": SystemConfiguration.AUTH_MODE_CHOICES,
    }
    return render(request, "teacher/admin_dashboard.html", context)


@staff_required
def creator_application_review(request, application_id):
    if request.method != "POST":
        return admin_dashboard_redirect("reviews")

    application = get_object_or_404(CreatorApplication.objects.select_related("user"), id=application_id)
    action = request.POST.get("action")
    review_note = request.POST.get("review_note", "").strip()
    now = timezone.now()

    if action not in {"approve", "reject"}:
        messages.error(request, "Unknown review action.")
        return admin_dashboard_redirect("reviews")

    application.status = "approved" if action == "approve" else "rejected"
    application.review_note = review_note
    application.reviewed_by = request.user
    application.reviewed_at = now
    application.save()

    application.user.creator_access_status = "approved" if action == "approve" else "rejected"
    application.user.save(update_fields=["creator_access_status"])
    send_notification(
        user=application.user,
        key=f"creator_application_{'approved' if action == 'approve' else 'rejected'}",
        context={"review_note": review_note},
    )
    messages.success(request, "Creator application updated.")
    return admin_dashboard_redirect("reviews")


@staff_required
def user_moderation_update(request, user_id):
    if request.method != "POST":
        return admin_dashboard_redirect("users")

    managed_user = get_object_or_404(User, id=user_id)
    managed_user.creator_access_status = request.POST.get("creator_access_status", managed_user.creator_access_status)
    managed_user.moderation_status = request.POST.get("moderation_status", managed_user.moderation_status)
    managed_user.is_trusted_creator = request.POST.get("is_trusted_creator") == "on"
    managed_user.can_upload_files = request.POST.get("can_upload_files") == "on"
    managed_user.save(
        update_fields=[
            "creator_access_status",
            "moderation_status",
            "is_trusted_creator",
            "can_upload_files",
        ]
    )
    messages.success(request, f"Updated moderation settings for {managed_user.username}.")
    return admin_dashboard_redirect("users")


@staff_required
def notebook_review_action(request, course_id):
    if request.method != "POST":
        return admin_dashboard_redirect("reviews")

    course = get_object_or_404(Course, id=course_id)
    action = request.POST.get("action")
    review_note = request.POST.get("review_note", "").strip()
    now = timezone.now()

    if action == "approve":
        course.mark_published()
    elif action == "reject":
        course.review_status = "rejected"
        course.is_published = True
    else:
        messages.error(request, "Unknown notebook review action.")
        return admin_dashboard_redirect("reviews")

    course.review_note = review_note
    course.reviewed_at = now
    course.save()
    send_notification(
        user=course.creator,
        key=f"notebook_review_{'approved' if action == 'approve' else 'rejected'}",
        context={"course_title": course.title, "review_note": review_note},
    )
    messages.success(request, f'Notebook "{course.title}" review updated.')
    return admin_dashboard_redirect("reviews")


@staff_required
@transaction.atomic
def note_review_action(request, draft_id):
    if request.method != "POST":
        return admin_dashboard_redirect("reviews")

    draft = get_object_or_404(
        NoteDraft.objects.select_related("episode__section__course", "episode__section__course__creator"),
        id=draft_id,
    )
    action = request.POST.get("action")
    review_note = request.POST.get("review_note", "").strip()
    now = timezone.now()
    episode = draft.episode

    if action == "approve":
        apply_draft_to_episode(draft, review_note=review_note, reviewed_at=now)
    elif action == "reject":
        draft.review_status = "rejected"
        draft.review_note = review_note
        draft.save(update_fields=["review_status", "review_note", "updated_at"])
        if not episode_has_public_content(episode):
            episode.review_status = "rejected"
            episode.review_note = review_note
            episode.reviewed_at = now
            episode.save(update_fields=["review_status", "review_note", "reviewed_at", "updated_at"])
    else:
        messages.error(request, "Unknown note review action.")
        return admin_dashboard_redirect("reviews")

    send_notification(
        user=episode.section.course.creator,
        key=f"note_review_{'approved' if action == 'approve' else 'rejected'}",
        context={"note_title": episode.title, "review_note": review_note},
    )
    messages.success(request, f'Updated review state for "{episode.title}".')
    return admin_dashboard_redirect("reviews")


@staff_required
def configuration_update(request):
    if request.method != "POST":
        return admin_dashboard_redirect("configuration")

    config = SystemConfiguration.get_solo()
    config.creator_applications_open = request.POST.get("creator_applications_open") == "on"
    config.uploads_enabled = request.POST.get("uploads_enabled") == "on"
    config.review_required_for_untrusted = request.POST.get("review_required_for_untrusted") == "on"
    config.max_markdown_length = max(1000, int(request.POST.get("max_markdown_length", config.max_markdown_length)))
    config.max_image_upload_mb = max(1, int(request.POST.get("max_image_upload_mb", config.max_image_upload_mb)))
    config.upload_rate_limit_per_minute = max(
        1, int(request.POST.get("upload_rate_limit_per_minute", config.upload_rate_limit_per_minute))
    )
    config.write_rate_limit_per_minute = max(
        1, int(request.POST.get("write_rate_limit_per_minute", config.write_rate_limit_per_minute))
    )
    config.verification_rate_limit_per_hour = max(
        1, int(request.POST.get("verification_rate_limit_per_hour", config.verification_rate_limit_per_hour))
    )
    config.verification_code_ttl_minutes = max(
        1, int(request.POST.get("verification_code_ttl_minutes", config.verification_code_ttl_minutes))
    )
    config.presence_window_minutes = max(
        1, int(request.POST.get("presence_window_minutes", config.presence_window_minutes))
    )
    auth_mode = request.POST.get("auth_mode", config.auth_mode)
    if auth_mode in {choice for choice, _ in SystemConfiguration.AUTH_MODE_CHOICES}:
        config.auth_mode = auth_mode
    config.allow_email_code_registration = request.POST.get("allow_email_code_registration") == "on"
    config.allow_password_login = request.POST.get("allow_password_login") == "on"
    config.allow_microsoft_oauth_login = request.POST.get("allow_microsoft_oauth_login") == "on"
    config.allowed_email_domains = request.POST.get("allowed_email_domains", "").strip()
    config.outlook_smtp_host = request.POST.get("outlook_smtp_host", config.outlook_smtp_host).strip() or config.outlook_smtp_host
    config.outlook_smtp_port = max(1, int(request.POST.get("outlook_smtp_port", config.outlook_smtp_port)))
    config.outlook_smtp_username = request.POST.get("outlook_smtp_username", "").strip()
    config.outlook_smtp_password = request.POST.get("outlook_smtp_password", "").strip()
    config.outlook_smtp_use_tls = request.POST.get("outlook_smtp_use_tls") == "on"
    config.outlook_from_email = request.POST.get("outlook_from_email", "").strip()
    config.outlook_from_name = request.POST.get("outlook_from_name", "").strip()
    config.microsoft_tenant_id = request.POST.get("microsoft_tenant_id", "").strip()
    config.microsoft_client_id = request.POST.get("microsoft_client_id", "").strip()
    config.microsoft_client_secret = request.POST.get("microsoft_client_secret", "").strip()
    config.microsoft_redirect_uri = request.POST.get("microsoft_redirect_uri", "").strip()
    config.microsoft_scope = request.POST.get("microsoft_scope", config.microsoft_scope).strip() or config.microsoft_scope
    config.save()
    messages.success(request, "System configuration updated.")
    return admin_dashboard_redirect("configuration")


@staff_required
def notification_template_update(request, template_id):
    if request.method != "POST":
        return admin_dashboard_redirect("notifications")

    ensure_notification_templates()
    template = get_object_or_404(NotificationTemplate, id=template_id)
    template.name = request.POST.get("name", template.name).strip() or template.name
    template.description = request.POST.get("description", template.description).strip()
    template.title_template = request.POST.get("title_template", template.title_template).strip() or template.title_template
    template.body_template = request.POST.get("body_template", template.body_template).strip() or template.body_template
    template.is_active = request.POST.get("is_active") == "on"
    template.save()
    messages.success(request, f'Template "{template.name}" updated.')
    return admin_dashboard_redirect("notifications")


@staff_required
def notification_broadcast_create(request):
    if request.method != "POST":
        return admin_dashboard_redirect("notifications")

    filters = build_broadcast_filters(request)
    recipients = build_union_recipient_queryset(filters)
    title = request.POST.get("title", "").strip()
    body = request.POST.get("body", "").strip()

    if not title or not body:
        messages.error(request, "Broadcast title and body are required.")
        return admin_dashboard_redirect("notifications")

    if not recipients.exists():
        messages.error(request, "No users matched the selected broadcast filters.")
        return admin_dashboard_redirect("notifications")

    broadcast = create_broadcast(
        created_by=request.user,
        users=recipients,
        title=title,
        body=body,
        filters=filters,
    )
    messages.success(request, f'Broadcast sent to {broadcast.recipient_count} users.')
    return admin_dashboard_redirect("notifications")


@creator_required
def course_create(request):
    """Create a new notebook container."""
    config = get_system_configuration()
    if request.method == "POST":
        try:
            config = enforce_writer_limit(request.user)
        except RateLimitExceeded:
            messages.error(request, "You are making changes too quickly. Please slow down.")
            return redirect("creator:notebook_create")

        title = request.POST.get("title", "").strip()
        description = request.POST.get("description", "").strip()
        tag_ids = request.POST.getlist("tags")

        if not title or not description:
            messages.error(request, "Title and description are required.")
            return redirect("creator:notebook_create")

        publish_requested = request.POST.get("publish_requested") == "on"
        course = Course(
            title=title,
            description=description,
            creator=request.user,
        )
        update_course_publication(
            course,
            user=request.user,
            config=config,
            publish_requested=publish_requested,
        )
        course.save()

        if "thumbnail" in request.FILES:
            if not request.user.can_upload_files or not config.uploads_enabled:
                messages.error(request, "Image uploads are currently disabled for your account.")
                return redirect("creator:notebook_edit", course_id=course.id)
            is_valid, error_message = validate_image_upload(
                request.FILES["thumbnail"],
                max_size_mb=config.max_image_upload_mb,
            )
            if not is_valid:
                messages.error(request, error_message)
            else:
                course.thumbnail = request.FILES["thumbnail"]
                course.save(update_fields=["thumbnail", "updated_at"])

        if tag_ids:
            course.tags.set(Tag.objects.filter(id__in=tag_ids))

        if publish_requested:
            queue_course_note_reviews(course, user=request.user, config=config)
            if course.review_status == "pending":
                notify_admins(key="notebook_review_requested", context={"course_title": course.title})

        if course.review_status == "pending":
            messages.success(request, f'Notebook "{course.title}" has been saved and publication was requested.')
        elif course.review_status == "published":
            messages.success(request, f'Notebook "{course.title}" is now visible in the library.')
        else:
            messages.success(request, f'Notebook "{course.title}" was created as a hidden draft.')
        return redirect("creator:notebook_edit", course_id=course.id)

    return render(
        request,
        "teacher/course_form.html",
        {
            "tags": Tag.objects.order_by("category", "name"),
            "config": config,
        },
    )


@creator_required
def course_edit(request, course_id):
    """Edit notebook metadata and browse its note tree."""
    course = get_editable_course_or_404(request, course_id)
    config = get_system_configuration()

    if request.method == "POST":
        try:
            config = enforce_writer_limit(request.user)
        except RateLimitExceeded:
            messages.error(request, "You are making changes too quickly. Please slow down.")
            return redirect("creator:notebook_edit", course_id=course.id)

        course.title = request.POST.get("title", course.title).strip() or course.title
        course.description = request.POST.get("description", course.description).strip() or course.description
        tag_ids = request.POST.getlist("tags")
        publish_requested = request.POST.get("publish_requested") == "on"

        if "thumbnail" in request.FILES:
            if not request.user.can_upload_files or not config.uploads_enabled:
                messages.error(request, "Image uploads are currently disabled for your account.")
                return redirect("creator:notebook_edit", course_id=course.id)
            is_valid, error_message = validate_image_upload(
                request.FILES["thumbnail"],
                max_size_mb=config.max_image_upload_mb,
            )
            if not is_valid:
                messages.error(request, error_message)
                return redirect("creator:notebook_edit", course_id=course.id)
            course.thumbnail = request.FILES["thumbnail"]

        update_course_publication(
            course,
            user=request.user,
            config=config,
            publish_requested=publish_requested,
        )
        course.save()
        course.tags.set(Tag.objects.filter(id__in=tag_ids))
        if publish_requested:
            queue_course_note_reviews(course, user=request.user, config=config)
            if course.review_status == "pending":
                notify_admins(key="notebook_review_requested", context={"course_title": course.title})

        if course.review_status == "pending":
            messages.success(request, "Notebook changes were saved and publication was requested.")
        elif course.review_status == "published":
            messages.success(request, "Notebook changes were saved and are visible in the library.")
        else:
            messages.success(request, "Notebook changes were saved as a hidden draft.")
        return redirect("creator:notebook_edit", course_id=course.id)

    sections = Section.objects.filter(course=course).prefetch_related(
        models.Prefetch(
            "episodes",
            queryset=Episode.objects.all().select_related("draft").order_by("order", "id"),
        )
    )

    total_episodes = sum(section.episodes.count() for section in sections)
    return render(
        request,
        "teacher/course_edit.html",
        {
            "course": course,
            "config": config,
            "tags": Tag.objects.order_by("category", "name"),
            "sections": sections,
            "total_episodes": total_episodes,
        },
    )


@creator_required
def section_create(request):
    """Create a new notebook section."""
    if request.method != "POST":
        return redirect("creator:dashboard")

    try:
        enforce_writer_limit(request.user)
    except RateLimitExceeded:
        messages.error(request, "You are making changes too quickly. Please slow down.")
        return redirect("creator:dashboard")

    course_id = request.POST.get("course_id")
    title = request.POST.get("title", "").strip()
    if not course_id or not title:
        messages.error(request, "Notebook and section title are required.")
        return redirect("creator:dashboard")

    course = get_editable_course_or_404(request, course_id)
    max_order = Section.objects.filter(course=course).aggregate(models.Max("order"))["order__max"]
    Section.objects.create(course=course, title=title, order=(max_order or -1) + 1)
    messages.success(request, f'Section "{title}" created.')
    return redirect("creator:notebook_edit", course_id=course.id)


@creator_required
def episode_create(request):
    """Create a note shell and its initial draft."""
    if request.method != "POST":
        return redirect("creator:dashboard")

    try:
        enforce_writer_limit(request.user)
    except RateLimitExceeded:
        messages.error(request, "You are making changes too quickly. Please slow down.")
        return redirect("creator:dashboard")

    section_id = request.POST.get("section_id")
    title = request.POST.get("title", "").strip()
    episode_type = request.POST.get("type", "material")
    if not section_id or not title:
        messages.error(request, "Section and title are required.")
        return redirect("creator:dashboard")

    section = get_editable_section_or_404(request, section_id)
    max_order = Episode.objects.filter(section=section).aggregate(models.Max("order"))["order__max"]
    episode = Episode.objects.create(
        section=section,
        title=title,
        type=episode_type if episode_type in {"material", "quiz"} else "material",
        order=(max_order or -1) + 1,
        review_status="draft",
    )
    get_or_create_note_draft(episode)
    messages.success(request, f'Note "{title}" created.')
    return redirect("creator:note_edit", episode_id=episode.id)


@creator_required
@transaction.atomic
def episode_edit(request, episode_id):
    """Edit a note draft and submit it for review when ready."""
    episode = get_editable_episode_or_404(request, episode_id)
    course = episode.section.course
    config = get_system_configuration()
    draft = get_or_create_note_draft(episode)

    if request.method == "POST":
        try:
            config = enforce_writer_limit(request.user)
        except RateLimitExceeded:
            messages.error(request, "You are making changes too quickly. Please slow down.")
            return redirect("creator:note_edit", episode_id=episode.id)

        title = request.POST.get("title", "").strip()
        note_type = request.POST.get("type", draft.type)
        order = request.POST.get("order", draft.order)
        info_page_content = request.POST.get("info_page_content", "")
        action = request.POST.get("action", "save_draft")

        if not title:
            messages.error(request, "Title is required.")
            return redirect("creator:note_edit", episode_id=episode.id)
        if len(info_page_content) > config.max_markdown_length:
            messages.error(request, f"Markdown content must be under {config.max_markdown_length} characters.")
            return redirect("creator:note_edit", episode_id=episode.id)

        try:
            order = int(order)
        except (TypeError, ValueError):
            order = draft.order

        draft.title = title
        draft.type = note_type if note_type in {"material", "quiz"} else draft.type
        draft.order = order
        draft.info_page_content = info_page_content
        draft.review_status = "draft"
        draft.review_note = ""
        draft.save()

        if action == "publish":
            if should_require_review(request.user, config):
                draft.review_status = "pending"
                draft.save(update_fields=["review_status", "updated_at"])
                episode.submitted_at = timezone.now()
                if not episode_has_public_content(episode):
                    episode.review_status = "pending"
                    episode.review_note = ""
                    episode.save(update_fields=["submitted_at", "review_status", "review_note", "updated_at"])
                else:
                    episode.save(update_fields=["submitted_at", "updated_at"])
                notify_admins(key="note_review_requested", context={"note_title": draft.title})
                messages.success(request, "Publication was requested for this note.")
            else:
                apply_draft_to_episode(draft, reviewed_at=timezone.now())
                messages.success(request, "Note is now visible inside the notebook.")
            return redirect("creator:note_edit", episode_id=episode.id)

        messages.success(request, "Draft saved.")
        return redirect("creator:note_edit", episode_id=episode.id)

    editing_state = {
        "title": draft.title,
        "type": draft.type,
        "order": draft.order,
        "info_page_content": draft.info_page_content,
    }

    return render(
        request,
        "teacher/episode_edit.html",
        {
            "episode": episode,
            "course": course,
            "draft": draft,
            "editing_state": editing_state,
            "config": config,
            "note_suggestions": build_note_suggestions(course, episode.id),
        },
    )


@staff_required
def tag_create(request):
    """Create a new track/subject tag via AJAX."""
    if request.method != "POST":
        return JsonResponse({"success": False, "error": "Invalid request"}, status=405)

    name = request.POST.get("name", "").strip()
    category = request.POST.get("category", "subject")
    if not name:
        return JsonResponse({"success": False, "error": "Name is required"}, status=400)
    if category not in {"track", "subject"}:
        return JsonResponse({"success": False, "error": "Invalid category"}, status=400)

    tag, created = Tag.objects.get_or_create(name=name, defaults={"category": category})
    if not created and tag.category != category:
        return JsonResponse({"success": False, "error": "This tag already exists in another category."}, status=400)

    return JsonResponse(
        {
            "success": True,
            "tag": {
                "id": tag.id,
                "name": tag.name,
                "category": tag.category,
            },
        }
    )


@creator_required
def section_reorder(request):
    """Reorder sections via AJAX."""
    if request.method != "POST":
        return JsonResponse({"success": False, "error": "Invalid request"}, status=405)

    try:
        enforce_writer_limit(request.user)
        data = json.loads(request.body)
        for item in data.get("section_orders", []):
            section = get_editable_section_or_404(request, item.get("id"))
            section.order = int(item.get("order", section.order))
            section.save(update_fields=["order"])
    except RateLimitExceeded:
        return JsonResponse({"success": False, "error": "Rate limit exceeded"}, status=429)
    except Exception as exc:
        return JsonResponse({"success": False, "error": str(exc)}, status=400)

    return JsonResponse({"success": True})


@creator_required
def episode_reorder(request):
    """Reorder notes via AJAX."""
    if request.method != "POST":
        return JsonResponse({"success": False, "error": "Invalid request"}, status=405)

    try:
        enforce_writer_limit(request.user)
        data = json.loads(request.body)
        for item in data.get("episode_orders", []):
            episode = get_editable_episode_or_404(request, item.get("id"))
            new_order = int(item.get("order", episode.order))
            episode.order = new_order
            episode.save(update_fields=["order"])
            draft = NoteDraft.objects.filter(episode=episode).first()
            if draft:
                draft.order = new_order
                draft.save(update_fields=["order", "updated_at"])
    except RateLimitExceeded:
        return JsonResponse({"success": False, "error": "Rate limit exceeded"}, status=429)
    except Exception as exc:
        return JsonResponse({"success": False, "error": str(exc)}, status=400)

    return JsonResponse({"success": True})


@creator_required
def draft_image_upload(request):
    """Optional creator-side upload endpoint for toolbar-based image insertion."""
    if request.method != "POST":
        return JsonResponse({"code": 1, "msg": "Invalid request"}, status=405)

    config = get_system_configuration()
    if not config.uploads_enabled or not request.user.can_upload_files:
        return JsonResponse({"code": 1, "msg": "Uploads are currently disabled."}, status=403)

    try:
        enforce_rate_limit(
            key=f"upload:{request.user.id}",
            limit=config.upload_rate_limit_per_minute,
            window_seconds=60,
        )
    except RateLimitExceeded:
        return JsonResponse({"code": 1, "msg": "Upload rate limit exceeded."}, status=429)

    if "file[]" not in request.FILES:
        return JsonResponse({"code": 1, "msg": "No file provided"}, status=400)

    success_files = {}
    for uploaded_file in request.FILES.getlist("file[]"):
        is_valid, error_message = validate_image_upload(uploaded_file, max_size_mb=config.max_image_upload_mb)
        if not is_valid:
            return JsonResponse({"code": 1, "msg": error_message}, status=400)

        ext = os.path.splitext(uploaded_file.name)[1].lower()
        file_path = os.path.join("vditor_uploads", f"{uuid.uuid4()}{ext}")
        saved_path = default_storage.save(file_path, uploaded_file)
        success_files[uploaded_file.name] = f"{settings.MEDIA_URL}{saved_path}"

    return JsonResponse({"code": 0, "data": {"succMap": success_files}})














