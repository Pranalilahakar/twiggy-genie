# API Reference

FastAPI also exposes interactive OpenAPI documentation at `/docs` and
`/openapi.json`.

## Authentication

- `POST /api/eval/token` creates a synthetic profile and bearer token.
- `GET /api/me` returns the authenticated profile.

Every protected request sends `Authorization: Bearer <token>`.

## Restaurants and menus

- `GET /api/restaurants/search`
- `GET /api/restaurants/{restaurant_id}/menu`

Search results and menus apply the user's city, diet, and allergen profile.

## Cart

- `GET /api/cart`
- `POST /api/cart/items`
- `PATCH /api/cart/items/{dish_id}`
- `DELETE /api/cart/items/{dish_id}`
- `DELETE /api/cart`

## Orders

- `POST /api/orders/preview`
- `POST /api/orders/place`
- `GET /api/orders`
- `GET /api/orders/{order_id}`
- `GET /api/orders/{order_id}/track`
- `GET /api/orders/{order_id}/track/stream`
- `POST /api/orders/{order_id}/cancel`

Placement requires `confirm=true`. Totals above ₹2,000 additionally require
`high_value_confirmed=true`. Preview ownership, expiry, budget, and unchanged
cart data are enforced by the backend.

## Genie

- `POST /api/agent/chat`
- `DELETE /api/agent/sessions/{session_id}`
