# Twiggy Genie Submission Package

## 20-minute walkthrough

Before the walkthrough, use the isolated test database and a private local
Gemini key. The test database must already have the schema and original
challenge dataset loaded. Never use production credentials or place a real
restaurant order.

### Reproducible local start

In the backend terminal:

```powershell
Set-Location backend
$env:DATABASE_URL = "<connection-url-for-twiggy_genie_test_db>"
$env:GEMINI_API_KEY = "<set privately; do not paste into chat or commit>"
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002
```

In another terminal:

```powershell
Set-Location frontend
$env:VITE_API_BASE_URL = "http://127.0.0.1:8002"
npm run dev
```

For an offline MCP check and local regression:

```powershell
Set-Location backend
$env:DATABASE_URL = "<connection-url-for-twiggy_genie_test_db>"
$env:GEMINI_API_KEY = ""
.\venv\Scripts\python.exe -m pytest -q
```

The MCP-specific in-process command is documented in [MCP.md](./MCP.md).
Only run M6 after provider availability has been checked and live use is
approved; its command is in [EVALUATION.md](./EVALUATION.md).

### Minutes 0-3: Problem and architecture
- Explain that Twiggy Genie uses FastAPI, PostgreSQL, MCP, Gemini, and React.
- Show the architecture diagram in `docs/architecture.md`.
- Emphasize that restaurant data is untrusted and order placement is gated.

### Minutes 3-7: Profile and discovery
- Create a vegetarian synthetic profile.
- Search restaurants and open a menu.
- Explain city, diet, and allergen filtering.

### Minutes 7-11: Cart and Genie
- Add one dish and change quantity.
- Remove an item and clear the cart.
- Ask Genie for a recommendation and demonstrate that it does not mutate the cart.
- Ask Genie for an explicit order and show preview-before-confirmation behavior.

### Minutes 11-15: Checkout and safety
- Create a preview.
- Show subtotal, delivery fee, grand total, budget state, and expiry.
- Demonstrate that the placement button remains disabled until confirmation.
- Explain high-value confirmation above ₹2,000.
- Place only a synthetic order in the test database.

### Minutes 15-18: MCP and lifecycle
- Show MCP tools/list with all nine tools.
- Explain bearer authentication and per-user ownership.
- Demonstrate tracking and cancellation.

### Minutes 18-20: Verification and limitations
- Report exact backend and frontend test counts.
- Show M6 methodology and unverified distinctions.
- Do not claim real external delivery or deployment.
- State that the latest preserved M6 report has 1 pass and 24
  infrastructure-unverified intents; do not present its 100% of one scored
  intent as an overall success rate.

### Latest local verification snapshot

- Production MCP: authenticated initialization, all nine tools, and read-only restaurant search passed against the deployed backend.

- Backend: **125 passed** on `twiggy_genie_test_db`; Gemini was disabled.
- Frontend: **11 passed**; lint and production build passed.
- MCP: in-process initialization, nine-tool listing, authenticated read-only
  call, bearer rejection, and typed-argument rejection passed.
- Python compilation and `git diff --check` passed.
- Supabase production database provisioning is complete: 11 tables, 120 restaurants, and 3,000 dishes. A separate production-configured backend process passed health and unauthenticated-access checks.
- Vercel backend and frontend deployments are live. Backend health and frontend HTTP smoke checks passed. No new live Gemini request or real restaurant order was performed.

## Likely interview questions

**Why FastAPI?** It provides async support, Pydantic validation, dependency
injection, and OpenAPI documentation.

**Why PostgreSQL?** The challenge requires transactional cart and order state,
ownership, snapshots, expiry, and status lifecycle.

**How are users isolated?** Every protected endpoint resolves the hashed bearer
token and queries only records with that user ID.

**How are allergens enforced?** Both menu/search filtering and cart/preview
placement revalidate live dish and restaurant records against the profile.

**Why is an order not placed automatically?** The backend requires a preview,
a later explicit confirmation, unchanged cart contents, and budget checks.

**How are previews protected?** They expire after ten minutes, belong to one
user and cart, are single-use, and include immutable item snapshots.

**How does MCP authenticate?** Middleware verifies the bearer token hash before
injecting the resolved user context into tool dispatch.

**How are Gemini failures handled?** Transient 503/timeout errors return clear
failure states, and tool loops stop at repeated calls or the round limit.

**How does the evaluator distinguish evidence?** Passed and failed require
behavioral evidence; missing evidence remains unverified; API/timeout failures
are infrastructure-unverified.

**What remains external?** Production hosting, DNS, credentials, real Gemini
usage accounting, external restaurant fulfillment, and payment integration.

## Current submission limitations

- The latest saved M6 result is not a full behavioral validation: 24 of 25
  selected intents are infrastructure-unverified after Gemini transient
  errors. Provider quota recovery and current model availability are not
  established; no live Gemini request was made in the final validation.
- The application is deployed to Vercel and uses the provisioned Supabase database. Backend health and frontend HTTP smoke checks passed; production MCP verification passed: authenticated initialization, all nine expected tools, and read-only restaurant search.
- External restaurant fulfillment and payment processing are not implemented.
- Recognized credentials are redacted on new messages, but older persisted
  session history is not retroactively scrubbed.
