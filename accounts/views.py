from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from courses.models import Tag
from ts_courser.i18n import get_ui_language, translate
from ts_courser.security import RateLimitExceeded, enforce_rate_limit, get_system_configuration

from .models import User
from .services import (
    AuthenticationConfigurationError,
    MicrosoftOAuthError,
    build_microsoft_authorization_url,
    clear_verification_session,
    exchange_code_for_microsoft_profile,
    generate_verification_code,
    get_microsoft_redirect_uri,
    get_verification_message,
    send_verification_email,
)


def build_auth_context(config, extra=None):
    context = {
        'auth_mode': config.auth_mode,
        'allowed_domains': config.allowed_email_domain_list,
        'oauth_login_url': 'accounts:microsoft_login',
    }
    if extra:
        context.update(extra)
    return context


@require_POST
def send_verification_code(request):
    """Send verification code using the active authentication mode."""
    config = get_system_configuration()
    if config.auth_mode == 'microsoft_oauth':
        return JsonResponse({'success': False, 'error': 'Microsoft OAuth mode does not use email verification codes.'}, status=400)

    email = request.POST.get('email', '').strip().lower()
    if not email:
        return JsonResponse({'success': False, 'error': 'Email is required'})

    if not config.is_email_allowed(email):
        return JsonResponse({'success': False, 'error': 'Only approved school email domains can register.'}, status=400)

    if User.objects.filter(email__iexact=email).exists():
        return JsonResponse({'success': False, 'error': 'Email already registered'})

    try:
        limiter_key = (
            f"verification:{request.user.id}"
            if request.user.is_authenticated
            else f"verification-ip:{request.META.get('REMOTE_ADDR', 'unknown')}"
        )
        enforce_rate_limit(
            key=limiter_key,
            limit=config.verification_rate_limit_per_hour,
            window_seconds=3600,
        )
    except RateLimitExceeded:
        return JsonResponse(
            {'success': False, 'error': 'Too many verification requests. Please wait and try again later.'},
            status=429,
        )

    code = generate_verification_code()
    request.session['verification_code'] = code
    request.session['verification_email'] = email
    request.session['code_sent_at'] = timezone.now().isoformat()

    try:
        send_verification_email(config=config, email=email, code=code)
    except AuthenticationConfigurationError as exc:
        clear_verification_session(request.session)
        return JsonResponse({'success': False, 'error': str(exc)}, status=400)

    return JsonResponse({'success': True, 'message': get_verification_message(config)})


def register(request):
    """Unified registration view with mode-based behavior."""
    config = get_system_configuration()
    if config.auth_mode == 'microsoft_oauth':
        return render(request, 'accounts/register.html', build_auth_context(config))

    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()
        verification_code = request.POST.get('verification_code')
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password')
        password_confirm = request.POST.get('password_confirm')

        if not all([email, verification_code, username, password, password_confirm]):
            messages.error(request, 'All fields are required.')
            return render(request, 'accounts/register.html', build_auth_context(config))

        if not config.is_email_allowed(email):
            messages.error(request, 'Only approved school email domains can register.')
            return render(request, 'accounts/register.html', build_auth_context(config))

        session_email = request.session.get('verification_email')
        if not session_email or session_email != email:
            messages.error(request, 'Email verification required. Please request a new code.')
            return render(request, 'accounts/register.html', build_auth_context(config))

        session_code = request.session.get('verification_code')
        code_sent_at = request.session.get('code_sent_at')

        if not session_code or session_code != verification_code:
            messages.error(request, 'Invalid verification code.')
            return render(request, 'accounts/register.html', build_auth_context(config))

        if code_sent_at:
            sent_time = timezone.datetime.fromisoformat(code_sent_at)
            if timezone.now() - sent_time > timedelta(minutes=config.verification_code_ttl_minutes):
                messages.error(request, 'Verification code expired. Please request a new one.')
                clear_verification_session(request.session)
                return render(request, 'accounts/register.html', build_auth_context(config))

        if password != password_confirm:
            messages.error(request, 'Passwords do not match.')
            return render(request, 'accounts/register.html', build_auth_context(config))

        try:
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                role='student',
                creator_access_status='none',
                auth_source='local',
            )
            user.is_email_verified = True
            user.save(update_fields=['is_email_verified'])

            clear_verification_session(request.session)
            messages.success(request, 'Account created successfully!')
            login(request, user)
            return redirect('courses:course_list')
        except IntegrityError:
            messages.error(request, 'Username or email already exists.')

    return render(request, 'accounts/register.html', build_auth_context(config))


