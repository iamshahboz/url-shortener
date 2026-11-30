import pytest

from functions.shortener.validation import (
    ValidationError,
    is_valid_code,
    validate_code,
    validate_ttl_days,
    validate_url,
)


def test_valid_url_is_trimmed():
    assert validate_url("  https://example.com/path?q=1 ") == "https://example.com/path?q=1"


@pytest.mark.parametrize(
    "bad",
    [None, "", "   ", 123, "ftp://example.com", "javascript:alert(1)", "example.com",
     "https://", "https://user:pw@example.com", "https://exa mple.com", "http://[bad"],
)
def test_bad_urls_rejected(bad):
    with pytest.raises(ValidationError):
        validate_url(bad)


def test_too_long_url_rejected():
    with pytest.raises(ValidationError):
        validate_url("https://example.com/" + "a" * 2100)


def test_own_host_rejected_case_insensitive():
    with pytest.raises(ValidationError):
        validate_url("https://ABC.execute-api.eu-west-1.amazonaws.com/prod/x",
                     own_host="abc.execute-api.eu-west-1.amazonaws.com")


@pytest.mark.parametrize("code", ["abc", "My_Link-1", "a" * 32])
def test_valid_codes(code):
    assert validate_code(code) == code and is_valid_code(code)


@pytest.mark.parametrize("code", ["ab", "a" * 33, "has space", "dots.no", "links", "LINKS", 5, None])
def test_invalid_codes(code):
    with pytest.raises(ValidationError):
        validate_code(code)


@pytest.mark.parametrize("ttl", [1, 30, 365])
def test_valid_ttl(ttl):
    assert validate_ttl_days(ttl) == ttl


@pytest.mark.parametrize("ttl", [0, -1, 366, "7", 1.5, True])
def test_invalid_ttl(ttl):
    with pytest.raises(ValidationError):
        validate_ttl_days(ttl)