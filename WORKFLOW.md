# URL Shortener: How It Works and How to Use It

## 1. What is this project?

A **serverless URL shortener**. You give it a long web address, and it gives you back a short link. Anyone who opens the short link is sent to the original long address.

```
Long URL:   https://example.com/blog/2026/11/some/very/long/article-title?utm_source=newsletter
                                          │
                                          ▼  (you send it to the API)
Short URL:  https://abc123xyz.execute-api.eu-central-1.amazonaws.com/prod/aB3xK9q
```

It is built entirely from managed AWS services. There are no servers to run, patch or pay for while idle: you are charged per request, and at demo scale that is close to zero.

It also gives you extras:

- **Click counting**: every redirect is counted.
- **Custom codes**: choose your own, like `/prod/summer-sale`.
- **Expiry**: links can expire automatically after 1 to 365 days.
- **Statistics**: look up the clicks and details of any link.

> This project is an **API**, not a website. You use it with `curl`, PowerShell, Postman, or by opening short links in a browser. There is no page to type into (a simple web page could be added later).

---

## 2. Architecture

```
                         ┌────────────────────────────────────────────┐
                         │                  AWS Cloud                 │
                         │                                            │
  You / any client       │   ┌──────────────┐     ┌──────────────┐    │     ┌──────────────┐
  (curl, browser) ───────┼──►│ API Gateway  │────►│    Lambda    │────┼────►│   DynamoDB   │
   HTTPS request         │   │ (throttled)  │     │   (Python)   │    │     │ (links table)│
                         │   └──────────────┘     └──────┬───────┘    │     └──────────────┘
  ◄──────────────────────┼───────────────────────────────┘            │
   JSON or 302 redirect  │                               │            │
                         │                        ┌──────▼───────┐    │
                         │                        │  CloudWatch  │    │
                         │                        │     Logs     │    │
                         │                        └──────────────┘    │
                         └────────────────────────────────────────────┘
```

---

## 3. AWS services involved

| Service | What it does in this project |
|---|---|
| **API Gateway** (REST API, stage `prod`) | The public HTTPS entry point. Receives requests, limits them to 10 requests/second (burst 20), and forwards them to Lambda. |
| **Lambda** (Python 3.12) | Runs the code: validates input, generates codes, reads and writes the database, returns responses. |
| **DynamoDB** | Stores one item per short link: code, original URL, click count, creation time and expiry. Uses pay-per-request billing and automatic expiry cleanup (TTL). |
| **IAM** | Gives the Lambda permission to do only `PutItem`, `GetItem` and `UpdateItem` on this one table, nothing else. |
| **CloudWatch Logs** | Stores the Lambda's logs for 2 weeks, so you can debug. |
| **CloudFormation** | Creates and manages all of the above as a single stack called `UrlShortener`. |
| **S3** (via CDK bootstrap) | Holds the uploaded Lambda code during deployment. |

Infrastructure is defined in Python with the **AWS CDK**, so the whole setup is reproducible with `cdk deploy` and removable with `cdk destroy`.

---

## 4. How it works (the workflows)

### 4.1 Creating a short link

1. You send `POST /links` with a JSON body containing the long URL.
2. API Gateway checks the rate limit and passes the request to Lambda.
3. Lambda **validates** the input:
   - URL must start with `http://` or `https://`, have a host name, be at most 2048 characters, contain no spaces, and contain no embedded credentials.
   - It must not point back to this service itself (prevents redirect loops).
   - The optional `custom_code` must be 3 to 32 characters (letters, digits, `_`, `-`) and not a reserved word.
   - The optional `ttl_days` must be a whole number from 1 to 365.
4. Lambda picks a **random 7-character code** (from 62 letters and digits, about 3.5 trillion combinations), or uses your custom code.
5. Lambda saves the item to DynamoDB with a **conditional write** ("only if this code doesn't exist yet"). This makes the uniqueness check atomic, so two simultaneous requests can never get the same code. If a random code collides, it retries up to 5 times. If your custom code is taken, you get a 409 error.
6. Lambda returns **201 Created** with the short URL.

### 4.2 Opening a short link (the redirect)

1. Someone opens `…/prod/aB3xK9q` in a browser.
2. Lambda runs **one** DynamoDB update that does three things together: checks the link exists and has not expired, adds 1 to the click counter, and returns the original URL.
3. Lambda replies with **HTTP 302** and a `Location` header pointing to the original URL.
4. The browser follows it automatically and the user lands on the original page.

