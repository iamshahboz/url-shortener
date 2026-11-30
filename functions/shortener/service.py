"""Business logic on top of DynamoDB. The table and clock are injected, so tests are easy."""
import secrets
import string
import time

from botocore.exceptions import ClientError

ALPHABET = string.ascii_letters + string.digits  # 62 chars; 62^7 is about 3.5 trillion codes
CODE_LENGTH = 7
MAX_ATTEMPTS = 5
CONDITION_FAILED = "ConditionalCheckFailedException"


class CodeTakenError(Exception):
    """Custom code already exists (HTTP 409)."""


class LinkNotFound(Exception):
    """No such code (HTTP 404)."""


class LinkExpired(Exception):
    """Code existed but its TTL has passed (HTTP 410)."""


def _is_condition_failure(exc: ClientError) -> bool:
    return exc.response.get("Error", {}).get("Code") == CONDITION_FAILED


class LinkService:
    def __init__(self, table, clock=time.time):
        self._table = table
        self._clock = clock

    @staticmethod
    def _new_code() -> str:
        return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))

    def create(self, url: str, custom_code: str | None = None, ttl_days: int | None = None) -> dict:
        now = int(self._clock())
        item = {"url": url, "clicks": 0, "created_at": now}
        if ttl_days:
            item["expires_at"] = now + ttl_days * 86400

        # A conditional write makes "check + insert" atomic: no race between two requests.
        attempts = 1 if custom_code else MAX_ATTEMPTS
        for _ in range(attempts):
            item["code"] = custom_code or self._new_code()
            try:
                self._table.put_item(
                    Item=item,
                    ConditionExpression="attribute_not_exists(#c)",
                    ExpressionAttributeNames={"#c": "code"},
                )
                return item
            except ClientError as exc:
                if not _is_condition_failure(exc):
                    raise
        if custom_code:
            raise CodeTakenError(custom_code)
        raise RuntimeError("could not generate a unique code")

    def resolve(self, code: str) -> str:
        """Return the target URL and count the click, in ONE DynamoDB call."""
        now = int(self._clock())
        try:
            resp = self._table.update_item(
                Key={"code": code},
                UpdateExpression="ADD #clicks :one",
                ConditionExpression="attribute_exists(#c) AND "
                "(attribute_not_exists(#exp) OR #exp > :now)",
                ExpressionAttributeNames={"#c": "code", "#clicks": "clicks", "#exp": "expires_at"},
                ExpressionAttributeValues={":one": 1, ":now": now},
                ReturnValues="ALL_NEW",
            )
            return resp["Attributes"]["url"]
        except ClientError as exc:
            if not _is_condition_failure(exc):
                raise
        # Condition failed: either it never existed or it expired. Tell them apart.
        if "Item" not in self._table.get_item(Key={"code": code}):
            raise LinkNotFound(code)
        raise LinkExpired(code)

    def stats(self, code: str) -> dict:
        item = self._table.get_item(Key={"code": code}).get("Item")
        if not item:
            raise LinkNotFound(code)
        expires_at = int(item["expires_at"]) if "expires_at" in item else None
        return {
            "code": item["code"],
            "url": item["url"],
            "clicks": int(item["clicks"]),
            "created_at": int(item["created_at"]),
            "expires_at": expires_at,
            "expired": expires_at is not None and expires_at <= int(self._clock()),
        }