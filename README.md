# Twiggy Genie

Twiggy Genie is a food-discovery and ordering assistant with a FastAPI,
PostgreSQL, and remote MCP backend, a Gemini-powered agent, and a React/Vite
frontend. Order placement is always gated by a preview and explicit
confirmation; an initial order request never places an order.

## Prerequisites

- Python 3.12
- Node.js and npm
- A PostgreSQL database containing the project's existing schema and dataset
- A Gemini API key for live Genie responses (optional for backend tests)

Do not commit credentials. Configure `DATABASE_URL` and, for live Genie use,
`GEMINI_API_KEY` in the process environment or in a local `backend\.env` file.
The repository does not include secrets or a sample secret-bearing `.env`.

## Backend

From PowerShell:

```powershell
Set-Location backend
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:DATABASE_URL = "postgresql+psycopg://<user>:<password>@<host>:<port>/<database>"
$env:GEMINI_API_KEY = "<your-key>"
uvicorn app.main:app --reload --port 8001
```

Set environment values only in your local shell or a private local config.
The API health check is `http://127.0.0.1:8001/health`. The authenticated
Streamable HTTP MCP endpoint is `http://127.0.0.1:8001/mcp/`.

Run backend tests from `backend`:

```powershell
.\venv\Scripts\python.exe -m pytest
```

Configure `DATABASE_URL` to point to a dedicated test database before running
the integration suite: its fixtures create and remove isolated test records.
The tests do not contact a restaurant or payment service.

## Frontend

In another PowerShell window:

```powershell
Set-Location frontend
npm install
npm run dev
```

Vite serves the app at `http://localhost:5173`. The default backend URL is
`http://127.0.0.1:8001`; override it with `VITE_API_BASE_URL` when needed.

Before release, run:

```powershell
npm run lint
npm run build
```

## Ordering safety

- Recommendations are read-only; Genie asks before changing the cart when
  intent is ambiguous.
- An order request may populate the cart and produce a final-cart preview.
- The preview includes item quantities, prices, delivery fee, grand total, and
  budget status. Request-specific budgets apply only to that turn and do not
  change the saved profile budget.
- A later, separate user message must explicitly confirm a previously shown,
  still-valid preview. Orders above ₹2,000 also require explicit
  high-value confirmation.
- Genie never places an order automatically. Expired previews, changed carts,
  ownership mismatches, and over-budget previews are rejected.

## Genie session safety

- User and session IDs jointly scope persisted history; API session IDs must
  be canonical 36-character UUIDv4 strings (hyphenated hexadecimal; uppercase
  input is normalized).
- Recognized pasted credentials are redacted before a user message is sent to
  Gemini or persisted. This is pattern-based and does not retroactively scrub
  older database records.
- History is limited to 30 content entries and 64 KiB, trimmed at complete
  user-turn boundaries, and lazily expires after 30 days of inactivity.
- Concurrent stale session updates return a conflict instead of replacing a
  newer turn. Check the cart or orders before retrying after a conflict.

## M6 evaluation

From `backend`, run a bounded evaluation with:

```powershell
.\venv\Scripts\python.exe -m app.evals.runner --limit 5
```

Reports are written under `backend/app/evals/reports/`. The runner separates
passed, failed, and unverified checks; service failures and timeouts are
unverified, and visible-text token estimates are not reported as billable
usage. The original intent dataset is read-only.

The latest preserved report (`m6_report_20261225_232503.json` and its CSV) selected 25 of the original 40 intents:
1 passed, 0 behaviorally failed, and 24 infrastructure-unverified
(`gemini_transient_error`); only 1 intent was behaviorally scored, and there
were 0 tool calls. It is not evidence that the full set passed. The report
does not contain provider quota details, actual token usage, or actual cost.
No new M6 run or live Gemini request was made during the final validation.

## Testing

Run backend tests only after setting `DATABASE_URL` to
`twiggy_genie_test_db`:

```powershell
Set-Location backend
$env:DATABASE_URL = "postgresql+psycopg://<user>:<password>@<host>:<port>/twiggy_genie_test_db"
.\venv\Scripts\python.exe -m pytest -q
```

Run frontend unit and browser tests:

```powershell
Set-Location frontend
npm test
npm run test:e2e
npm run lint
npm run build
```

Browser tests require the backend and frontend development servers to be
running. They use synthetic profile, cart, preview, and order records.

## Submission documentation

- [Backend setup](backend/README.md)
- [Frontend setup](frontend/README.md)
- [Architecture](docs/architecture.md)
- [API reference](docs/API.md)
- [MCP guide](docs/MCP.md)
- [Database setup](docs/DATABASE.md)
- [Evaluation methodology](docs/EVALUATION.md)
- [Deployment preparation](docs/DEPLOYMENT.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)

## Live deployment

- Frontend: https://twiggy-genie-web-blond.vercel.app
- Backend health: https://twiggy-genie-api-mu.vercel.app/health
- API documentation: https://twiggy-genie-api-mu.vercel.app/docs
- OpenAPI schema: https://twiggy-genie-api-mu.vercel.app/openapi.json
- Remote MCP endpoint: https://twiggy-genie-api-mu.vercel.app/mcp

## Authentication

Twiggy Genie currently uses token-based authentication.

1. `POST /api/eval/token` creates a user profile and returns a bearer token.
2. The request accepts diet, allergens, city and budget.
3. Use the returned token in the `Authorization: Bearer <token>` header.
4. `GET /api/me` retrieves the authenticated user's profile.
5. `PATCH /api/me` updates the user's city.

This project currently does not provide conventional email/password signup and login endpoints.

Example evaluation profile:

```json
{
  "diet": "veg",
  "allergens": [],
  "city": "Pune",
  "budget": 500
}
```

## Genie profile and memory scope

User profiles retain diet, allergen, city, and budget settings used by restaurant discovery and safety checks. The separate Saved Food Preference Memory feature has been removed; Genie does not maintain a separately managed list of remembered food preferences. Roman-script Hindi/Hinglish response support remains available.

## MCP tools

The MCP server exposes nine tools:

- `search_restaurants`
- `get_menu`
- `add_to_cart`
- `remove_from_cart`
- `view_cart`
- `preview_order`
- `place_order`
- `track_order`
- `cancel_order`

## Feature and verification status

| Feature | Status |
|---|---|
| React frontend deployment | Deployed; homepage checked in incognito |
| FastAPI backend | Deployed; health endpoint checked |
| Token authentication | Implemented |
| Restaurant and menu APIs | Implemented |
| Cart and order APIs | Implemented |
| Nine MCP tools | Implemented |
| Preview-first order confirmation | Implemented |
| Dietary and allergen safeguards | Implemented; full hidden-test coverage not established |
| M6 evaluation | Partial; 24 of 25 intents unverified |

## M6 evaluation results

The preserved 25-intent report records:

- 1 passed intent
- 0 behaviorally failed intents
- 24 infrastructure-unverified intents due to Gemini transient errors
- Only 1 intent behaviorally scored

This is not a 100% overall success rate. The full evaluation remains incomplete. Refer to `docs/EVALUATION.md` and `backend/app/evals/reports/`.

## AI usage disclosure

- Gemini is used as the language-model provider for the Genie assistant.
- ChatGPT was used as a development assistant for planning, debugging, reviewing implementation decisions and documentation.

The developer remains responsible for understanding and validating the application code.

## Known limitations

- Restaurant discovery uses the project's available dataset.
- Real restaurant-partner fulfilment is not integrated.
- Live payment processing is not implemented.
- Gemini availability and free-tier quotas can affect agent requests and evaluation.
- The full hidden evaluator has not been independently verified.

## Environment configuration

Use `backend/.env.example` as the environment-variable reference. Configure real credentials locally. Never commit `.env` files, API keys or bearer tokens.