A 302 (temporary redirect) is used instead of 301 (permanent) on purpose: browsers cache permanent redirects, which would hide repeat visits and break click counting.

### 4.3 Viewing statistics

`GET /links/{code}` returns the original URL, click count, creation time, expiry time and whether the link has expired. Stats keep working for expired links until DynamoDB deletes them.

### 4.4 Expiry

If you set `ttl_days`, an `expires_at` timestamp is stored. Expiry is enforced in two ways:

- **On every request**: Lambda refuses expired links with **410 Gone**, immediately.
- **Cleanup**: DynamoDB's TTL feature deletes expired items in the background (this can lag by up to about 48 hours, which is why the first check exists).

---

## 5. API reference

Replace `<ApiUrl>` with the value printed by `cdk deploy`. It looks like
`https://abc123xyz.execute-api.eu-central-1.amazonaws.com/prod/` and already ends with `/`.

### `GET /`: health check
Response `200`: `{"status": "ok", "service": "url-shortener"}`

### `POST /links`: create a short link

Request body (JSON):

| Field | Required | Description |
|---|---|---|
| `url` | yes | The long URL. Must start with `http://` or `https://`. |
| `custom_code` | no | Your own code, 3 to 32 characters: letters, digits, `_`, `-`. |
| `ttl_days` | no | Whole number 1 to 365. The link expires after that many days. |

Response `201`:
```json
{
  "code": "aB3xK9q",
  "short_url": "https://abc123xyz.execute-api.eu-central-1.amazonaws.com/prod/aB3xK9q",
  "url": "https://example.com/blog/some/very/long/article",
  "expires_at": null
}
```

### `GET /{code}`: use a short link
Response `302` with a `Location` header, and the click is counted. Normally you just open this in a browser.

### `GET /links/{code}`: statistics
Response `200`:
```json
{
  "code": "aB3xK9q",
  "url": "https://example.com/blog/some/very/long/article",
  "clicks": 5,
  "created_at": 1800000000,
  "expires_at": null,
  "expired": false
}
```
Timestamps are Unix epoch seconds.

### Error responses

All errors look like `{"error": "message"}`.

| Status | Meaning | Typical cause |
|---|---|---|
| `400` | Bad request | Invalid URL (for example missing `https://`), invalid `custom_code` or `ttl_days`, broken JSON |
| `404` | Not found | Unknown code, or unknown route |
| `405` | Method not allowed | For example `DELETE /links` |
| `409` | Conflict | `custom_code` is already taken |
| `410` | Gone | The link has expired |
| `429` | Too many requests | Rate limit exceeded (returned by API Gateway) |
| `500` | Server error | Unexpected problem; details are in the Lambda logs, never sent to the client |

---

## 6. Step-by-step usage

### Part A: Deploy it (one time)

1. **Install the tools:** Python 3.12, Node.js (LTS), and the AWS CLI. Configure the CLI with `aws configure` and check with `aws sts get-caller-identity`.
2. **Set up the project:**
   ```
   python -m venv venv
   venv\Scripts\activate          (Git Bash / macOS / Linux: source venv/bin/activate)
   pip install -r requirements.txt -r requirements-dev.txt
   npm install -g aws-cdk
   ```
3. **Run the tests:** `pytest` (no AWS needed).
4. **Bootstrap CDK once per account and region:** `cdk bootstrap`
5. **Deploy:** `cdk deploy`, then answer `y` to the IAM approval prompt.
6. **Copy the `ApiUrl`** from the outputs.

### Part B: Create a short link

Pick the option that matches your terminal.

**Git Bash / macOS / Linux**
```bash
curl -X POST "<ApiUrl>links" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://example.com/blog/some/very/long/article"}'
```

**Windows PowerShell**
```powershell
Invoke-RestMethod -Method Post -Uri "<ApiUrl>links" `
  -ContentType "application/json" `
  -Body '{"url":"https://example.com/blog/some/very/long/article"}'
```

**Windows Command Prompt**
```
curl -X POST "<ApiUrl>links" -H "Content-Type: application/json" -d "{\"url\":\"https://example.com/blog/some/very/long/article\"}"
```

