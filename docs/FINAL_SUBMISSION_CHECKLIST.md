# Final Submission Checklist

Use this checklist to distinguish implemented local behavior from behavior
that has not been externally verified. Do not describe the application as
production-ready based only on local tests.

## Implemented locally

- [x] Authenticated profile creation and per-user data ownership.
- [x] Restaurant search and menu browsing from the local challenge catalogue.
- [x] Diet and allergen filtering, with server-side revalidation.
- [x] Cart add, quantity update, remove, view, and clear operations.
- [x] Server-priced, user-owned order previews with a 10-minute expiry.
- [x] Explicit confirmation before placement and additional confirmation
  above ₹2,000; no automatic order placement.
- [x] Local synthetic order tracking and cancellation while the order is
  cancellable.
- [x] Nine typed, bearer-authenticated MCP tools.
- [x] User/session-scoped persisted Genie conversation history with bounds,
  credential redaction for new messages, and expiry.
- [x] Seeded catalogue files are present; the test database preflight read
  120 restaurants and 3,000 dishes.

These are implementation claims, not evidence of external restaurant, payment, Gemini, or hosted application integrations.

## Provisioned database

- [x] Supabase production project provisioned in Mumbai.
- [x] All 11 application tables created.
- [x] Original catalogue imported: 120 restaurants and 3,000 dishes.
- [x] Separate production-configured backend process connected and passed health and unauthenticated-access checks.
- [x] Vercel backend and frontend projects are deployed. Backend health and frontend HTTP smoke checks passed. Authenticated production MCP initialization, all nine expected tools, and read-only restaurant search were verified.

## Automated test evidence from this preparation batch

- [x] Backend full suite: **125 passed** using `backend\venv\Scripts\python.exe`.
- [x] Before tests, a read-only connection verified
  `current_database() = twiggy_genie_test_db`, all 11 model tables existed,
  and the catalogue counts were 120 restaurants / 3,000 dishes. The test
  configuration was explicitly directed to this database. No schema
  initialization was needed by the preflight.
- [x] Frontend Vitest: **11 passed**.
- [x] Frontend lint: `npm run lint` passed.
- [x] Frontend production build: `npm run build` passed with output directed
  to a unique temporary directory outside the repository; the existing
  `frontend/dist` was not overwritten.
- [x] MCP protocol/auth/typed-argument tests are included in the backend
  suite; initialization, all nine tools, authentication rejection, and
  invalid typed arguments are covered.
- [x] `git diff --check` is run after these documentation files are added.

Backend unit/API tests may create synthetic test records only in the isolated
test database. No real orders or external restaurant requests were made.

## Browser evidence

- [ ] Fresh Playwright browser test for this submission batch.
- [x] Existing `frontend/test-results/.last-run.json` contains a prior
  `passed` status, last written 2026-12-25 at 23:19, but it does not record a
  test count and was not freshly produced in this batch. Treat it as
  historical, not current browser-test evidence.
- [ ] Before presenting fresh browser evidence, run the E2E flow in a
  controlled local setup using only `twiggy_genie_test_db`. The existing flow
  explicitly creates a synthetic order after user confirmation. Do not
  redirect it to the original database or stop an unrelated process to free a
  port.

## MCP verification evidence

- [x] Production MCP smoke test passed: authenticated initialization, all nine expected tools, and read-only search returned 20 Pune restaurants.

- [x] Backend tests verify Streamable HTTP initialization and `tools/list`
  with exactly the nine expected tool names.
- [x] Backend tests verify missing and invalid bearer tokens are rejected.
- [x] Backend tests verify typed invalid arguments are rejected.
- [ ] The standalone `backend\scripts\mcp_protocol_check.py` smoke client was
  not run in this batch. Run it only against a local backend configured for
  `twiggy_genie_test_db`; it creates and then deletes a synthetic profile and
  does not place an order.

## M6 and Gemini evidence

- [x] Latest preserved report: 25 selected; **1 passed, 0 behaviorally
  failed, 24 infrastructure-unverified** (`gemini_transient_error`).
- [x] Only 1 intent was behaviorally scored. Do not present the result as
  25/25 or as a representative 100% M6 success rate.
- [x] The report records 0 tool calls; actual token usage and cost are
  unavailable.
- [x] No new M6 evaluation was run in this preparation batch; the preserved M6 report is disclosed separately.
- [x] No new live Gemini request was made during this preparation batch. A prior website Genie request succeeded. Gemini's current availability is
  unverified; do not claim it is working until a successful live request is
  observed after the provider issue is checked.

## Deployment and external integrations

- [x] Supabase production database provisioning completed: 11 tables, 120 restaurants, and 3,000 dishes.
- [x] A separate production-configured backend process passed local health and unauthenticated-access checks against Supabase.
- [x] Vercel backend and frontend projects have been deployed. Backend /health and frontend HTTP smoke checks passed.
- [x] Hosted backend and frontend smoke checks passed. Authenticated production MCP initialization, all nine expected tools, and read-only restaurant search passed.
- [x] Limitation confirmed and disclosed: payment processing, real restaurant ordering, and fulfilment are not
  implemented.
- [x] Disclosure recorded: provider quota/account status and live Gemini availability remain unknown.
- [x] Production environment variables and CORS origins are configured securely outside the repository.

## Presentation evidence to capture

- [ ] Restaurant search results from the local catalogue.
- [ ] A menu with prices and eligibility information.
- [ ] Cart contents and updated subtotal.
- [ ] Preview total, budget state, expiry, and explicit confirmation
  requirement.
- [ ] If demonstrating tracking/cancellation, label the order
  **synthetic/local-only**, and capture both `PLACED` and `CANCELLED`.
- [ ] Sanitized MCP output showing nine tools and the validation result.
- [ ] Fresh backend/frontend test output and, separately, a fresh browser
  test report if the E2E test is safely rerun.
- [ ] No screenshot or recording contains bearer tokens, API keys,
  database URLs, `.env` content, or authorization headers.

## Disclose during submission

1. Gemini had repeated HTTP 429 evidence in the preserved run, but the exact
   provider-side cause and current availability are unverified.
2. Twenty-four of the latest report's 25 intents are infrastructure-
   unverified; only one was behaviorally scored.
3. There is no payment or external restaurant fulfilment integration.
4. The application is deployed to Vercel, with Supabase as its production database. Backend health and frontend HTTP smoke checks passed. Authenticated production MCP initialization, all nine expected tools, and read-only restaurant search passed.
5. The browser E2E flow was not freshly run in this batch.
6. Credential redaction applies to new messages; older persisted session
   history is not retroactively scrubbed.

## Next manual steps

1. Start the backend and frontend against `twiggy_genie_test_db`; configure
   exact local CORS and frontend API origins privately.
2. Rehearse the preview-only flow. If a tracking/cancellation demo is needed,
   create only one explicitly confirmed synthetic test-database order and
   cancel it immediately.
3. Run the MCP smoke client against the same local backend and test database.
4. Arrange a controlled Playwright run without interfering with existing
   processes; verify its backend points only to `twiggy_genie_test_db`.
5. Separately check provider quota/account status after the expected reset.
   Request approval before any live Gemini prompt, and do not run M6 until
   live readiness is established and approved.
6. Treat cloud provisioning, deployment, and real integrations as separate
   future tasks requiring explicit approval.
