# Twiggy Genie frontend

This React/Vite app talks to the FastAPI backend using bearer-token
authentication. Start the backend on port `8001`, then run:

```powershell
npm install
npm run dev
```

Vite defaults to `http://localhost:5173`. To use another API host, set
`VITE_API_BASE_URL` in the local frontend environment before starting Vite.
Do not commit tokens or API keys.

The app keeps the chat session for the active browser session, displays
confirmed order lifecycle status, and does not automatically retry a timed-out
chat request because its cart operation may already have completed.

Run `npm run lint` to validate the frontend. Production builds require
`VITE_API_BASE_URL` to be set to the HTTPS backend origin; they fail rather
than embedding a localhost fallback.

## Frontend tests

```powershell
npm test
npm run test:e2e
npm run lint
$env:VITE_API_BASE_URL = "https://api.example.invalid"
npm run build
```

The build URL above is a safe placeholder; use the deployed backend origin for
an actual production build. Local `npm run dev` continues to default to
`http://127.0.0.1:8001`.

The unit suite uses Vitest and Testing Library. The browser suite uses
Playwright Chromium. Browser tests require the backend and frontend servers
to be running and should use an isolated test database.
