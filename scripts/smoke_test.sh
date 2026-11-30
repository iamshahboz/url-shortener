#!/usr/bin/env bash
# Usage: ./scripts/smoke_test.sh <ApiUrl>   (the ApiUrl output printed by `cdk deploy`)
set -euo pipefail

API_URL="${1:?Usage: ./scripts/smoke_test.sh https://<id>.execute-api.<region>.amazonaws.com/prod/}"
API_URL="${API_URL%/}"

echo "== health";   curl -s "$API_URL/"; echo

echo "== create"
RESP=$(curl -s -X POST "$API_URL/links" \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://docs.aws.amazon.com/lambda/","ttl_days":7}')
echo "$RESP"
CODE=$(echo "$RESP" | sed -E 's/.*"code": ?"([^"]+)".*/\1/')

echo "== redirect (expect 302 + Location)"
curl -s -o /dev/null -D - "$API_URL/$CODE" | grep -iE '^(HTTP|location)'
curl -s -o /dev/null "$API_URL/$CODE"

echo "== stats (clicks should be 2)"
curl -s "$API_URL/links/$CODE"; echo

echo "== validation error (expect 400)"
curl -s -X POST "$API_URL/links" -H 'Content-Type: application/json' -d '{"url":"ftp://nope"}'; echo

echo "== unknown code (expect 404)"
curl -s "$API_URL/doesnotexist"; echo