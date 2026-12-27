# Vercel Deployment Readiness — Compatibility Implementation

**Audit date:** 2026-12-26
**Status:** Compatibility changes are implemented. No deployment, provisioning, external database access, live Gemini request, or order placement was performed.

## Executive assessment

The React/Vite frontend and FastAPI backend are intended to deploy as two separate Vercel Hobby projects from this repository, using `frontend` and `backend` as their respective root directories. Vercel's Python runtime supports the FastAPI ASGI application at `app/main.py`. The Supabase production database in Mumbai is already provisioned and has been connection-tested from a separate production-configured backend process. Its connection credentials and frontend/backend environment variables have not yet been configured in Vercel.

The compatibility work removes the local-URL production fallback, configures exact-origin CORS, bounds production database pooling, persists Genie session state, and packages the original datasets under the backend root. The project is **not yet ready for deployment**; external setup and hosted-runtime verification remain:

1. A new database needs the additive `genie_sessions` table created before chat traffic; the repository has no versioned migration system.
2. The application has not been tested against Supabase's transaction pooler or a Vercel runtime.
3. The optional SSE endpoint can stream on Vercel, but currently allows a 120-second stream with no heartbeat; the frontend does not use it for ongoing tracking.
4. Transient retries across up to six Genie tool rounds can exceed the browser's 180-second timeout and Vercel Hobby's 300-second maximum invocation duration.
5. The latest preserved Gemini run returned repeated HTTP 429 errors. A zero-cost Gemini quota and current availability are not established.
6. Vercel Hobby is restricted to personal or noncommercial use. Its terms also say submitted content on Hobby may be used for AI/model training and shared with third parties for product improvement; evaluate this before processing real user chats, profile data, bearer tokens, or order details there.

For a synthetic, noncommercial challenge demonstration, the overall architecture is feasible on free tiers after the checklist below. It is not presently suitable to promise durable chat continuity or uninterrupted live order streaming.

## 1. Existing deployment shape

### Frontend

- `frontend/package.json` defines Vite scripts: `npm run build` and `npm run lint`; a `package-lock.json` is present.
- `frontend/vite.config.js` uses the React Vite plugin and does not override the default build output, `dist`.
- `frontend/src/lib/api.js` uses the local backend only in Vite development. A production build requires a valid HTTPS `VITE_API_BASE_URL`; the Vite config rejects missing, credential-bearing, non-HTTPS, or path-based values rather than embedding localhost.
- There is no Vite proxy configuration; the deployed frontend calls the backend directly.
- The frontend keeps its bearer token in `sessionStorage` and sends it in the `Authorization` header. Use HTTPS and do not put credentials in `VITE_*` variables; Vite embeds those values into browser assets.

**Recommendation:** Create an independent Vercel project with root directory `frontend`. Use `npm ci`, `npm run build`, and output directory `dist`. Vercel's Vite preset can detect this project; no custom output directory is needed.

### Backend and routes

- `backend/app/main.py` exports `app = FastAPI(...)`, registers the REST routers, configures CORS, mounts MCP under `/mcp`, and defines `/health`.
- Vercel's Python runtime documentation recognizes `app/main.py` under the project root's `app/` directory as an ASGI entrypoint. FastAPI is detected from `backend/requirements.txt`; Vercel's FastAPI preset does not require a custom build command or output directory.
- The normal `/api/...` JSON routes can be served by that FastAPI application. Authentication dependencies and database ownership filters remain application-enforced; Vercel does not replace them.
- `DATABASE_URL` is required during application configuration. Production must set it before requests can import the app. Set `APP_ENV=production`, `DEBUG=false`, and production CORS origins explicitly. `DEBUG` currently defaults to `true`, and SQLAlchemy echo follows that setting.
- `backend/.python-version` now specifies Python 3.12. Dependency versions remain unpinned; a dependency lock and deployed-runtime test remain future work.
- `/health` reports process health only; it does not verify database readiness or Gemini availability.

**Recommendation:** Create a separate Vercel project with root directory `backend`. Keep Vercel's Python/FastAPI build and output settings at their defaults. Set Python 3.12 explicitly. A new API wrapper is not required by the current documented entrypoint rules, but verify route resolution and the lifespan behavior using a local Vercel runtime before publishing.