def login_view(request):
    """User login view."""
    config = get_system_configuration()
    if request.method == 'POST' and config.auth_mode != 'microsoft_oauth':
        username = request.POST.get('username')
        password = request.POST.get('password')

        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            messages.success(
                request,
                translate(get_ui_language(request), 'welcome_back', username=user.username),
            )
            next_url = request.GET.get('next')
            if next_url:
                return redirect(next_url)
            return redirect('courses:course_list')

        messages.error(request, 'Invalid username or password.')

    return render(request, 'accounts/login.html', build_auth_context(config))


def microsoft_login(request):
    config = get_system_configuration()
    if config.auth_mode != 'microsoft_oauth':
        messages.error(request, 'Microsoft OAuth is not the active authentication mode.')
        return redirect('accounts:login')

    try:
        authorization_url = build_microsoft_authorization_url(request, config)
    except AuthenticationConfigurationError as exc:
        messages.error(request, str(exc))
        return redirect('accounts:login')

    return redirect(authorization_url)


def microsoft_callback(request):
    config = get_system_configuration()
    if config.auth_mode != 'microsoft_oauth':
        messages.error(request, 'Microsoft OAuth is not the active authentication mode.')
        return redirect('accounts:login')

    if request.GET.get('error'):
        messages.error(request, request.GET.get('error_description') or 'Microsoft sign-in was cancelled.')
        return redirect('accounts:login')

    expected_state = request.session.get('microsoft_oauth_state')
    state = request.GET.get('state')
    if not expected_state or expected_state != state:
        messages.error(request, 'Microsoft OAuth state verification failed.')
        return redirect('accounts:login')

    code = request.GET.get('code')
    if not code:
        messages.error(request, 'Microsoft OAuth did not return an authorization code.')
        return redirect('accounts:login')

    try:
        profile = exchange_code_for_microsoft_profile(
            config=config,
            code=code,
            redirect_uri=get_microsoft_redirect_uri(request, config),
        )
    except MicrosoftOAuthError as exc:
        messages.error(request, str(exc))
        return redirect('accounts:login')

    if not config.is_email_allowed(profile['email']):
        messages.error(request, 'Only accounts from the approved Microsoft 365 organization can register.')
        return redirect('accounts:login')

    request.session['oauth_profile'] = profile
    request.session.pop('microsoft_oauth_state', None)

    user = User.objects.filter(email__iexact=profile['email']).first()
    if user and user.username and user.has_usable_password():
        user.is_email_verified = True
        user.auth_source = 'microsoft'
        user.microsoft_account_id = profile['microsoft_account_id'] or user.microsoft_account_id
        if profile['display_name'] and not user.display_name:
            user.display_name = profile['display_name']
        user.save(update_fields=['is_email_verified', 'auth_source', 'microsoft_account_id', 'display_name'])
        login(request, user)
        request.session.pop('oauth_profile', None)
        messages.success(request, 'Microsoft 365 account verified successfully.')
        return redirect('courses:course_list')

    return redirect('accounts:microsoft_complete')


