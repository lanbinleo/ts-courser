from django.shortcuts import render, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.utils.html import escape
from .models import Announcement, Course, Tag, Section, Episode
from progress.models import UserProgress, EpisodeReadStatus


def get_viewable_course_or_404(request, course_id):
    course = get_object_or_404(Course.objects.prefetch_related('tags', 'sections__episodes'), id=course_id)
    if not course.can_view(request.user):
        raise PermissionDenied("You do not have access to this notebook.")
    return course


def get_editable_course_or_404(request, course_id):
    course = get_object_or_404(Course.objects.prefetch_related('tags'), id=course_id)
    if not course.can_edit(request.user):
        raise PermissionDenied("You can only manage your own notebooks.")
    return course


@login_required
def course_list(request):
    """Display all published notebooks with optional tag filtering."""
    courses = Course.objects.filter(is_published=True, review_status='published').prefetch_related('tags')

    # Tag filtering
    track_filter = request.GET.get('track')
    subject_filter = request.GET.get('subject')

    if track_filter:
        courses = courses.filter(tags__name=track_filter, tags__category='track')
    if subject_filter:
        courses = courses.filter(tags__name=subject_filter, tags__category='subject')

    # Get all tags for filter options
    track_tags = Tag.objects.filter(category='track')
    subject_tags = Tag.objects.filter(category='subject')

    context = {
        'courses': courses.distinct(),
        'track_tags': track_tags,
        'subject_tags': subject_tags,
        'selected_track': track_filter,
        'selected_subject': subject_filter,
        'announcements': Announcement.objects.filter(is_active=True)[:3],
        'announcement_payload': [
            {
                'id': announcement.id,
                'body': announcement.body,
            }
            for announcement in Announcement.objects.filter(is_active=True)[:3]
        ],
    }
    return render(request, 'courses/course_list.html', context)


@login_required
def course_overview(request, course_id):
    """Display notebook overview."""
    course = get_viewable_course_or_404(request, course_id)

    all_episodes = Episode.objects.filter(section__course=course)
    if not course.can_edit(request.user):
        all_episodes = all_episodes.filter(review_status='published')
    total_episodes = all_episodes.count()
    total_sections = course.sections.count()
    recent_notes = all_episodes.order_by('-updated_at')[:5]

    context = {
        'course': course,
        'total_sections': total_sections,
        'total_episodes': total_episodes,
        'recent_notes': recent_notes,
        'can_edit': course.can_edit(request.user),
    }
    return render(request, 'courses/course_overview.html', context)


@login_required
def learning_interface(request, course_id, episode_id=None):
    """Notebook reading interface with sidebar navigation."""
    course = get_viewable_course_or_404(request, course_id)
    can_edit = course.can_edit(request.user)

    # Get or create user progress
    progress, created = UserProgress.objects.get_or_create(
        user=request.user,
        course=course
    )

    # Get all sections with episodes
    episode_queryset = Episode.objects.all()
    if not can_edit:
        episode_queryset = episode_queryset.filter(review_status='published')

    sections = Section.objects.filter(course=course).prefetch_related(
        Prefetch(
            'episodes',
            queryset=episode_queryset.order_by('order')
        )
    )

    # Determine current episode
    if episode_id:
        current_episode = get_object_or_404(Episode, id=episode_id, section__course=course)
        if not current_episode.can_view(request.user):
            raise PermissionDenied("You do not have access to this note.")
    elif progress.current_episode:
        current_episode = progress.current_episode if progress.current_episode.can_view(request.user) else None
    else:
        # Get first episode
        first_section = sections.first()
        current_episode = first_section.episodes.first() if first_section else None

    # Update progress to current episode
    if current_episode and progress.current_episode != current_episode:
        progress.current_episode = current_episode
        progress.save()

    # Get read statuses for all episodes
    read_statuses = EpisodeReadStatus.objects.filter(
        user=request.user,
        episode__section__course=course
    ).values_list('episode_id', 'is_read')
    read_status_dict = dict(read_statuses)

    # Get current episode read status
    current_read_status = None
    if current_episode:
        current_read_status, _ = EpisodeReadStatus.objects.get_or_create(
            user=request.user,
            episode=current_episode
        )

    context = {
        'course': course,
        'sections': sections,
        'current_episode': current_episode,
        'current_read_status': current_read_status,
        'read_status_dict': read_status_dict,
        'can_edit': can_edit,
        'safe_markdown_content': escape(current_episode.info_page_content) if current_episode and current_episode.info_page_content else '',
    }
    return render(request, 'courses/learning_interface.html', context)