### Frontend/backend CORS

`CORS_ORIGINS` defaults to the two local Vite origins. The backend now validates exact HTTP(S) origins, rejects wildcards, paths, and credentials, normalizes a trailing slash, and requires HTTPS for non-loopback production origins. If production is configured with only loopback origins, startup emits a warning; the deployed browser will still be blocked until the frontend's exact origin is added. Credentialed CORS remains enabled, and bearer authentication and ownership checks remain the actual access controls.

## 2. API, Genie, MCP, and order tracking on a serverless runtime

### Genie conversation state

Genie history and the shown-preview pointer are stored in the additive `genie_sessions` PostgreSQL table, keyed by `(user_id, session_id)`. API session IDs must be canonical 36-character UUIDv4 strings (hyphenated hexadecimal; uppercase input is normalized). History is capped at 30 Gemini content entries and 64 KiB of serialized UTF-8 data; trimming starts only at a user-turn boundary. Recognized credential formats in new user messages are redacted before Gemini or persistence. The table contains no bearer token and stores only the existing preview ID, not a second copy of preview data. Session reads, writes, and deletes are scoped by both identifiers; deleting a user cascades to its sessions. Existing `OrderPreview` ownership, expiry, cart-change validation, explicit confirmation, and high-value confirmation remain in force.

`create_tables.py` creates the new table when run as an explicit schema setup step. The project still has no versioned migration system, so provisioned databases must be updated deliberately before chat requests. Sessions expire lazily after 30 days of inactivity; an expired session is removed only when that same user/session is loaded. A stale concurrent write returns HTTP 409, an oversized history returns HTTP 413, and storage failures return HTTP 503. Each response advises checking cart/order state before retrying because a preceding tool mutation may already have completed. Existing records are not retroactively scanned for pasted credentials.

### MCP Streamable HTTP

The app mounts the MCP ASGI application at `/mcp`. `build_mcp_asgi_app()` enables `stateless_http=True` and JSON responses; `MCPBearerAuthMiddleware` authenticates each request by hashing the bearer token and resolving an active user, then scopes the user with a request `ContextVar` and resets it in `finally`. This avoids relying on an MCP session being pinned to one serverless instance. The typed tool definitions and shared execution functions remain in the backend.

The application lifespan starts `mcp_server.session_manager.run()`. Vercel supports ASGI/FastAPI, but actual initialization/cleanup behavior and this MCP library's lifecycle still need a runtime smoke test. After deployment, verify MCP `initialize`, `tools/list`, and authenticated `tools/call` across separate requests and cold starts, including missing/invalid bearer tokens and per-user isolation. Do not weaken authentication or switch back to stateful MCP sessions without durable session storage.

### Order tracking and SSE

`GET /api/orders/{order_id}/track/stream` uses `StreamingResponse`, polls PostgreSQL every two seconds, and stops after 120 seconds. It emits only when status changes, so a quiet order produces no heartbeat. The ownership check happens before streaming; the generator opens and closes a separate database session for each poll.

Vercel documents Python streaming support, but streamed time counts toward the function duration. The route's 120-second cap and absence of heartbeat events make reliable long-idle streaming uncertain; verify connection cleanup and client behavior in the Vercel runtime before relying on it. The route also receives the request-scoped database dependency for its initial ownership check; verify that its cleanup does not keep a database connection checked out for the full stream. The current frontend does **not** use this SSE route: opening tracking fetches the normal REST status/history once, and it refreshes after cancellation. The REST tracking endpoint is the safer current path; live updates would need polling or a tested, bounded stream.

### Request duration

The frontend gives Genie chat a 180-second fetch timeout. Vercel Hobby's current Python function maximum is 300 seconds. Genie has a 30-second provider timeout, up to two application retries with backoff per model, two models in fallback order, and up to six tool rounds. A single retryable generation can consume roughly 186 seconds at the configured upper bound; repeated transient failures over multiple rounds can exceed both client and function limits. HTTP 429 stops immediately in the current code, but does not solve the 5xx/timeout worst case.

**Before deployment:** Verify the implemented 140-second soft turn deadline against the frontend timeout and selected Vercel function limit. It cannot interrupt an in-flight provider request. Do not make tool mutations or order placement automatically retry.

