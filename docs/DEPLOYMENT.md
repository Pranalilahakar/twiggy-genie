# Deployment Preparation

No deployment is active and no public hosting was performed.

## Backend

- Run FastAPI under a production ASGI server.
- Set `DATABASE_URL`, `GEMINI_API_KEY`, `APP_ENV=production`, and
  `DEBUG=false`.
- Set `CORS_ORIGINS` to the exact frontend origins.
- Keep PostgreSQL private and use TLS where required.
- Expose `/health` for health checks.
- Mount the MCP endpoint at `/mcp/`.

## Frontend

- Set `VITE_API_BASE_URL` to the production backend origin.
- Build with `npm run build`.
- Host `dist/` on a static frontend host.

## Database

- Create a dedicated production PostgreSQL database.
- Initialize tables and seed the challenge dataset only after approval.
- Never use test or evaluation data as production data.

An external hosting account, domain, and credentials are required before
anything can be published.
