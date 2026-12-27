# Troubleshooting

## Gemini unavailable

Set `GEMINI_API_KEY` in the process environment or local backend `.env`.
Transient 503/timeout responses return explicit Genie error statuses.

## Database connection failure

Verify `DATABASE_URL`, PostgreSQL availability, and database name. Use
`twiggy_genie_test_db` for tests.

## MCP 401

Send a valid synthetic bearer token in the Authorization header.

## Frontend cannot reach backend

Verify `VITE_API_BASE_URL`, backend port, CORS origins, and backend health.

## Preview expired or cart changed

Create a fresh preview. Placement does not proceed after expiry or cart
modification.