## 3. PostgreSQL and Supabase deployment strategy

### Existing Supabase production project

The existing Supabase project is provisioned in South Asia (Mumbai). Do not create another database provider or recreate this project.

Verified production status:
- The production database contains all 11 application tables.
- The original dataset of 120 restaurants and 3,000 dishes has been imported and its counts verified.
- A separate production-configured backend process connected successfully through the Supabase Transaction pooler.
- The production backend passed health and unauthenticated-access checks.
- The production connection has not yet been configured in a Vercel project. No Vercel project or deployment exists.
- The local development `.env` remains separate and must not be redirected to production.

### Production connection configuration

For the Vercel serverless backend, use the Supabase Transaction pooler connection details shown in the Supabase Dashboard. Copy the exact host, username, password, and port from the dashboard; do not construct or guess credentials.

The application uses the SQLAlchemy `postgresql+psycopg` driver. Its production engine currently uses `NullPool`, requires SSL, and sets psycopg's `prepare_threshold` to `None`. This avoids retaining SQLAlchemy connections across serverless invocations and is intended for transaction-pooler use.

The database URL must remain a backend-only secret in Vercel. Never put it in a `VITE_` variable, commit it, or paste it into public logs. Do not change the existing local `.env` database target.

### Schema and seed data

- `backend/create_tables.py` calls `Base.metadata.create_all`; it creates missing tables but is not a versioned migration system and will not safely evolve an existing schema.
- The registered model set includes the Genie session model. A new production database must have the complete schema initialized deliberately before hosted chat is enabled.
- The packaged dataset contains 120 restaurants and 3,000 dishes.
- `backend/seed_data.py` uses `db.merge()` and commits restaurant and dish records separately. Running it again can overwrite matching records.
- Schema initialization and dataset seeding have already been completed against the verified Supabase production database. They must not run automatically at application startup or be repeated during deployment.
- Production schema creation and dataset seeding have already been completed. Do not repeat either operation during deployment.

### Keeping test writes away from production

Keep local pytest and evaluation runs pointed only at `twiggy_genie_test_db`. The test configuration refuses to proceed unless the process explicitly targets that database.

Never point tests, evaluation jobs, or preview deployments at the production Supabase database. Keep the production connection URL in the Vercel Production environment only. Do not change the local `backend/.env` file to point at Supabase.

The M6 evaluator and `/api/eval/token` endpoint must not be exposed as unrestricted production features. The token-creation route currently needs abuse protection or disabling before a public deployment.

## 4. Recommended Vercel project layout and settings

Create **two Vercel projects** linked to the same repository:

| Project | Root directory | Build/install | Output | Runtime |
| --- | --- | --- | --- | --- |
| Frontend | `frontend` | `npm ci`; `npm run build` | `dist` | Vercel Vite/static |
| Backend | `backend` | Install from `requirements.txt`; no custom build command required | No static output directory | Python 3.12 (`backend/.python-version`), FastAPI ASGI app at `app/main.py` |

The backend project should use the platform's Python framework detection and the `app` object in `app/main.py`. Add a minimal Vercel configuration only if testing demonstrates it is needed for route handling, duration settings, or file inclusion. The frontend production build must receive its API base URL at build time; the build now fails if the URL is absent or invalid.

### Application environment variable names

Names only; no values are included:

**Backend**

- `DATABASE_URL`
- `GEMINI_API_KEY`
- `APP_ENV`
- `DEBUG`
- `CORS_ORIGINS`

**Frontend build**

- `VITE_API_BASE_URL`

`DATABASE_URL` is required by `Settings`. `GEMINI_API_KEY` is required for Genie to provide AI responses, though the settings class defaults it to empty. The other backend settings have defaults but should be set deliberately for production. `VITE_API_BASE_URL` is compiled into frontend JavaScript and must never contain a secret.

## 5. Free-tier and privacy limitations

