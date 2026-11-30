"""API Gateway (REST, proxy integration) entry point.

Routes
  GET  /                  health check
  POST /links             create a short link   body: {"url", "custom_code"?, "ttl_days"?}
  GET  /links/{code}      link statistics
  GET  /{code}            302 redirect to the original URL (and counts the click)
"""
import base64
import json
import logging
import os
from functools import lru_cache

import boto3

from service import CodeTakenError, LinkExpired, LinkNotFound, LinkService
from validation import (
    ValidationError,
    is_valid_code,
    validate_code,
    validate_ttl_days,
    validate_url,
)

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


@lru_cache(maxsize=1)
def get_service() -> LinkService:
    # Created once per container and reused across warm invocations.
    table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return LinkService(table)


def _response(status: int, body: dict | None = None, headers: dict | None = None) -> dict:
    out_headers = {"Content-Type": "application/json"}
    out_headers.update(headers or {})
    return {
        "statusCode": status,
        "headers": out_headers,
        "body": json.dumps(body) if body is not None else "",
    }


def _error(status: int, message: str) -> dict:
    return _response(status, {"error": message})


def _parse_body(event: dict) -> dict:
    try:
        raw = event.get("body") or ""
        if raw and event.get("isBase64Encoded"):
            raw = base64.b64decode(raw).decode("utf-8")
        data = json.loads(raw) if raw else {}
    except ValueError as exc:
        raise ValidationError("body must be valid JSON") from exc
    if not isinstance(data, dict):
        raise ValidationError("body must be a JSON object")
    return data


def _base_url(event: dict) -> str:
    ctx = event.get("requestContext") or {}
    domain = ctx.get("domainName", "localhost")
    stage = ctx.get("stage", "")
    return f"https://{domain}/{stage}".rstrip("/")


def create_link(event: dict) -> dict:
    data = _parse_body(event)
    ctx = event.get("requestContext") or {}
    url = validate_url(data.get("url"), own_host=ctx.get("domainName"))
    custom_code = data.get("custom_code")
    if custom_code is not None:
        custom_code = validate_code(custom_code)
    ttl_days = data.get("ttl_days")
    if ttl_days is not None:
        ttl_days = validate_ttl_days(ttl_days)

    item = get_service().create(url, custom_code, ttl_days)
    logger.info("created link code=%s", item["code"])
    return _response(
        201,
        {
            "code": item["code"],
            "short_url": f"{_base_url(event)}/{item['code']}",
            "url": item["url"],
            "expires_at": item.get("expires_at"),
        },
    )


def redirect(code: str) -> dict:
    if not is_valid_code(code):
        return _error(404, "link not found")
    url = get_service().resolve(code)
    # 302 (not 301): browsers must not cache it, otherwise clicks would not be counted.
    return {
        "statusCode": 302,
        "headers": {"Location": url, "Cache-Control": "no-store"},
        "body": "",
    }


def link_stats(code: str) -> dict:
    if not is_valid_code(code):
        return _error(404, "link not found")
    return _response(200, get_service().stats(code))


def route(event: dict) -> dict:
    method = event.get("httpMethod", "")
    path = (event.get("path") or "/").rstrip("/") or "/"
    parts = [p for p in path.split("/") if p]

    if path == "/":
        return _response(200, {"status": "ok", "service": "url-shortener"}) if method == "GET" \
            else _error(405, "method not allowed")
    if parts == ["links"]:
        return create_link(event) if method == "POST" else _error(405, "method not allowed")
    if len(parts) == 2 and parts[0] == "links":
        return link_stats(parts[1]) if method == "GET" else _error(405, "method not allowed")
    if len(parts) == 1:
        return redirect(parts[0]) if method == "GET" else _error(405, "method not allowed")
    return _error(404, "not found")


def handler(event, context):
    try:
        return route(event)
    except ValidationError as exc:
        return _error(400, str(exc))
    except CodeTakenError:
        return _error(409, "that custom_code is already taken")
    except LinkNotFound:
        return _error(404, "link not found")
    except LinkExpired:
        return _error(410, "link has expired")
    except Exception:  # noqa: BLE001 - last-resort handler, never leak internals to the client
        logger.exception("unhandled error")
        return _error(500, "internal server error")