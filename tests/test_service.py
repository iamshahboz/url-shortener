import pytest

from functions.shortener.service import CodeTakenError, LinkExpired, LinkNotFound


def test_create_generates_7_char_code(service):
    item = service.create("https://example.com")
    assert len(item["code"]) == 7 and item["clicks"] == 0 and "expires_at" not in item


def test_create_with_ttl_sets_expiry(service, clock):
    item = service.create("https://example.com", ttl_days=2)
    assert item["expires_at"] == int(clock.now) + 2 * 86400


def test_custom_code_and_conflict(service):
    service.create("https://a.example", custom_code="my-link")
    with pytest.raises(CodeTakenError):
        service.create("https://b.example", custom_code="my-link")
    assert service.resolve("my-link") == "https://a.example"  # original untouched


def test_generated_code_collision_is_retried(service, monkeypatch):
    service.create("https://first.example", custom_code="AAAAAAA")
    codes = iter(["AAAAAAA", "AAAAAAA", "BBBBBBB"])
    monkeypatch.setattr(service, "_new_code", lambda: next(codes))
    assert service.create("https://second.example")["code"] == "BBBBBBB"


def test_gives_up_after_max_attempts(service, monkeypatch):
    service.create("https://first.example", custom_code="AAAAAAA")
    monkeypatch.setattr(service, "_new_code", lambda: "AAAAAAA")
    with pytest.raises(RuntimeError):
        service.create("https://second.example")


def test_resolve_counts_clicks(service):
    code = service.create("https://example.com")["code"]
    for _ in range(3):
        assert service.resolve(code) == "https://example.com"
    assert service.stats(code)["clicks"] == 3


def test_resolve_unknown_code(service):
    with pytest.raises(LinkNotFound):
        service.resolve("nope123")


def test_expired_link_returns_expired_and_does_not_count(service, clock):
    code = service.create("https://example.com", ttl_days=1)["code"]
    clock.now += 86400 + 1
    with pytest.raises(LinkExpired):
        service.resolve(code)
    stats = service.stats(code)
    assert stats["expired"] is True and stats["clicks"] == 0


def test_link_valid_until_expiry(service, clock):
    code = service.create("https://example.com", ttl_days=1)["code"]
    clock.now += 86400 - 1
    assert service.resolve(code) == "https://example.com"


def test_stats_unknown(service):
    with pytest.raises(LinkNotFound):
        service.stats("nope123")