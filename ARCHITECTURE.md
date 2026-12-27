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

## Data model overview

The application uses PostgreSQL and SQLAlchemy models.

| Model | Responsibility |
|---|---|
| User | Authenticated user identity |
| UserProfile | Diet, allergens, city and budget |
| Restaurant | Restaurant information |
| Dish | Menu items |
| Cart | User shopping cart |
| CartItem | Items and quantities in the cart |
| Order | Created order |
| OrderItem | Items belonging to an order |
| OrderStatusHistory | Order status changes |
| OrderPreview | Stored checkout preview and confirmation validity |
| GenieSession | User-specific conversation history |

A user profile stores diet, allergens, city, and budget settings used by discovery and safety checks. This is distinct from the removed Saved Food Preference Memory feature: the application no longer maintains a separately managed list of remembered food preferences. Restaurants contain menu dishes. Cart items represent selected dishes. Orders preserve the purchased items and their status history. Order previews are stored separately to support explicit confirmation before order creation.

## Frontend responsibilities

The React interface provides the Genie chat experience, profile setup, restaurant and menu discovery, cart management, checkout preview, explicit order confirmation, and order history/tracking actions. It calls the authenticated FastAPI endpoints; business validation and ownership enforcement remain on the backend.

## Language behavior

Genie detects common Roman-script Hindi/Hinglish markers and can respond in Hinglish. This affects response language and clarification phrasing, not authorization or commerce validation. Fixed order-preview output remains in English.

## Engineering trade-offs

- FastAPI provides typed REST endpoints and automatic API documentation.
- PostgreSQL provides persistent transactional storage.
- SQLAlchemy provides database access and model organization.
- MCP allows external AI clients to use the commerce tools.
- Gemini provides natural-language understanding but introduces an external availability and quota dependency.
- Token-based evaluation authentication follows the evaluation contract but is not a full email/password account system.
- Storing token hashes instead of original tokens reduces exposure of credentials in the database.
- Preview-first checkout adds a validation step but makes order confirmation explicit.
- Restaurant and payment integrations are not production integrations; the project demonstrates the application workflow using its available dataset.

## Verification boundaries

Deployment health checks establish service availability, not complete business correctness. The M6 evaluation report distinguishes passed, failed and unverified tasks. Unverified Gemini-dependent tasks must not be counted as successful.
