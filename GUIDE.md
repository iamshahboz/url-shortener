# URL Shortener on AWS Lambda: step-by-step guide

What you are building:

```
Client ──► API Gateway (throttled) ──► Lambda (Python) ──► DynamoDB
            POST /links        create a short link
            GET  /{code}       302 redirect + click counter
            GET  /links/{code} statistics
```

## Step 0. Prerequisites
- Python 3.12 (`python --version`)
- Node.js 18+ (`node --version`), only needed for the CDK CLI
- AWS CLI configured: `aws configure`, then `aws sts get-caller-identity` should print your account
- Windows: use WSL or Git Bash for the shell commands

## Step 1. Put the files in place
```
url-shortener/
├── app.py
├── cdk.json
├── requirements.txt
├── requirements-dev.txt
├── pyproject.toml
├── .gitignore
├── GUIDE.md
├── stacks/
│   ├── __init__.py                 (empty file)
│   └── url_shortener_stack.py
├── functions/shortener/
│   ├── handler.py
│   ├── service.py
│   └── validation.py
├── scripts/smoke_test.sh
└── tests/
    ├── conftest.py
    ├── test_validation.py
    ├── test_service.py
    └── test_handler.py
```

## Step 2. Install dependencies
```bash
cd url-shortener
python -m venv .venv
source .venv/bin/activate            # Git Bash on Windows: source .venv/Scripts/activate
pip install -r requirements.txt -r requirements-dev.txt
npm install -g aws-cdk
```

## Step 3. Run the tests (no AWS needed, DynamoDB is mocked by moto)
```bash
pytest
```
Expected: `62 passed`.

## Step 4. Bootstrap CDK (once per account and region)
```bash
cdk bootstrap
```
Skip this if you already bootstrapped this account/region before.

## Step 5. Deploy
```bash
cdk deploy
```
Answer `y` to the IAM changes prompt. Copy the outputs: `ApiUrl`, `TableName`, `FunctionName`.

## Step 6. Try it
Automatic check:
```bash
chmod +x scripts/smoke_test.sh
./scripts/smoke_test.sh <ApiUrl>
```
Or by hand (replace `<ApiUrl>`, keep the trailing path without a double slash):
```bash
# create
curl -X POST <ApiUrl>links -H 'Content-Type: application/json' \
  -d '{"url":"https://docs.aws.amazon.com/lambda/"}'

# with custom code and expiry
curl -X POST <ApiUrl>links -H 'Content-Type: application/json' \
  -d '{"url":"https://aws.amazon.com","custom_code":"aws","ttl_days":30}'

# open the short_url from the response in a browser, then:
curl <ApiUrl>links/aws        # stats
```

## Step 7. Look inside
- Logs: `aws logs tail /aws/lambda/<FunctionName> --follow`
- Data: DynamoDB console, open the table `<TableName>`, "Explore table items" to see `clicks` increase.

## Step 8. Understand the key design decisions
- **Atomic uniqueness:** `put_item` with `attribute_not_exists(code)` avoids races between concurrent requests.
- **One call per redirect:** `update_item` increments the counter and returns the URL together.
- **302, not 301:** browsers must not cache redirects, otherwise clicks would not be counted.
- **Expiry two ways:** DynamoDB TTL deletes old items (can lag up to ~48 h), and the code also checks `expires_at` on every request, returning 410 Gone.
- **Least-privilege IAM:** only PutItem, GetItem, UpdateItem on this one table.
- **Throttling:** 10 req/s (burst 20) on the API stage protects you from abuse and surprise bills.
- **Testable core:** the table and clock are injected into `LinkService`.

## Step 9. Ideas to extend it (portfolio upgrades)
1. AWS Lambda Powertools for structured logs, tracing and metrics
2. A custom domain (Route 53 + ACM) so links look like `sho.rt/abc`
3. API key or Cognito auth on `POST /links`
4. Click analytics: DynamoDB Streams to a second Lambda aggregating per-day counts
5. GitHub Actions deploy with OIDC, and an integration test that runs `smoke_test.sh`

## Troubleshooting
- **`cdk deploy` asks for bootstrap:** run Step 4.
- **403 "Missing Authentication Token":** your URL is wrong. Use the exact `ApiUrl` output (it ends with `/prod/`).
- **500 internal server error:** check Lambda logs (Step 7).
- **Short URL opens but redirect loops:** you shortened a link to the API itself; the service rejects that with 400.
- **Windows PowerShell and curl quoting problems:** use Git Bash or WSL.

## Step 10. Clean up
```bash
cdk destroy
```
Everything is deleted, including the table and logs. At demo scale the stack costs about nothing while it runs.