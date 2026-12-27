# Twiggy Genie Architecture

## Technology choices

- **FastAPI**: typed HTTP APIs and automatic OpenAPI documentation.
- **PostgreSQL + SQLAlchemy**: transactional commerce records and user isolation.
- **MCP Streamable HTTP**: tool-oriented remote integration for nine commerce tools.
- **Gemini**: natural-language intent, discovery, and multi-turn assistance.
- **React + Vite**: responsive browser interface.
- **Pydantic**: strict request and tool argument validation.

```mermaid
flowchart LR
    U[Browser User] --> F[React Frontend]
    F -->|Bearer REST API| B[FastAPI Backend]
    B --> A[Genie Agent]
    A --> G[Gemini API]
    A -->|Guarded tool calls| M[MCP Tool Functions]
    F -->|REST cart and order| B
    M --> P[PostgreSQL]
    B --> P
```

## Request flow

1. The frontend creates a synthetic profile and receives a bearer token.
2. The backend hashes the token and resolves the user for every protected request.
3. Restaurant and cart APIs read the authenticated user's profile.
4. Genie classifies intent before tool execution.
5. MCP/shared tool functions apply argument validation and ownership checks.
6. Order placement requires a preview, later explicit confirmation, and cart invariants.

## Authentication flow

The token is stored by the frontend for the browser session. The backend stores
only a SHA-256 token hash. No password or token is sent to Genie or MCP tools
as a prompt.

## MCP flow

The MCP endpoint authenticates the bearer token, resolves the user, and injects
the user into shared commerce tool dispatch. The endpoint supports initialization,
tools/list, and tools/call over Streamable HTTP.

## Genie conversation state

Conversation history and the ID of the preview shown to the user are persisted
in PostgreSQL under the authenticated user and a canonical 36-character
UUIDv4 session ID (hyphenated hexadecimal; uppercase input is normalized).
Recognized credential formats are redacted from user messages before they are
sent to Gemini or stored. History is capped at 30 content entries and 64 KiB
of serialized UTF-8 data, trimmed only at complete user-turn boundaries, and
expires after 30 days of inactivity. Concurrent stale writes are rejected
rather than overwriting a newer turn. Order previews remain in the
`OrderPreview` table; the conversation stores only the shown preview ID.

## Preview flow

```mermaid
sequenceDiagram
    participant U as User
    participant F as Frontend
    participant B as Backend
    participant DB as PostgreSQL

    U->>F: Create preview
    F->>B: POST /api/orders/preview
    B->>DB: Read owned cart and live dish data
    DB-->>B: Cart, prices, eligibility
    B->>DB: Store expiring immutable preview
    B-->>F: Preview totals and expiry
    U->>F: Explicitly confirm preview
    F->>B: POST /api/orders/place with preview ID
    B->>DB: Revalidate preview, cart, budget, and confirmation
    DB-->>B: Synthetic order created
    B-->>F: Placed order and tracking status
```
