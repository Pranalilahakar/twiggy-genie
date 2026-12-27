# Gemini Provider Health Diagnosis

**Checked:** 2026-12-25
**Scope:** Configuration, preserved M6 evidence, and mocked retry behavior. No live Gemini request was made.

## 1. Root cause and evidence

The latest preserved M6 report, `backend/app/evals/reports/m6_report_20261225_232503.json`, selected 25 intents. It completed 1 API call and behaviorally scored 1 intent; the other 24 were infrastructure-unverified. The report records 24 infrastructure-unverified results and no safety violations. Its `error` field is the sanitized category `gemini_transient_error`, not a provider quota diagnosis.

The preserved stderr log, `twiggy-final-m6-20261225_231545.err.log`, contains 61 HTTP 429 status markers and 63 failed-model log records: 32 for `gemini-3.5-flash-lite` and 31 for `gemini-3.8-flash`. The log identifies provider client errors and `Too Many Requests`/HTTP 429, but does **not** identify:

- Requests-per-minute or tokens-per-minute exhaustion.
- Daily quota exhaustion.
- Billing or account restrictions.
- A `Retry-After` value.
- Model-specific unavailability.

Therefore the supported diagnosis is that the provider rejected requests with HTTP 429 during that run. The evidence does not distinguish a temporary rate limit from a quota or account-level cause. It would be inaccurate to claim quota exhaustion, billing restriction, or model unavailability without provider-side usage/error metadata.

Both configured model identifiers appear in the failed-model records from that run. Earlier preserved M6 reports show successful responses from both identifiers, which is evidence of historical availability, not proof that either is currently available.

## 2. API-key configuration

- `GEMINI_API_KEY`: **present** in the backend environment configuration at inspection time. Its value was not displayed or recorded here.
- `backend/.env.example` contains an empty placeholder for this variable.
- No `.env` file was changed.

## 3. Model configuration assessment

The application configures these models, in fallback order:

1. `gemini-3.5-flash-lite`
2. `gemini-3.8-flash`

Both configured identifiers are non-empty. Both appear as successful `model_used` values in earlier preserved M6 reports. The installed `google-genai` SDK version is **3.12.0**. The SDK does not establish current model availability merely from these strings; no live model-list or generation check was made. No model name was changed.

The latest M6 report has `model_used: null` on its infrastructure-unverified entries because generation did not yield a successful model response; this does not independently show that either identifier is invalid.

## 4. Timeout, retry, and fallback assessment

Current `backend/app/agent/genie.py` settings are:

- Request timeout: **30,000 ms**.
- Application retries: **2 retries** after the initial attempt, with **1 s** and **2 s** backoff.
- Fallback: bounded to the two configured model identifiers.
- SDK retry configuration: **1 attempt**, limited to HTTP 408 and 5xx statuses; 429 is excluded.
- HTTP 429: converted to a rate-limit error and stops immediately without trying the fallback model.
- HTTP 408, 5xx, and network/timeout failures: bounded retry, then bounded fallback.
- HTTP 400, 401, 403, and 404: treated as permanent provider errors and not retried.

The retry wrapper surrounds only `generate_content`; MCP tool dispatch occurs outside that wrapper. Thus an API retry does not automatically replay `add_to_cart`, `remove_from_cart`, `place_order`, or other tool operations, and does not bypass order-confirmation checks.

Application log calls record the model, attempt, status, safe error category, and exception class, not the provider response body or API key. The normal Genie turn handler logs only the exception class and returns a generic user-facing error. The retry helper keeps the original exception chained internally, so future logging must continue to avoid logging exception text or tracebacks containing provider responses.

The preserved M6 log predates the current `genie.py` modification (the log was written at 23:25 local time; the current file timestamp is 23:33). Its repeated failed-model entries therefore describe the evaluated run, not the current retry implementation. The source review found no evidence that the current retry wrapper bypasses safety checks. The targeted mocked tests below verify the current immediate 429 stop and bounded 503 retry/fallback.

## 5. Tests executed

Using `twiggy_genie_test_db` as the test-process database target:

```text
2 passed, 67 deselected
```

The two tests cover:

- HTTP 429 stops after the first model call without trying the fallback.
- HTTP 503 receives bounded retries and then uses the fallback model.

No live Gemini request, M6 evaluation, database write, or order placement was performed. Python compilation and `git diff --check` are run after this report is added.

## 6. Live testing and five-intent readiness

Live testing was **not performed**. The preserved evidence is a recent run with repeated HTTP 429 responses, and available evidence does not establish that provider quota or availability has recovered. In accordance with the controlled-test gate, no generation request was made.

The five harmless prompts are **not yet approved or ready to run**. First check the provider account's usage/quota and billing status, or obtain other current provider-side evidence that generation is available. If that check is clear, request explicit approval before making any live generation request. Do not run the full 25-intent M6 evaluation automatically.

## 7. Remaining blockers

1. The exact reason behind the HTTP 429 responses is unknown without provider-side quota, usage, billing, or detailed response metadata.
2. Current model availability has not been checked live.
3. No approved live generation test has been performed.

## 8. Recommended next action

Check the Gemini project/account quota and billing status in the provider console without sharing credentials. If it indicates a healthy available quota and no restriction, explicitly approve a maximum of five harmless, sequential prompts. Record model, success/failure, safe status/category, latency, and fallback use. Only if all five pass should a 25-intent M6 evaluation be considered.