- **Vercel Hobby:** The plan is currently $0, but the terms restrict it to personal or noncommercial use. Confirm the challenge/demo use fits that rule. Current documented Hobby allowances include 1 million function invocations, 4 CPU-hours, and 360 GB-hours of provisioned memory monthly; function duration is at most 300 seconds. Over-limit behavior may pause use until reset. Check current plan documentation before deploying.
- **Hobby data terms:** Vercel's Terms say it may use content submitted on Hobby to train AI/ML models and share content with third parties to develop/improve products. Since this app processes chats, diet/allergen profiles, bearer-authenticated requests, and order details, use synthetic demo data unless those terms are acceptable for the data being handled.
- **Supabase project:** Storage, compute, and egress are finite. The database can suspend on inactivity, causing cold-start latency. There is no uptime SLA; monitor usage without enabling paid resources.
- **Gemini:** A no-cost provider quota is not guaranteed. The preserved latest M6 report had 24 of 25 intents infrastructure-unverified after repeated HTTP 429 responses. Provider availability/quota must be checked by the account owner before any approved live demonstration; this audit made no Gemini request.
- **Function budget:** Long chat/tool loops consume serverless time and free compute allowance. Limit the total turn runtime and test cold starts.
- **Privacy/security:** Use HTTPS, exact CORS origins, server-only API/database secrets, and synthetic challenge profiles. Do not place secrets in `VITE_*` variables. Public exposure of token creation needs abuse controls.

## 6. Deployment sequence (after explicit approval)

1. Confirm Vercel Hobby is permitted for the intended noncommercial use and accept/resolve the Hobby data terms for the intended synthetic or real data.
2. Confirm Gemini free-tier availability/quota in the provider account; do not enable billing.
3. The existing Supabase production database is already provisioned in Mumbai, with all 11 application tables and the original 120 restaurants/3,000 dishes imported. Keep it separate from all test databases.
4. Do not rerun schema creation or dataset seeding during deployment. Verify the deployed backend uses the existing Supabase Transaction pooler endpoint and never point tests at production.
5. Create the Vercel backend project with root `backend`; set Python 3.12 and the backend variables in the appropriate Vercel environment. Set `DEBUG=false` and exact CORS origins. No Vercel backend project exists yet.
6. Create the Vercel frontend project with root `frontend`; set the API base URL before building. Ensure preview environments do not point at production data.
7. Verify `/health`, profile/auth, restaurant search, menu, cart, preview-only checkout, order status REST, and CORS. Do not place a real order.
8. Run an external MCP client against `/mcp`: initialize, list tools, call a harmless read tool, verify bearer rejection and cross-user isolation, and repeat across requests/cold starts.
9. Verify the hosted chat persistence design, bounded duration, and any desired live tracking behavior before calling the deployment submission-ready. Monitor free-tier quotas and stop before any paid upgrade prompt.

## 7. Prioritized implementation checklist

**P0 — Before any public deployment**

1. Confirm Vercel Hobby eligibility and data-use terms; use synthetic user data for a challenge demo unless the terms are approved for real data.
2. Verify Gemini free-tier access with the account owner; the existing 429 evidence means AI availability is currently unconfirmed.
3. Configure the frontend API origin, exact production CORS origins, and production backend settings in Vercel. The Supabase production database is provisioned and its transaction-pooler connection was verified from a separate local backend process; Vercel deployment values are not configured.
4. The test-database guard is implemented. Keep test and production databases isolated, and protect/rate-limit or disable the public evaluation-token endpoint before exposing a public demo.

**P1 — Before claiming the complete product is reliable**

5. Genie history and shown-preview state are persisted in the bounded, user/session-scoped `genie_sessions` table. This table already exists in the provisioned Supabase schema; verify it through the deployed runtime before enabling hosted chat.
6. A 140-second soft Genie turn budget is implemented, with deadline-aware model retries and tool-call checks. It cannot interrupt an in-flight provider request, and final order-preview safeguards may still run after the deadline. Verify total runtime against the frontend timeout and the selected Vercel function limit; preserve retry idempotency and order-confirmation safeguards.
7. Production SQLAlchemy uses NullPool; verify requests through Supabase's transaction pooler.
8. Python 3.12 is pinned in `backend/.python-version`. Pin/lock dependencies and test the actual Vercel ASGI entrypoint, app lifespan, and root-level routing.

**P2 — Feature and operational verification**

