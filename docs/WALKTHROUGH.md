# 20-Minute Technical Walkthrough

This walkthrough explains the current local Twiggy Genie implementation in
plain language. It is not a claim that Gemini or cloud deployment is currently
verified.

## 0:00-2:00 - Problem and solution

Food ordering involves several small decisions: finding a suitable
restaurant, checking a menu, keeping within dietary and budget preferences,
building a cart, and confirming the final price. Twiggy Genie combines those
steps in a browser application and exposes the same commerce operations to an
AI assistant and MCP clients.

The catalogue contains the challenge's seeded restaurant and dish data. It is
local application data; restaurant search does not call a live delivery
service.

## 2:00-4:00 - Overall architecture

The React/Vite frontend sends authenticated HTTP requests to a FastAPI
backend. FastAPI uses SQLAlchemy to read and write PostgreSQL. The Genie agent
can ask Gemini to select typed tools, while the MCP server exposes those
commerce tools to an external MCP client.

The database, rather than a process's memory, stores carts, previews, orders,
status history, and Genie sessions. That is important because a restart or a
different backend worker should not silently replace a user's commerce state.
The MCP Streamable HTTP app is configured for stateless HTTP requests and
authenticates each request.

See [the architecture diagram](./architecture.md).

## 4:00-6:00 - Backend and database

FastAPI was selected for its typed request handling, dependency injection,
and generated API documentation. Pydantic validates request bodies and tool
arguments before the commerce code handles them.

PostgreSQL and SQLAlchemy provide durable records and transactions. The
current model set covers restaurants, dishes, users and profiles, carts and
items, order previews, orders and items, order status history, and Genie
sessions. A read-only preflight for this validation confirmed 11 model tables
already existed in `twiggy_genie_test_db`, with 120 restaurants and 3,000
dishes. No schema or dataset changes were made for this documentation batch.

The local demo and tests must use the isolated test database. The original
`twiggy_genie_db` is not a test target.

## 6:00-8:00 - Commerce API

The REST API covers profile creation, restaurant search, menu browsing, cart
operations, order preview, order placement, tracking, and cancellation. Every
protected request resolves the bearer token to one user; database queries
then scope private records to that user's ID.

Prices come from the database, not from a browser or an AI-generated answer.
The preview records an item and restaurant snapshot, total, applicable
budget, owner, and expiry. Placement is a separate request. The backend
requires explicit confirmation, an unexpired preview owned by the user, an
unchanged cart, and fresh eligibility checks. A total above ₹2,000 needs
additional confirmation. The app does not automatically place an order.

Orders created by this prototype are local synthetic records. There is no
payment processing or restaurant fulfilment integration.

## 8:00-10:00 - MCP protocol and nine tools

MCP provides a standard way for an AI client to discover and invoke tools.
Twiggy Genie uses Streamable HTTP and exposes these nine typed tools:

1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `remove_from_cart`
5. `view_cart`
6. `preview_order`
7. `place_order`
8. `track_order`
9. `cancel_order`

The server checks a bearer token on every MCP request and injects the resolved
user into tool dispatch. The tools reuse backend commerce functions, so
ownership, diet/allergen checks, preview expiry, and order confirmation are
not replaced by a separate weaker MCP implementation. Invalid arguments are
rejected by typed validation. The local smoke script tests initialization,
tool discovery, authenticated read-only cart access, and invalid typed input;
the backend test suite also checks missing and invalid tokens.

## 10:00-12:00 - Genie agent and Gemini function calling

The agent classifies the user's intent, supplies available typed tools to
Gemini, validates requested tool arguments, and runs approved commerce
operations through the shared server-side functions. Restaurant and dish
text is untrusted input: it is sanitized and guarded against prompt-injection
attempts. A request for a recommendation is not itself permission to mutate a
cart or place an order.

Conversation history is persisted by user and UUIDv4 session ID, with a
30-entry limit, a 64 KiB serialized-history limit, and a 30-day inactivity
expiry. Credential-like text is redacted before new messages are sent to
Gemini or persisted. The history stores a preview reference, not a duplicate
preview; the actual preview remains in its existing database table.

