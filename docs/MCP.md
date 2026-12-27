# MCP Integration

## Endpoint

The Streamable HTTP endpoint is `/mcp/`.

```text
http://127.0.0.1:8001/mcp/
```

Every request requires:

```text
Authorization: Bearer <synthetic-token>
Accept: application/json, text/event-stream
```

## Tools

1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `remove_from_cart`
5. `view_cart`
6. `preview_order`
7. `place_order`
8. `track_order`
9. `cancel_order`

Use strict schemas only. `place_order` requires a valid preview ID and
confirmation fields.

## In-process protocol verification

Run these from `backend` with `DATABASE_URL` set to a dedicated
`twiggy_genie_test_db` connection:

```powershell
.\venv\Scripts\python.exe -m pytest -q `
  tests/test_steps_18_to_22.py::test_mcp_rejects_missing_and_invalid_token `
  tests/test_steps_18_to_22.py::test_mcp_lists_all_9_tools `
  tests/test_steps_18_to_22.py::test_mcp_streamable_http_initialization_and_typed_validation `
  tests/test_steps_18_to_22.py::test_mcp_tool_call_over_http
```

These FastAPI `TestClient` checks run in-process and verify initialization,
tools/list, an authenticated read-only tool call, missing/invalid bearer-token
rejection, and invalid typed arguments. They do not contact a restaurant
service or call `place_order`. A separately hosted MCP endpoint still requires
a deployment smoke test; do not point that test at an uncontrolled local
process or a non-test database.
