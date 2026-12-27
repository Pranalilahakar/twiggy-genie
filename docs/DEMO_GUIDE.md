# 10-15 Minute Local Demo Guide

This demo uses the local catalogue and an isolated PostgreSQL test database.
It does not contact restaurants, process payments, or make Gemini requests.
Keep the Gemini chat out of the live demo while provider availability is
unverified.

## Before you start

Use only `twiggy_genie_test_db`. In a private SQL client, run
`SELECT current_database();` and continue only if the result is exactly
`twiggy_genie_test_db`. Set `DATABASE_URL` privately in each backend-related
PowerShell terminal; do not echo it or paste it into a chat or screenshot.

Environment variable names only:

- Backend required: `DATABASE_URL`, `CORS_ORIGINS`
- Backend optional/configuration: `APP_ENV`, `DEBUG`, `GEMINI_API_KEY`
- Frontend required: `VITE_API_BASE_URL`
- MCP smoke script: `TWIGGY_MCP_BASE_URL`

Do not record environment variable values in presentation materials. The
backend CORS configuration must allow the exact local frontend origin. The
frontend API base must point to the local backend. If a port is occupied, do
not stop its process; choose another free port and update the matching local
origin settings.

## Start the application

In PowerShell terminal 1, configure the required backend variables privately
first. This offline walkthrough does not open Genie chat or run M6, so it
makes no Gemini request.

```powershell
Set-Location 'C:\Users\user\twiggy-genie\backend'
if (-not $env:DATABASE_URL) { throw 'Configure DATABASE_URL privately for twiggy_genie_test_db.' }
if (-not $env:CORS_ORIGINS) { throw 'Configure CORS_ORIGINS for the exact local frontend origin.' }
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002
```

In PowerShell terminal 2, set `VITE_API_BASE_URL` privately to the backend
origin before starting Vite:

```powershell
Set-Location 'C:\Users\user\twiggy-genie\frontend'
if (-not $env:VITE_API_BASE_URL) { throw 'Configure VITE_API_BASE_URL privately for the local backend.' }
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

Open the local frontend address printed by Vite. The chosen frontend port must
match the exact origin allowed by `CORS_ORIGINS`.

## Obtain a fresh evaluation profile safely

Use the frontend profile form once for the demo. A sample profile is
vegetarian, in Pune, with no declared allergens and a ₹500 budget. The
one-time bearer token is kept in browser session storage and used by the UI;
do not open or screenshot browser storage, developer-tools network headers, or
the token response.

For an API-only demonstration, keep the token only in PowerShell variables:

```powershell
$ApiBase = 'http://127.0.0.1:8002'
$ProfileBody = @{
    diet = 'veg'
    allergens = @()
    city = 'Pune'
    budget = 500
} | ConvertTo-Json
$ProfileReply = Invoke-RestMethod -Method Post -Uri "$ApiBase/api/eval/token" `
    -ContentType 'application/json' -Body $ProfileBody
$Bearer = $ProfileReply.token
$Headers = @{ Authorization = "Bearer $Bearer" }
# Do not display $ProfileReply, $Bearer, or $Headers.
```

The backend stores a hash of the token, not the plaintext token. Clear the
PowerShell variables after the demo. A newly created profile is synthetic
test data; avoid creating many profiles unnecessarily.

## Suggested 12-minute run

### 0:00-1:00 - Set expectations

Explain that this is a local food-discovery and commerce prototype backed by
the challenge catalogue. No restaurant or payment provider is connected.
Gemini live chat is deliberately not exercised because provider availability
has not been re-verified.

### 1:00-3:00 - Profile and restaurant search

Create the synthetic profile. Search for a cuisine such as Indian and point
out the restaurant name, cuisine, city, open/closed state, rating, and price
band. These results come from the local database, not an external restaurant
request.

**Expected:** eligible restaurants for the profile's city and food
restrictions appear; searching another cuisine refreshes the list.

**Evidence:** capture the profile-ready screen and one results screen. Ensure
neither shows a token or browser storage.

### 3:00-4:30 - Browse a menu