Gemini live availability is **not verified**. The latest preserved M6 run
contains repeated transient provider errors, and the current task deliberately
made no Gemini request. Present the code path and mocked behavior tests, not a
claim of a successful live response.

The redaction change applies to new messages; previously persisted history is
not retroactively scrubbed. Do not claim that old sessions have been cleansed.

## 12:00-14:00 - Frontend flow

React and Vite provide the single-page browser interface. The user creates a
profile, explores eligible restaurants and menus, changes the cart, reviews a
preview, and can view order history and status. The frontend sends the bearer
token in authorization headers; the backend stores only its hash.

The interface does not make prices authoritative: the backend calculates the
cart and preview totals. The current order tracking UI reads a REST status and
history snapshot. The backend also has a bounded Server-Sent Events endpoint,
but do not describe the current UI as using live SSE updates.

## 14:00-16:00 - Security and guardrails

- **Authentication and isolation:** bearer tokens are random, stored server
  side as hashes, and resolved to a user for protected requests.
- **Diet and allergens:** search and menu results are filtered, and cart,
  preview, and placement revalidate eligibility against current database
  records.
- **Untrusted catalogue text:** restaurant and dish descriptions cannot
  override system instructions or user restrictions.
- **Specific-dish search:** safeguards avoid presenting unrelated dishes as
  a match for a named dish request.
- **Preview safety:** previews are user-owned, expire after ten minutes, are
  single-use, and must match the current cart.
- **Confirmation:** explicit user confirmation is required for every order;
  an order above ₹2,000 requires an extra confirmation. No automatic order
  placement is allowed.
- **Session safety:** history is user/session scoped, bounded, expires after
  inactivity, and stale concurrent writes are rejected.

These are backend protections, not just disabled frontend buttons.

## 16:00-18:00 - Evaluation methodology and honest results

M6 evaluates a sample of challenge intents against the agent and records
behavior only when the response and tool evidence are available. The evaluator
distinguishes a behavioral pass, a behavioral failure, and an
infrastructure-unverified result. A timeout or provider error is not counted
as a behavioral success or failure.

The latest preserved report selected 25 intents: **1 passed, 0 behaviorally
failed, and 24 infrastructure-unverified** (`gemini_transient_error`). Only
one intent was behaviorally scored; the result is not 25/25 and the one
scored intent is not representative of the full set. The report has zero tool
calls, and actual token usage and cost are unavailable. M6 was not rerun in
this preparation batch.

This batch freshly passed 120 backend tests on `twiggy_genie_test_db`, 7
frontend unit tests, frontend lint, and a production build. The Playwright
browser flow was not freshly run.

## 18:00-20:00 - Limitations and future work

The following must be disclosed:

- Gemini returned HTTP 429 markers during the preserved evaluation. The exact
  provider-side quota, rate-limit, billing, or account cause is not
  established, and current live availability is unverified.
- Credential redaction protects new messages; existing persisted history is
  not retroactively scrubbed.
- Supabase production database provisioning is complete: 11 tables, 120 restaurants, and 3,000 dishes. A separate production-configured backend process passed health and unauthenticated-access checks.
- The application is deployed to Vercel. Backend health and frontend HTTP smoke checks passed. Authenticated production MCP initialization passed; all nine production MCP tools and read-only restaurant search were successfully verified using authenticated Streamable HTTP.
- Payment processing, real restaurant order submission, and fulfilment are
  not implemented.
- The browser E2E file exists and exercises a synthetic checkout, but no
  fresh Playwright run was performed in this validation batch.
- The user interface's order status view is a REST snapshot, not a live SSE
  stream.

Reasonable future work, after approval and quota recovery, includes a
controlled Gemini smoke test, a fresh browser test against only the isolated
test database, and then a separately approved cloud-readiness exercise.
External provisioning and any live order integration require their own safety
review and user approval.
