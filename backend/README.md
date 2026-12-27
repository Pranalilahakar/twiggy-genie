# Twiggy Genie Backend

The backend is a FastAPI application using PostgreSQL, SQLAlchemy, Streamable
HTTP MCP, and Gemini.

## Setup

```powershell
Set-Location backend
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `.env` values locally. Never commit `.env`.

## Database initialization

Create tables and seed the original challenge dataset:

```powershell
$env:DATABASE_URL = "<local-disposable-database-url>"
.\venv\Scripts\python.exe create_tables.py
.\venv\Scripts\python.exe seed_data.py
```

For testing, always use `twiggy_genie_test_db`. Do not seed or test against
`twiggy_genie_db`.

`create_tables.py` also creates the additive `genie_sessions` table used for
durable, user-scoped Genie conversation history. Run it as an explicit schema
setup step when initializing a database; do not run it on every serverless
request.

## Run

```powershell
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

- Health endpoint: `http://127.0.0.1:8001/health`
- MCP endpoint: `http://127.0.0.1:8001/mcp/`

## Tests

```powershell
$env:DATABASE_URL = "<connection-url-for-twiggy_genie_test_db>"
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m compileall -q app tests
```

The test configuration fails fast unless the database name is
`twiggy_genie_test_db`. Never point pytest at `twiggy_genie_db` or a production
database. Gemini tests are mocked; clear `GEMINI_API_KEY` in the test process
to prevent accidental live requests.

Genie detects common Roman-script Hindi/Hinglish markers to choose the reply
language and localize ambiguous-request clarifications. This does not change
request-intent classification. Fixed order-preview output remains in English.

The MCP protocol/authentication checks can be run without starting a server or
using port 8001:

```powershell
.\venv\Scripts\python.exe -m pytest -q `
  tests/test_steps_18_to_22.py::test_mcp_rejects_missing_and_invalid_token `
  tests/test_steps_18_to_22.py::test_mcp_lists_all_9_tools `
  tests/test_steps_18_to_22.py::test_mcp_streamable_http_initialization_and_typed_validation `
  tests/test_steps_18_to_22.py::test_mcp_tool_call_over_http
```