9. Decide whether order tracking needs live updates; the current frontend only fetches the REST tracking snapshot. If SSE is retained, add a heartbeat/idle policy and test the stream and connection lifetime on Vercel.
10. Run MCP protocol and authenticated tool smoke tests against a nonproduction deployment; verify all nine tools and cold-start behavior.
11. Dataset packaging is implemented and checked against the originals. The existing Supabase production database has already been seeded with 120 restaurants and 3,000 dishes; do not repeat the import during deployment.

## 8. Implementation record

### Files changed

**Backend**

- `backend/app/agent/genie.py` — replaced process-local session maps with database-backed load/save/delete calls; retained the local one-turn consumption of a successfully placed preview.
- `backend/app/agent/session_store.py` and `backend/app/models/genie_session.py` — added user/session-keyed, 30-content-entry bounded persistence; no bearer-token storage or duplicate preview data.
- `backend/app/models/__init__.py` — registered the new model.
- `backend/app/api/agent.py` — reports session-store outages as safe HTTP 503 responses.
- `backend/app/config.py` and `backend/app/main.py` — validates exact CORS origins, rejects wildcard/path/credential origins, requires HTTPS for non-loopback production origins, and warns if production is configured only for loopback.
- `backend/app/database.py` — uses SQLAlchemy NullPool with SSL required and psycopg prepared statements disabled in production; local defaults and `get_db` cleanup remain unchanged.
- `backend/tests/conftest.py` — refuses tests unless `DATABASE_URL` explicitly targets `twiggy_genie_test_db`, then creates missing test tables.
- `backend/tests/test_agent_safety.py`, `backend/tests/test_steps_18_to_22.py`, and `backend/tests/test_deployment_compatibility.py` — persist synthetic users for agent tests and cover content round-trip, isolation, bounded history, pool/CORS configuration, and exact dataset copies.
- `backend/seed_data.py` and `backend/app/evals/runner.py` — prefer data packaged inside the backend root, retaining repository-root fallbacks for local use.
- `backend/.python-version` — selects Python 3.12.
- `backend/data/raw/twiggy_genie_v1/` — contains byte-identical copies of all six original data files; the source dataset remains unchanged.
- `backend/README.md` — documents explicit schema setup and the isolated test database requirement.

**Frontend and documentation**

- `frontend/src/lib/api.js` — uses localhost only during development and returns a clear error for missing or invalid API configuration.
- `frontend/vite.config.js` — rejects production builds without a valid HTTPS API origin and disallows credentials or paths.
- `frontend/src/lib/api.test.js` — adds local/production URL and error coverage.
- `frontend/README.md` — documents local defaults and the production build variable.
- `docs/VERCEL_DEPLOYMENT_READINESS.md` — records this implementation and its verification.

No MCP authentication, typed tool, order preview, order ownership, expiry, explicit confirmation, or high-value confirmation logic was weakened. MCP remains stateless per request and keeps its existing bearer authentication. Existing backend tests that require a preview and explicit confirmation before placement, including additional high-value confirmation, passed; no real order was placed. The production Supabase database was explicitly provisioned with the 11 application tables and seeded dataset. Separately, automated tests created/used their isolated schema in `twiggy_genie_test_db`; tests did not write to production.

### Session and deployment decisions

- Genie content is serialized with the installed Google GenAI `Content` model's JSON representation and reconstructed on load.
- Session queries always include both authenticated `user_id` and `session_id`; the model enforces their uniqueness together. User deletion cascades to its Genie sessions.
- `OrderPreview` remains the sole preview record. The session stores only the preview identifier shown to the user; current expiry, owner, cart-change, confirmation, and ₹2,000 checks remain authoritative.
- `clear_session` deletes only that user's matching session. Inactive sessions expire lazily after 30 days; this policy still needs review before storing real personal data.
- MCP's existing `stateless_http=True` behavior does not require an in-memory MCP session store. A hosted protocol/cold-start smoke test is still outstanding.
- Production uses SQLAlchemy NullPool, so SQLAlchemy does not retain a connection pool between operations. Provider-side connection limits and serverless concurrency still need live verification.
- Environment variable names (no values): backend `DATABASE_URL`, `GEMINI_API_KEY`, `APP_ENV`, `DEBUG`, `CORS_ORIGINS`; frontend `VITE_API_BASE_URL`.

### Validation

