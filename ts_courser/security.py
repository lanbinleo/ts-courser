from django.core.cache import cache
from django.utils import timezone

from courses.models import SystemConfiguration


class RateLimitExceeded(Exception):
    """Raised when an account exceeds an action rate limit."""


def get_system_configuration():
    return SystemConfiguration.get_solo()


def enforce_rate_limit(*, key, limit, window_seconds):
    if limit <= 0:
        return

    bucket_key = f"rate:{key}:{int(timezone.now().timestamp() // window_seconds)}"
    current = cache.get(bucket_key, 0)
    if current >= limit:
        raise RateLimitExceeded()
    cache.set(bucket_key, current + 1, timeout=window_seconds)
