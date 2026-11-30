import json

import pytest

from functions.shortener.handler import handler

HOST = "abc123.execute-api.eu-west-1.amazonaws.com"


@pytest.fixture(autouse=True)
def use_test_service(service, monkeypatch):
    monkeypatch.setattr(handler, "get_service", lambda: service)


def call(method, path, body=None, raw_body=None):
    event = {
        "httpMethod": method,
        "path": path,
        "body": raw_body if raw_body is not None else (json.dumps(body) if body is not None else None),
        "requestContext": {"domainName": HOST, "stage": "prod"},
    }
    return handler.handler(event, None)


def create(url="https://example.com/page", **extra):
    return call("POST", "/links", {"url": url, **extra})


def test_health():
    resp = call("GET", "/")
    assert resp["statusCode"] == 200 and json.loads(resp["body"])["status"] == "ok"


def test_create_returns_201_and_short_url():
    resp = create()
    body = json.loads(resp["body"])
    assert resp["statusCode"] == 201
    assert body["short_url"] == f"https://{HOST}/prod/{body['code']}"


def test_full_flow_create_redirect_stats():
    code = json.loads(create()["body"])["code"]

    redirect = call("GET", f"/{code}")
    assert redirect["statusCode"] == 302
    assert redirect["headers"]["Location"] == "https://example.com/page"
    assert redirect["headers"]["Cache-Control"] == "no-store"

    call("GET", f"/{code}")
    stats = json.loads(call("GET", f"/links/{code}")["body"])
    assert stats["clicks"] == 2 and stats["url"] == "https://example.com/page"


def test_custom_code_conflict_is_409():
    assert create(custom_code="promo")["statusCode"] == 201
    assert create(custom_code="promo")["statusCode"] == 409


@pytest.mark.parametrize(
    "payload",
    [{}, {"url": "ftp://x.com"}, {"url": "https://ok.com", "custom_code": "links"},
     {"url": "https://ok.com", "ttl_days": 0}, {"url": f"https://{HOST}/prod/abc"}],
)
def test_bad_input_is_400(payload):
    assert call("POST", "/links", payload)["statusCode"] == 400


@pytest.mark.parametrize("raw", ["{not json", "[1, 2]", '"text"'])
def test_bad_json_is_400(raw):
    assert call("POST", "/links", raw_body=raw)["statusCode"] == 400


def test_unknown_code_is_404():
    assert call("GET", "/doesnotexist")["statusCode"] == 404
    assert call("GET", "/links/doesnotexist")["statusCode"] == 404


def test_malformed_code_is_404_without_db_lookup():
    assert call("GET", "/bad%20code!")["statusCode"] == 404


def test_expired_is_410(clock):
    code = json.loads(create(ttl_days=1)["body"])["code"]
    clock.now += 2 * 86400
    assert call("GET", f"/{code}")["statusCode"] == 410


def test_wrong_method_is_405():
    assert call("DELETE", "/links")["statusCode"] == 405
    assert call("POST", "/abc1234")["statusCode"] == 405


def test_unknown_route_is_404():
    assert call("GET", "/a/b/c")["statusCode"] == 404


def test_unexpected_error_is_500_without_leaking_details(monkeypatch):
    def boom():
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(handler, "get_service", boom)
    resp = create()
    assert resp["statusCode"] == 500 and "secret" not in resp["body"]