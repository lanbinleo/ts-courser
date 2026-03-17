import json
import secrets
import string
from urllib import error, parse, request as urlrequest

from django.core.mail import get_connection
from django.core.mail.message import EmailMultiAlternatives
from django.urls import reverse


class AuthenticationConfigurationError(Exception):
    """Raised when auth integrations are not fully configured."""


class MicrosoftOAuthError(Exception):
    """Raised when Microsoft OAuth cannot complete successfully."""


def generate_verification_code():
    return ''.join(secrets.choice(string.digits) for _ in range(6))


def clear_verification_session(session):
    for key in ('verification_code', 'verification_email', 'code_sent_at'):
        session.pop(key, None)


def get_verification_message(config):
    if config.auth_mode == 'mock_email_code':
        return 'Verification code generated in mock mode.'
    return 'Verification code sent to your Outlook mailbox.'


def send_verification_email(*, config, email, code):
    if config.auth_mode == 'mock_email_code':
        print(f"\n{'=' * 50}")
        print(f"VERIFICATION CODE for {email}: {code}")
        print(f"Code expires in {config.verification_code_ttl_minutes} minutes")
        print(f"{'=' * 50}\n")
        return

    if config.auth_mode != 'outlook_email_code':
        raise AuthenticationConfigurationError('Current authentication mode does not support email verification codes.')

    required = [
        config.outlook_smtp_username,
        config.outlook_smtp_password,
        config.outlook_from_email,
    ]
    if not all(required):
        raise AuthenticationConfigurationError('Outlook SMTP is not fully configured yet.')

    connection = get_connection(
        backend='django.core.mail.backends.smtp.EmailBackend',
        host=config.outlook_smtp_host,
        port=config.outlook_smtp_port,
        username=config.outlook_smtp_username,
        password=config.outlook_smtp_password,
        use_tls=config.outlook_smtp_use_tls,
        use_ssl=False,
        timeout=15,
    )
    from_header = config.outlook_from_email
    if config.outlook_from_name:
        from_header = f'{config.outlook_from_name} <{config.outlook_from_email}>'

    message = EmailMultiAlternatives(
        subject='TS Notes verification code',
        body=(
            'Your TS Notes verification code is: '
            f'{code}\n\n'
            f'The code expires in {config.verification_code_ttl_minutes} minutes.'
        ),
        from_email=from_header,
        to=[email],
        connection=connection,
    )
    message.send()


def get_microsoft_redirect_uri(request, config):
    return config.microsoft_redirect_uri or request.build_absolute_uri(reverse('accounts:microsoft_callback'))


def build_microsoft_authorization_url(request, config):
    required = [
        config.microsoft_tenant_id,
        config.microsoft_client_id,
        config.microsoft_client_secret,
    ]
    if not all(required):
        raise AuthenticationConfigurationError('Microsoft 365 OAuth is not fully configured yet.')

    state = secrets.token_urlsafe(24)
    redirect_uri = get_microsoft_redirect_uri(request, config)
    request.session['microsoft_oauth_state'] = state

    params = parse.urlencode(
        {
            'client_id': config.microsoft_client_id,
            'response_type': 'code',
            'redirect_uri': redirect_uri,
            'response_mode': 'query',
            'scope': config.microsoft_scope,
            'state': state,
        }
    )
    return f'https://login.microsoftonline.com/{config.microsoft_tenant_id}/oauth2/v2.0/authorize?{params}'


def exchange_code_for_microsoft_profile(*, config, code, redirect_uri):
    token_url = f'https://login.microsoftonline.com/{config.microsoft_tenant_id}/oauth2/v2.0/token'
    token_payload = parse.urlencode(
        {
            'client_id': config.microsoft_client_id,
            'client_secret': config.microsoft_client_secret,
            'grant_type': 'authorization_code',
            'code': code,
            'redirect_uri': redirect_uri,
            'scope': config.microsoft_scope,
        }
    ).encode('utf-8')

    token_request = urlrequest.Request(token_url, data=token_payload, method='POST')
    token_request.add_header('Content-Type', 'application/x-www-form-urlencoded')

    try:
        with urlrequest.urlopen(token_request, timeout=15) as response:
            token_data = json.loads(response.read().decode('utf-8'))
    except error.HTTPError as exc:
        body = exc.read().decode('utf-8', errors='ignore')
        raise MicrosoftOAuthError(f'Microsoft token exchange failed: {body}') from exc
    except error.URLError as exc:
        raise MicrosoftOAuthError('Could not reach Microsoft OAuth services.') from exc

    access_token = token_data.get('access_token')
    if not access_token:
        raise MicrosoftOAuthError('Microsoft OAuth did not return an access token.')

    me_request = urlrequest.Request('https://graph.microsoft.com/v1.0/me?$select=id,displayName,mail,userPrincipalName')
    me_request.add_header('Authorization', f'Bearer {access_token}')

    try:
        with urlrequest.urlopen(me_request, timeout=15) as response:
            profile = json.loads(response.read().decode('utf-8'))
    except error.HTTPError as exc:
        body = exc.read().decode('utf-8', errors='ignore')
        raise MicrosoftOAuthError(f'Could not read Microsoft profile: {body}') from exc
    except error.URLError as exc:
        raise MicrosoftOAuthError('Could not reach Microsoft Graph.') from exc

    email = profile.get('mail') or profile.get('userPrincipalName')
    if not email:
        raise MicrosoftOAuthError('Microsoft account did not expose a usable email address.')

    return {
        'email': email.strip().lower(),
        'display_name': (profile.get('displayName') or '').strip(),
        'microsoft_account_id': (profile.get('id') or '').strip(),
    }