def microsoft_complete(request):
    config = get_system_configuration()
    profile = request.session.get('oauth_profile')
    if config.auth_mode != 'microsoft_oauth' or not profile:
        return redirect('accounts:login')

    existing_user = User.objects.filter(email__iexact=profile['email']).first()
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password')
        password_confirm = request.POST.get('password_confirm')

        if not all([username, password, password_confirm]):
            messages.error(request, 'All fields are required.')
            return render(
                request,
                'accounts/oauth_complete.html',
                build_auth_context(config, {'oauth_email': profile['email'], 'oauth_display_name': profile['display_name']}),
            )

        if password != password_confirm:
            messages.error(request, 'Passwords do not match.')
            return render(
                request,
                'accounts/oauth_complete.html',
                build_auth_context(config, {'oauth_email': profile['email'], 'oauth_display_name': profile['display_name']}),
            )

        username_conflict = User.objects.filter(username=username)
        if existing_user:
            username_conflict = username_conflict.exclude(id=existing_user.id)
        if username_conflict.exists():
            messages.error(request, 'This username is already taken.')
            return render(
                request,
                'accounts/oauth_complete.html',
                build_auth_context(config, {'oauth_email': profile['email'], 'oauth_display_name': profile['display_name']}),
            )

        if existing_user:
            user = existing_user
            user.username = username
            user.display_name = user.display_name or profile['display_name']
            user.auth_source = 'microsoft'
            user.microsoft_account_id = profile['microsoft_account_id'] or user.microsoft_account_id
            user.is_email_verified = True
            user.set_password(password)
            user.save()
        else:
            user = User.objects.create_user(
                username=username,
                email=profile['email'],
                password=password,
                role='student',
                creator_access_status='none',
                display_name=profile['display_name'],
                auth_source='microsoft',
                microsoft_account_id=profile['microsoft_account_id'],
            )
            user.is_email_verified = True
            user.save(update_fields=['is_email_verified'])

        request.session.pop('oauth_profile', None)
        login(request, user)
        messages.success(request, 'Microsoft 365 identity verified. Your password has been created.')
        return redirect('courses:course_list')

    return render(
        request,
        'accounts/oauth_complete.html',
        build_auth_context(
            config,
            {
                'oauth_email': profile['email'],
                'oauth_display_name': profile['display_name'],
                'existing_user': existing_user,
            },
        ),
    )


@login_required
def logout_view(request):
    """User logout view."""
    logout(request)
    messages.success(request, 'You have been logged out successfully.')
    return redirect('accounts:login')


@require_POST
def set_language(request):
    """Persist the lightweight UI language preference."""
    language = request.POST.get('language', 'zh-hans')
    if language not in ('zh-hans', 'en'):
        language = 'zh-hans'
    request.session['ui_language'] = language
    return redirect(request.POST.get('next') or request.META.get('HTTP_REFERER') or 'courses:course_list')


@login_required
def profile_view(request, username=None):
    """View user profile."""
    if username:
        profile_user = get_object_or_404(User, username=username)
    else:
        profile_user = request.user

    is_own_profile = request.user == profile_user
    favorite_tags = profile_user.favorite_tags.all()
    notebook_count = profile_user.created_courses.count()
    published_notebook_count = profile_user.created_courses.filter(is_published=True).count()

    context = {
        'profile_user': profile_user,
        'is_own_profile': is_own_profile,
        'favorite_tags': favorite_tags,
        'notebook_count': notebook_count,
        'published_notebook_count': published_notebook_count,
    }
    return render(request, 'accounts/profile.html', context)


@login_required
def profile_edit(request):
    """Edit user profile."""
    if request.method == 'POST':
        user = request.user
        user.display_name = request.POST.get('display_name', '').strip()
        user.bio = request.POST.get('bio', '').strip()

        if 'avatar' in request.FILES:
            avatar_file = request.FILES['avatar']
            if avatar_file.size > 2 * 1024 * 1024:
                messages.error(request, 'Avatar file size must be less than 2MB.')
                return redirect('accounts:profile_edit')

            allowed_types = ['image/jpeg', 'image/png', 'image/gif', 'image/webp']
            if avatar_file.content_type not in allowed_types:
                messages.error(request, 'Avatar must be a valid image file (JPEG, PNG, GIF, or WebP).')
                return redirect('accounts:profile_edit')

            if user.avatar:
                user.delete_old_avatar()

            user.avatar = avatar_file

        user.save()
        messages.success(request, 'Profile updated successfully!')
        return redirect('accounts:profile')

    all_tags = Tag.objects.all().order_by('category', 'name')
    user_favorite_tag_ids = list(request.user.favorite_tags.values_list('id', flat=True))

    context = {
        'all_tags': all_tags,
        'user_favorite_tag_ids': user_favorite_tag_ids,
    }

    return render(request, 'accounts/profile_edit.html', context)


@login_required
@require_POST
def update_favorite_tags(request):
    """AJAX endpoint to update user's favorite tags."""
    try:
        tag_ids = request.POST.getlist('tag_ids[]')
        request.user.favorite_tags.clear()

        if tag_ids:
            tags = Tag.objects.filter(id__in=tag_ids)
            request.user.favorite_tags.set(tags)

        return JsonResponse({'success': True, 'message': 'Favorite tags updated successfully!'})
    except Exception as exc:
        return JsonResponse({'success': False, 'message': str(exc)}, status=400)