- Backend Python compilation: **passed** (`python -m compileall -q app tests`, from `backend`).
- Full backend pytest: **120 passed**, using only `twiggy_genie_test_db`; `GEMINI_API_KEY` was empty and no live Gemini request was made.
- Frontend Vitest: **7 passed**.
- Frontend lint: **passed**.
- Production frontend build: **passed** with a safe, non-secret HTTPS placeholder origin; a build without a valid production API origin was **rejected as expected**. Build output was written to a temporary directory and removed; existing `frontend/dist` was not overwritten.
- Pylance syntax checks: **no syntax errors** in the changed Python modules.
- `git diff --check` and an additional whitespace check on new files: **passed**.
- Tracked/untracked source scan: **no known secret patterns found**; the only credential-shaped database URL matches were placeholder-only examples. Environment files were excluded and unchanged.
- Final worktree review: **completed**. Existing changes and untracked files were preserved; nothing was staged, committed, or deleted.

### Remaining external setup and unsafe/unverified features

- Supabase production provisioning is complete: the Mumbai project has the application tables, 120 restaurants, and 3,000 dishes. A separate production-configured backend process connected successfully and passed health and unauthenticated-access checks. No Vercel project or deployment has been created; production frontend/backend URLs and deployment environment variables still need to be configured.
- No live Gemini test was made. The preserved HTTP 429 findings still leave account quota/availability unverified.
- Supabase transaction-pooler behavior and Vercel ASGI, lifespan, routing, CORS, and MCP behavior have not been exercised in a deployed runtime.
- The Genie turn now has a 140-second soft deadline. An in-flight synchronous provider request cannot be forcibly interrupted, and the final order-preview safeguard may continue after the deadline. Hosted runtime duration still needs verification.
- SSE remains bounded at 120 seconds without heartbeats; the frontend currently uses REST status instead.
- The public evaluation-token creation endpoint still needs abuse protection or disabling before a public deployment.
- Vercel Hobby use and its data terms must be checked against the intended challenge/demo use. Do not process real user information until those terms and a retention policy are accepted.

Deployment and provisioning are **not complete**, the full M6 evaluation was **not run**, and no real restaurant order was placed. Backend tests may create synthetic order records only in `twiggy_genie_test_db`.

### Final security and validation update

- Session history now uses a 30-day inactivity retention window, a 30-entry
  limit, a 64 KiB serialized limit, UUIDv4 API session IDs, credential-pattern
  redaction, and optimistic stale-write rejection. These changes reuse the
  existing `updated_at` column; no database schema change was made.
- Backend tests: **120 passed** on the verified `twiggy_genie_test_db`, with
  `GEMINI_API_KEY` cleared. No live Gemini request was made.
- Frontend: **7 Vitest tests passed**, lint passed, and the production build
  passed into a temporary directory without overwriting `frontend/dist`.
- In-process MCP checks passed for initialization, all nine tools, an
  authenticated read-only call, missing/invalid bearer rejection, and invalid
  typed arguments. No MCP `place_order` call was made.
- Latest preserved M6 remains **1 passed, 0 behaviorally failed, 24
  infrastructure-unverified out of 25**; it is not a new run. The saved
  `gemini_transient_error` category does not establish whether quota,
  temporary rate limiting, or another provider issue caused the failures.
- Existing database records are not retroactively scrubbed by the new message
  redaction. Deployment, provider recovery, live Gemini behavior, and external
  fulfillment remain unverified.

## Official references checked on 2026-12-26

- [Vercel FastAPI deployment](https://vercel.com/docs/frameworks/backend/fastapi)
- [Vercel Python runtime, entrypoints, versions, and bundling](https://vercel.com/docs/functions/runtimes/python)
- [Vercel function duration limits](https://vercel.com/docs/functions/configuring-functions/duration)
- [Vercel Python streaming](https://vercel.com/docs/functions/streaming-functions)
- [Vercel function limits](https://vercel.com/docs/functions/limitations)
- [Vercel Hobby plan and allowances](https://vercel.com/docs/plans/hobby)
- [Vercel Terms of Service](https://vercel.com/legal/terms)
- [Supabase database connections](https://supabase.com/docs/guides/database/connecting-to-postgres)
- [Supabase connection pooling](https://supabase.com/docs/guides/database/connecting-to-postgres#connection-pooler)