Choose an open restaurant and select **Explore restaurant**. Show dish names,
diet labels, allergens, and prices. Explain that the backend filters menus
using the user's diet and allergen profile and revalidates those constraints
when an item is added or previewed.

**Expected:** a menu dialog opens with eligible dishes and their server-side
prices.

**Evidence:** capture one menu with its restaurant identity and prices.

### 4:30-7:00 - Cart operations

Add a dish, increase its quantity, decrease it, remove it, and show the cart
subtotal. If time permits, demonstrate clearing the cart and acknowledge the
browser confirmation.

**Expected:** each successful action updates the visible cart and subtotal;
the cart belongs only to the current synthetic profile.

**Evidence:** capture the cart with one item and subtotal. Avoid capturing
authorization headers.

### 7:00-9:00 - Preview and confirmation boundary

Add one eligible dish again and create an order preview. Show the item
snapshot, subtotal, grand total, budget state, and expiry. Explain that the
preview expires after 10 minutes, is owned by this user, and must still match
the cart at checkout.

Stop at the preview for the safest demonstration. Show that placing an order
requires a separate explicit confirmation; totals above ₹2,000 require an
additional confirmation. Do not click **Place confirmed order** in this
preview-only path.

**Evidence:** capture the preview and the confirmation control without
exposing any bearer token.

### 9:00-11:00 - Optional synthetic tracking and cancellation

Only if the judges need to see the lifecycle, clearly announce that the next
step creates a **synthetic database record in `twiggy_genie_test_db` only**.
Use one low-value test item, review its preview, tick the explicit
confirmation, and click **Place confirmed order** yourself. The app creates
no real restaurant order and takes no payment. Immediately show the `PLACED`
tracking status and cancel it through the UI while it is cancellable; verify
the status changes to `CANCELLED`.

Never use a real restaurant account, payment method, or live fulfilment
service. If you do not want any order row created, skip this section and show
the tracking/cancellation implementation in code or tests instead.

**Evidence:** only if this optional path is used, capture the `PLACED` and
`CANCELLED` screens and label them synthetic/local-only.

### 11:00-13:00 - MCP protocol and tools

Keep the backend on the test database. In a third PowerShell terminal:

```powershell
Set-Location 'C:\Users\user\twiggy-genie\backend'
if (-not $env:DATABASE_URL) { throw 'Configure DATABASE_URL privately for twiggy_genie_test_db.' }
if (-not $env:TWIGGY_MCP_BASE_URL) { throw 'Configure TWIGGY_MCP_BASE_URL privately for the local backend.' }
.\venv\Scripts\python.exe scripts\mcp_protocol_check.py
```

The script creates a temporary synthetic profile, initializes Streamable HTTP,
lists tools, makes an authenticated read-only `view_cart` call, checks that
invalid typed `add_to_cart` arguments are rejected, and deletes the profile
it created. It does not call `place_order`.

**Expected:** server name `Twiggy Genie Commerce MCP`, all nine tools listed,
an empty cart for the temporary profile, and an error result for invalid
arguments. The automated backend tests additionally cover missing/invalid
bearer authentication. Capture only the sanitized tool list and results.

The nine tools are `search_restaurants`, `get_menu`, `add_to_cart`,
`remove_from_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`,
and `cancel_order`.

### 13:00-15:00 - Close with evidence and limits

State the current local test results and the preserved M6 result accurately:
25 intents selected, 1 behaviorally passed, 0 behaviorally failed, and 24
infrastructure-unverified after Gemini transient errors. Only one intent was
behaviorally scored. Gemini's current availability, deployment, payment, and
restaurant fulfilment are not verified.

## Presenter safety checklist

- [ ] `SELECT current_database()` confirms `twiggy_genie_test_db`.
- [ ] No process on a port you did not start was stopped or restarted.
- [ ] No `.env` contents, bearer token, API key, or database URL is visible.
- [ ] No Gemini chat or M6 evaluator was run.
- [ ] No real restaurant request, payment, or order was made.
- [ ] Any optional checkout was explicitly confirmed and labelled synthetic.
- [ ] Screenshots avoid tokens, headers, credentials, and unrelated desktop content.
