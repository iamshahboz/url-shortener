"""Input validation. Pure Python, no AWS imports."""
import re
from urllib.parse import urlsplit

CODE_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
RESERVED_CODES = {"links", "health", "admin", "api"}
MAX_URL_LENGTH = 2048
MIN_TTL_DAYS, MAX_TTL_DAYS = 1, 365


class ValidationError(ValueError):
    """The client sent something we reject (HTTP 400)."""


def validate_url(url, own_host: str | None = None) -> str:
    if not isinstance(url, str) or not url.strip():
        raise ValidationError("'url' is required")
    url = url.strip()
    if len(url) > MAX_URL_LENGTH:
        raise ValidationError(f"'url' is longer than {MAX_URL_LENGTH} characters")
    if any(ch.isspace() for ch in url):
        raise ValidationError("'url' must not contain whitespace")
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError as exc:
        raise ValidationError("'url' is not a valid URL") from exc
    if parts.scheme not in ("http", "https"):
        raise ValidationError("'url' must start with http:// or https://")
    if not host:
        raise ValidationError("'url' must include a host name")
    if parts.username or parts.password:
        raise ValidationError("'url' must not contain credentials")
    if own_host and host.lower() == own_host.lower():
        raise ValidationError("cannot shorten a link that points to this service")
    return url


def is_valid_code(code: str) -> bool:
    return bool(CODE_RE.match(code)) and code.lower() not in RESERVED_CODES


def validate_code(code) -> str:
    if not isinstance(code, str) or not CODE_RE.match(code):
        raise ValidationError("'custom_code' must be 3-32 characters: letters, digits, '_' or '-'")
    if code.lower() in RESERVED_CODES:
        raise ValidationError("'custom_code' is reserved")
    return code


def validate_ttl_days(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("'ttl_days' must be an integer")
    if not MIN_TTL_DAYS <= value <= MAX_TTL_DAYS:
        raise ValidationError(f"'ttl_days' must be between {MIN_TTL_DAYS} and {MAX_TTL_DAYS}")
    return value