Optional fields, for example a custom code that expires in 30 days (Git Bash):
```bash
curl -X POST "<ApiUrl>links" -H "Content-Type: application/json" \
  -d '{"url":"https://aws.amazon.com","custom_code":"aws","ttl_days":30}'
```

### Part C: Use the short link

Copy `short_url` from the response and paste it into a browser. You are redirected to the original page.

### Part D: Check the statistics

```bash
curl "<ApiUrl>links/aB3xK9q"
```
PowerShell: `Invoke-RestMethod "<ApiUrl>links/aB3xK9q"`

### Part E: Run the automatic smoke test (Git Bash or WSL)

```bash
./scripts/smoke_test.sh <ApiUrl>
```
It creates a link, follows the redirect twice, reads the stats (expect 2 clicks), and also checks the 400 and 404 cases.

### Part F: Look under the hood

- **Logs:** `aws logs tail /aws/lambda/<FunctionName> --follow`
- **Data:** open the DynamoDB console, select the table, and choose "Explore table items" to watch `clicks` grow.

### Part G: Remove everything

```
cdk destroy
```
This deletes the stack, including the table and its data, so you stop paying for anything. Run it when you are done experimenting.

---

## 7. What is stored in DynamoDB

One item per link:

| Attribute | Example | Notes |
|---|---|---|
| `code` | `aB3xK9q` | Partition key, unique |
| `url` | `https://example.com/...` | The original long URL |
| `clicks` | `5` | Incremented on every redirect |
| `created_at` | `1800000000` | Unix timestamp (seconds) |
| `expires_at` | `1802592000` | Only present if `ttl_days` was set; used for TTL cleanup |

---

## 8. Security and limits

- **The API is public and has no login.** Anyone who knows the `ApiUrl` can create links, and anyone with a short link can open it. Rate limiting (10 requests/second, burst 20) limits abuse, but if you want only yourself to create links, add an API key or Cognito authentication to `POST /links`. Avoid sharing the `ApiUrl` publicly until you do.
- **Least-privilege access:** the Lambda can only put, get and update items in this one table.
- **Input is validated** before it touches the database, and internal errors are never leaked to clients.
- **Open redirect risk:** like any shortener, links can point to any `http(s)` site. For a public service, consider adding URL reputation checks.
- **Short links use the API Gateway domain** and include the stage name (`/prod/`). For links like `sho.rt/abc`, add a custom domain (Route 53 and an ACM certificate).

---

## 9. Project structure

```
url-shortener/
├── app.py                        CDK entry point
├── cdk.json                      Tells CDK how to run the app
├── requirements.txt              CDK libraries
├── requirements-dev.txt          Test libraries (pytest, moto)
├── pyproject.toml                Test and lint settings
├── stacks/
│   └── url_shortener_stack.py    Defines all AWS resources
├── functions/shortener/
│   ├── handler.py                Lambda entry point and request routing
│   ├── service.py                Business logic and DynamoDB access
│   └── validation.py             Input validation rules
├── scripts/
│   └── smoke_test.sh             End-to-end check against the deployed API
├── tests/                        62 unit tests (DynamoDB mocked with moto)
├── GUIDE.md                      Setup guide
└── WORKFLOW.md                   This document
```

---

## 10. Cost

At demo scale the cost is close to zero: Lambda, API Gateway and DynamoDB (pay-per-request) charge only when requests happen, and the free tier covers light use. Logs and the bootstrap bucket add only cents per month at most. Run `cdk destroy` if you no longer need it.

---

## 11. Quick FAQ

**Is this a website?** No. It is an API. You call it with `curl`, PowerShell or Postman, and short links work in any browser.

**Why is my short URL still long?** The domain is the API Gateway address. Only the path is short. Use a custom domain to shorten the whole link.

**Can other people use it?** Yes, anyone with the `ApiUrl`. Add authentication if you want to restrict creating links.

**Why did my URL get a 400 error?** Most often it is missing `https://`. For example, send `https://example.com/page`, not `example.com/page`.

**Do links last forever?** Yes, unless you set `ttl_days`, in which case they expire (410 Gone) and are cleaned up automatically.

**How do I extend it?** Ideas: a small web front end, API key or login on link creation, custom domain, per-day click analytics using DynamoDB Streams, and Lambda Powertools for structured logging and tracing.