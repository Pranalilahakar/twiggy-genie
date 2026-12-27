import logging
import json
import time
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from google import genai
from google.genai import types
from pydantic import ValidationError

from app.agent.guardrails import (
    HIGH_VALUE_THRESHOLD,
    RequestIntent,
    build_system_instruction,
    classify_request_intent,
    extract_request_budget,
    extract_request_max_dish_price,
    is_hinglish,
    sanitize_untrusted_text,
    user_explicitly_confirmed,
    user_explicitly_confirmed_high_value,
    validate_tool_args,
)
from app.agent.credential_redaction import redact_credential_like_text
from app.agent.session_store import (
    GenieSessionStoreError,
    delete_genie_session,
    load_genie_session,
    save_genie_session,
)
from app.config import settings
from app.database import SessionLocal
from app.mcp_server.server import TOOL_DISPATCH
from app.models import OrderPreview, User, UserProfile

logger = logging.getLogger(__name__)


# Preferred Gemini models in fallback order.
# Try the faster/lighter model first to reduce waiting time.

DEFAULT_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
GEMINI_REQUEST_TIMEOUT_MS = 30_000
GEMINI_MAX_RETRIES = 2
GEMINI_RETRY_DELAY_SECONDS = (1.0, 2.0)
GENIE_TURN_TIMEOUT_SECONDS = 140.0

MAX_TOOL_ROUNDS = 6
_MUTATING_TOOL_NAMES = {
    "add_to_cart",
    "remove_from_cart",
    "preview_order",
    "place_order",
    "cancel_order",
}


class GenieTurnDeadlineExceeded(RuntimeError):
    """Raised when a Genie turn reaches its overall time budget."""


def _raise_if_turn_deadline_exceeded(deadline: float | None) -> None:
    if deadline is not None and time.monotonic() >= deadline:
        raise GenieTurnDeadlineExceeded(
            "The Genie turn reached its time budget."
        )


class GeminiRateLimitError(RuntimeError):
    status_code = 429


class GeminiProviderError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def _canonical_tool_call_key(
    tool_name: str,
    raw_args: dict[str, Any],
) -> tuple[str, str]:
    try:
        args = validate_tool_args(tool_name, raw_args)
    except ValueError:
        args = raw_args or {}

    return (
        tool_name,
        json.dumps(args, sort_keys=True, separators=(",", ":"), default=str),
    )


def _is_transient_gemini_error(error: Exception) -> bool:
    error_text = str(error).lower()
    status_code = getattr(error, "status_code", None)
    code = getattr(error, "code", None)
    return (
        status_code in {408, 429, 500, 502, 503, 504}
        or code in {408, 429, 500, 502, 503, 504}
        or any(
            marker in error_text
            for marker in (
                "408",
                "429",
                "500",
                "502",
                "503",
                "504",
                "unavailable",
                "resource_exhausted",
                "timeout",
                "timed out",
                "deadline exceeded",
                "connection reset",
                "temporarily unavailable",
            )
        )
    )


def _gemini_error_status(error: Exception) -> int | None:
    status_code = getattr(error, "status_code", None)
    code = getattr(error, "code", None)
    for value in (status_code, code):
        if isinstance(value, int):
            return value
    return None


def _gemini_error_category(error: Exception) -> str:
    status_code = _gemini_error_status(error)
    if status_code == 429:
        return "rate_limited"
    if status_code in {408, 500, 502, 503, 504}:
        return "transient_service_error"
    if _is_transient_gemini_error(error):
        return "network_timeout"
    return "provider_error"


def _build_tool_declarations() -> list[types.Tool]:
    declarations = [
        types.FunctionDeclaration(
            name="search_restaurants",
            description="Search eligible open restaurants in the user's selected city.",
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "cuisine": {
                        "type": "string",
                        "description": "Optional cuisine filter",
                    },
                    "dish_name": {
                        "type": "string",
                        "description": "Optional dish-name filter. Use this for specific requests such as Paneer Biryani. Do not pass a dish name as cuisine.",
                    },
                    "veg_only": {
                        "type": "boolean",
                        "description": "Restrict to veg-only dishes",
                    },
                    "min_rating": {
                        "type": "number",
                        "description": "Minimum rating (0-5)",
                    },
                    "max_dish_price": {
                        "type": "number",
                        "description": "Maximum individual dish price",
                    },
                    "open_only": {
                        "type": "boolean",
                        "description": "Only return open restaurants",
                    },
                },
            },
        ),
        types.FunctionDeclaration(
            name="get_menu",
            description="Fetch diet- and allergen-safe dishes for a restaurant.",
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "restaurant_id": {
                        "type": "string",
                        "description": "Restaurant ID (e.g. R017)",
                    },
                },
                "required": ["restaurant_id"],
            },
        ),
        types.FunctionDeclaration(
            name="add_to_cart",
            description="Add a dish to the user's cart using the database price.",
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "dish_id": {
                        "type": "string",
                        "description": "Dish ID (e.g. D0404)",
                    },
                    "quantity": {
                        "type": "integer",
                        "description": "Quantity >= 1",
                    },
                },
                "required": ["dish_id", "quantity"],
            },
        ),
        types.FunctionDeclaration(
            name="remove_from_cart",
            description=(
                "Remove an entire dish item from the user's cart. "
                "Use this when the user asks to remove or delete a dish. "
                "Do not remove other items or clear the entire cart."
            ),
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "dish_id": {
                        "type": "string",
                        "description": "Dish ID to remove from the cart (e.g. D0404)",
                    },
                },
                "required": ["dish_id"],
            },
        ),
        types.FunctionDeclaration(
            name="view_cart",
            description="View the user's current cart, subtotal, budget, and budget_exceeded status.",
            parameters_json_schema={
                "type": "object",
                "properties": {},
            },
        ),
        types.FunctionDeclaration(
            name="preview_order",
            description="Generate an expiring order preview confirmation ID without placing an order.",
            parameters_json_schema={
                "type": "object",
                "properties": {},
            },
        ),
        types.FunctionDeclaration(
            name="place_order",
            description="Place an order from a valid preview_id ONLY after explicit user confirmation.",
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "preview_id": {
                        "type": "string",
                        "description": "Valid unexpired preview_id",
                    },
                    "confirm": {
                        "type": "boolean",
                        "description": "Must be true after explicit confirmation",
                    },
                    "high_value_confirmed": {
                        "type": "boolean",
                        "description": "Must be true if grand total exceeds ₹2,000",
                    },
                },
                "required": ["preview_id", "confirm"],
            },
        ),
        types.FunctionDeclaration(
            name="track_order",
            description="Track the latest status and history of an order owned by the user.",
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "Order UUID",
                    },
                },
                "required": ["order_id"],
            },
        ),
        types.FunctionDeclaration(
            name="cancel_order",
            description="Cancel an order owned by the user if it is PLACED, ACCEPTED, or PREPARING.",
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "Order UUID",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Optional cancellation reason",
                    },
                },
                "required": ["order_id"],
            },
        ),
    ]

    return [types.Tool(function_declarations=declarations)]


def _load_profile_dict(user_id: UUID) -> dict[str, Any]:
    db = SessionLocal()

    try:
        profile = (
            db.query(UserProfile)
            .filter(UserProfile.user_id == user_id)
            .first()
        )

        if profile is None:
            return {
                "city": "unknown",
                "diet": "veg",
                "allergens": [],
                "budget": "0.00",
            }

        return {
            "city": profile.city,
            "diet": profile.diet,
            "allergens": list(profile.allergens or []),
            "budget": str(profile.budget),
        }

    finally:
        db.close()


def _check_preview_is_high_value(preview_id: str, user_id: UUID) -> bool:
    db = SessionLocal()

    try:
        rec = (
            db.query(OrderPreview)
            .filter(
                OrderPreview.preview_id == preview_id,
                OrderPreview.user_id == user_id,
            )
            .first()
        )

        if rec is None:
            return False

        return Decimal(rec.grand_total) > HIGH_VALUE_THRESHOLD

    finally:
        db.close()


def execute_guarded_tool(
    tool_name: str,
    raw_args: dict[str, Any],
    user: User,
    latest_user_message: str,
    effective_budget: Decimal | None = None,
    request_budget: Decimal | None = None,
    request_max_dish_price: Decimal | None = None,
    session_id: str | None = None,
    shown_preview_id: str | None = None,
) -> dict[str, Any]:
    """Validate arguments, enforce hard confirmation guardrails, and invoke tool."""

    if tool_name not in TOOL_DISPATCH:
        return {
            "ok": False,
            "error": f"Unknown tool: {tool_name}",
        }

    try:
        args = validate_tool_args(tool_name, raw_args)

    except ValueError as exc:
        return {
            "ok": False,
            "error": str(exc),
        }

    request_intent = classify_request_intent(latest_user_message)
    if tool_name == "add_to_cart" and request_intent not in {
        RequestIntent.ORDER,
        RequestIntent.CART_ADDITION,
    }:
        return {
            "ok": False,
            "blocked_by_guardrail": True,
            "error": (
                "Cart addition blocked: the user's message did not explicitly "
                "request an order or cart addition."
            ),
        }

    if (
        tool_name == "remove_from_cart"
        and request_intent is not RequestIntent.CART_REMOVAL
    ):
        return {
            "ok": False,
            "blocked_by_guardrail": True,
            "error": (
                "Cart removal blocked: the user's message did not explicitly "
                "request a cart removal."
            ),
        }

    if (
        tool_name == "preview_order"
        and request_intent is not RequestIntent.ORDER
    ):
        return {
            "ok": False,
            "blocked_by_guardrail": True,
            "error": (
                "Order preview blocked: a recommendation or cart update is not "
                "an order request."
            ),
        }

    if tool_name == "search_restaurants":
        requested_dish = str(args.get("dish_name") or "").strip()
        requested_cuisine = str(args.get("cuisine") or "").strip()
        if (
            requested_dish.casefold() in {"dessert", "desserts"}
            and (
                not requested_cuisine
                or "dessert" in requested_cuisine.casefold()
            )
        ):
            args["cuisine"] = requested_cuisine or "Desserts"
            args["dish_name"] = None

        if request_max_dish_price is not None:
            requested_max = args["max_dish_price"]
            args["max_dish_price"] = (
                min(requested_max, float(request_max_dish_price))
                if requested_max is not None
                else float(request_max_dish_price)
            )

    # Never allow automatic order placement without explicit user confirmation.

    if tool_name == "place_order":

        if (
            session_id is None
            or shown_preview_id is None
            or args["preview_id"] != shown_preview_id
        ):
            return {
                "ok": False,
                "blocked_by_guardrail": True,
                "error": (
                    "Order placement blocked: this preview was not shown in a "
                    "previous assistant turn."
                ),
            }

        if (
            not args.get("confirm")
            or not user_explicitly_confirmed(latest_user_message)
        ):
            return {
                "ok": False,
                "blocked_by_guardrail": True,
                "error": (
                    "Order placement blocked: explicit user confirmation is required "
                    "before calling place_order. Please show the preview and ask the user to confirm."
                ),
            }

        is_high_value = _check_preview_is_high_value(
            args["preview_id"],
            user.id,
        )

        if is_high_value and (
            not args.get("high_value_confirmed")
            or not user_explicitly_confirmed_high_value(latest_user_message)
        ):
            return {
                "ok": False,
                "blocked_by_guardrail": True,
                "error": (
                    "Order total exceeds ₹2,000. Additional explicit user confirmation "
                    "acknowledging the high-value total is required before placing this order."
                ),
            }

    if tool_name == "preview_order":
        result = TOOL_DISPATCH[tool_name](
            args,
            user=user,
            budget_override=request_budget,
        )
    else:
        result = TOOL_DISPATCH[tool_name](args, user=user)
    if (
        tool_name in {"add_to_cart", "view_cart"}
        and effective_budget is not None
        and result.get("ok") is True
    ):
        result["effective_turn_budget"] = str(effective_budget)

    return result


def _cart_signature(items: list[dict[str, Any]]) -> Counter:
    return Counter(
        (
            str(item["dish_id"]),
            int(item["quantity"]),
            Decimal(str(item["unit_price"])).quantize(Decimal("0.01")),
            Decimal(str(item["line_total"])).quantize(Decimal("0.01")),
        )
        for item in items
    )


def _preview_matches_cart(
    preview_result: dict[str, Any] | None,
    cart_items: list[dict[str, Any]],
    effective_budget: Decimal | None,
) -> bool:
    if not preview_result or preview_result.get("ok") is not True:
        return False

    preview = preview_result.get("preview")
    if not isinstance(preview, dict) or preview.get("status") != "pending":
        return False

    try:
        expiry = datetime.fromisoformat(
            str(preview["expires_at"]).replace("Z", "+00:00")
        )
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if expiry <= datetime.now(timezone.utc):
            return False

        if _cart_signature(preview["items"]) != _cart_signature(cart_items):
            return False

        subtotal = sum(
            (
                Decimal(str(item["line_total"]))
                for item in preview["items"]
            ),
            Decimal("0.00"),
        ).quantize(Decimal("0.01"))
        delivery_fee = Decimal(str(preview["delivery_fee"])).quantize(
            Decimal("0.01")
        )
        grand_total = Decimal(str(preview["grand_total"])).quantize(
            Decimal("0.01")
        )
        preview_budget = Decimal(str(preview["user_budget"])).quantize(
            Decimal("0.01")
        )
        if (
            Decimal(str(preview["subtotal"])).quantize(Decimal("0.01"))
            != subtotal
            or grand_total != (subtotal + delivery_fee).quantize(Decimal("0.01"))
            or bool(preview["budget_exceeded"]) != (grand_total > preview_budget)
            or bool(preview["high_value_confirmation_required"])
            != (grand_total > HIGH_VALUE_THRESHOLD)
        ):
            return False

        if effective_budget is not None and Decimal(
            str(preview["user_budget"])
        ) != effective_budget.quantize(Decimal("0.01")):
            return False
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return False

    return True


def _load_shown_preview_result(
    user: User,
    preview_id: str | None,
) -> dict[str, Any] | None:
    if not preview_id:
        return None

    db = SessionLocal()
    try:
        preview = (
            db.query(OrderPreview)
            .filter(
                OrderPreview.preview_id == preview_id,
                OrderPreview.user_id == user.id,
            )
            .first()
        )
        if preview is None:
            return None

        return {
            "ok": True,
            "preview": {
                "preview_id": preview.preview_id,
                "status": preview.status,
                "expires_at": preview.expires_at.isoformat(),
                "items": preview.items_snapshot or [],
                "subtotal": str(preview.subtotal),
                "delivery_fee": str(preview.delivery_fee),
                "grand_total": str(preview.grand_total),
                "user_budget": str(preview.user_budget),
                "budget_exceeded": preview.budget_exceeded,
                "high_value_confirmation_required": (
                    preview.high_value_confirmation_required
                ),
            },
        }
    finally:
        db.close()


def _format_order_preview(preview: dict[str, Any]) -> str:
    lines = ["Final order preview:"]
    for item in preview.get("items", []):
        dish_name, _ = sanitize_untrusted_text(item.get("dish_name"))
        quantity = int(item["quantity"])
        unit_price = Decimal(str(item["unit_price"])).quantize(Decimal("0.01"))
        line_total = Decimal(str(item["line_total"])).quantize(Decimal("0.01"))
        lines.append(
            f"- {dish_name} x{quantity} — ₹{unit_price:.2f} each "
            f"(₹{line_total:.2f})"
        )

    subtotal = Decimal(str(preview["subtotal"])).quantize(Decimal("0.01"))
    delivery_fee = Decimal(str(preview["delivery_fee"])).quantize(Decimal("0.01"))
    grand_total = Decimal(str(preview["grand_total"])).quantize(Decimal("0.01"))
    user_budget = Decimal(str(preview["user_budget"])).quantize(Decimal("0.01"))
    lines.extend(
        [
            f"Subtotal: ₹{subtotal:.2f}",
            f"Delivery fee: ₹{delivery_fee:.2f}",
            f"Grand total: ₹{grand_total:.2f}",
            (
                f"Budget: ₹{user_budget:.2f} — "
                f"{'exceeded' if preview['budget_exceeded'] else 'within budget'}"
            ),
        ]
    )

    if preview["budget_exceeded"]:
        lines.append("This order cannot be placed because it exceeds the applicable budget.")
    elif preview["high_value_confirmation_required"]:
        lines.append(
            "A separate confirmation acknowledging the total above ₹2,000 "
            "will also be required."
        )

    lines.append("No order has been placed.")
    if not preview["budget_exceeded"]:
        lines.append(
            "If you want to proceed, confirm in a separate message after reviewing this preview."
        )
    return "\n".join(lines)


def _ensure_final_order_preview(
    user: User,
    message: str,
    session_id: str,
    effective_budget: Decimal | None,
    request_budget: Decimal | None,
    shown_preview_id: str | None,
    existing_preview_result: dict[str, Any] | None,
    recorded_tool_calls: list[dict[str, Any]],
) -> str:
    cart_result = execute_guarded_tool(
        "view_cart",
        {},
        user,
        message,
        effective_budget=effective_budget,
        request_budget=request_budget,
        session_id=session_id,
        shown_preview_id=shown_preview_id,
    )
    recorded_tool_calls.append(
        {"name": "view_cart", "args": {}, "result": cart_result}
    )
    if cart_result.get("ok") is not True:
        return (
            "Items were added to your cart, but I could not retrieve the final "
            f"cart to create an order preview: {cart_result.get('error', 'service error')}. "
            "No order was placed."
        )

    cart = cart_result.get("cart")
    cart_items = cart.get("items") if isinstance(cart, dict) else None
    if not isinstance(cart_items, list) or not cart_items:
        return (
            "Items were added earlier, but the final cart is empty, so I could not "
            "create an order preview. No order was placed."
        )

    reusable_preview = existing_preview_result
    if not _preview_matches_cart(
        reusable_preview,
        cart_items,
        effective_budget,
    ):
        reusable_preview = _load_shown_preview_result(user, shown_preview_id)

    if _preview_matches_cart(reusable_preview, cart_items, effective_budget):
        preview_result = reusable_preview
        if reusable_preview is not existing_preview_result:
            recorded_tool_calls.append(
                {
                    "name": "preview_order",
                    "args": {},
                    "result": preview_result,
                    "reused": True,
                }
            )
    else:
        preview_result = execute_guarded_tool(
            "preview_order",
            {},
            user,
            message,
            effective_budget=effective_budget,
            request_budget=request_budget,
            session_id=session_id,
            shown_preview_id=shown_preview_id,
        )
        recorded_tool_calls.append(
            {"name": "preview_order", "args": {}, "result": preview_result}
        )

    if preview_result.get("ok") is not True:
        return (
            "Items were added to your cart, but I could not create an order "
            f"preview: {preview_result.get('error', 'service error')}. "
            "No order was placed."
        )

    return _format_order_preview(preview_result["preview"])


def _generate_with_fallback(
    client: genai.Client,
    contents: list[types.Content],
    config: types.GenerateContentConfig,
    models: list[str],
    deadline: float | None = None,
) -> tuple[Any, str]:
    """
    Retry only bounded transient generation failures.

    HTTP 429 responses stop immediately to avoid amplifying quota/rate-limit
    consumption. Network and 5xx failures may retry and then fall back to the
    next model.
    """

    last_error: Exception | None = None

    for model in models:
        _raise_if_turn_deadline_exceeded(deadline)
        for attempt in range(GEMINI_MAX_RETRIES + 1):
            _raise_if_turn_deadline_exceeded(deadline)
            try:
                logger.info(
                    "Trying Gemini model: %s | attempt=%s",
                    model,
                    attempt + 1,
                )

                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=config,
                )

                logger.info(
                    "Gemini response successful using: %s",
                    model,
                )

                return response, model

            except Exception as exc:
                last_error = exc
                status_code = _gemini_error_status(exc)
                category = _gemini_error_category(exc)

                logger.warning(
                    "Gemini model failed: %s | attempt=%s | status=%s "
                    "| category=%s | exception=%s",
                    model,
                    attempt + 1,
                    status_code,
                    category,
                    type(exc).__name__,
                )

                if status_code == 429:
                    raise GeminiRateLimitError(
                        "Gemini rate limit reached; retries stopped."
                    ) from exc

                if status_code in {401, 403, 400, 404}:
                    raise GeminiProviderError(
                        "Gemini rejected the provider request.",
                        status_code=status_code,
                    ) from exc

                should_retry = (
                    status_code in {408, 500, 502, 503, 504}
                    or category == "network_timeout"
                )
                if not should_retry or attempt >= GEMINI_MAX_RETRIES:
                    break

                delay = GEMINI_RETRY_DELAY_SECONDS[
                    min(attempt, len(GEMINI_RETRY_DELAY_SECONDS) - 1)
                ]
                logger.info(
                    "Retrying Gemini model after %.1f seconds: %s",
                    delay,
                    model,
                )
                if deadline is None:
                    time.sleep(delay)
                else:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise GenieTurnDeadlineExceeded(
                            "The Genie turn reached its time budget."
                        )
                    time.sleep(min(delay, remaining))

    raise RuntimeError(
        f"All Gemini models failed. Last error: {last_error}"
    )


def clear_session(user_id: UUID, session_id: str) -> bool:
    return delete_genie_session(user_id, session_id)


def _load_session_state(
    user_id: UUID,
    session_id: str,
) -> tuple[list[types.Content], str | None, datetime | None]:
    history_data, shown_preview_id, updated_at = load_genie_session(
        user_id,
        session_id,
    )
    try:
        history = [
            types.Content.model_validate(content)
            for content in history_data
        ]
    except ValidationError as exc:
        raise GenieSessionStoreError(
            "Stored Genie conversation history is invalid."
        ) from exc
    return history, shown_preview_id, updated_at


def _save_session_state(
    user_id: UUID,
    session_id: str,
    history: list[types.Content],
    shown_preview_id: str | None,
    expected_updated_at: datetime | None,
) -> datetime:
    serialized_history = [
        content.model_dump(mode="json", exclude_none=True)
        for content in history
    ]
    return save_genie_session(
        user_id,
        session_id,
        serialized_history,
        shown_preview_id,
        expected_updated_at=expected_updated_at,
    )


def _remember_returned_preview(
    shown_preview_id: str | None,
    tool_calls: list[dict[str, Any]],
) -> str | None:
    for call in reversed(tool_calls):
        result = call.get("result")
        if not isinstance(result, dict) or result.get("ok") is not True:
            continue

        if call.get("name") == "place_order":
            return None

        if call.get("name") == "preview_order":
            preview = result.get("preview")
            if isinstance(preview, dict) and preview.get("preview_id"):
                return str(preview["preview_id"])
            return shown_preview_id
    return shown_preview_id


def _remove_preview_ids(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            name: _remove_preview_ids(item)
            for name, item in value.items()
            if name != "preview_id"
        }
    if isinstance(value, list):
        return [_remove_preview_ids(item) for item in value]
    return value


def _public_tool_calls(tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return _remove_preview_ids(tool_calls)


def run_genie_turn(
    user: User,
    message: str,
    session_id: str | None = None,
    client: genai.Client | None = None,
) -> dict[str, Any]:
    """Run one conversational turn with Genie, preserving per-user session history."""

    message = redact_credential_like_text(message)
    sid = session_id or str(uuid4())
    message_is_hinglish = is_hinglish(message)
    request_intent = classify_request_intent(message)

    if request_intent is RequestIntent.AMBIGUOUS:
        reply_text = (
            "Aap recommendations chahte hain, ya kisi specific dish ko cart mein "
            "add karwana ya order karna chahte hain? Cart mein koi badlav karne "
            "se pehle please clarify karein."
            if message_is_hinglish
            else "Would you like recommendations, or would you like me to add or "
            "order a specific dish? Please clarify before I change your cart."
        )
        history, shown_preview_id, session_updated_at = _load_session_state(
            user.id,
            sid,
        )
        history.extend(
            [
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=message)],
                ),
                types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=reply_text)],
                ),
            ]
        )
        _save_session_state(
            user.id,
            sid,
            history,
            shown_preview_id,
            expected_updated_at=session_updated_at,
        )
        return {
            "session_id": sid,
            "status": "ok",
            "reply": reply_text,
            "tool_calls": [],
            "model_used": None,
            "error": None,
        }

    api_key = (settings.GEMINI_API_KEY or "").strip()

    if client is None and not api_key:
        return {
            "session_id": sid,
            "status": "error",
            "reply": (
                "Genie AI is currently unavailable because GEMINI_API_KEY is not configured. "
                "You can still use the REST APIs or MCP tools directly."
            ),
            "tool_calls": [],
            "model_used": None,
            "error": "GEMINI_API_KEY is not configured",
        }

    genai_client = client or genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=GEMINI_REQUEST_TIMEOUT_MS,
            retry_options=types.HttpRetryOptions(
                attempts=1,
                http_status_codes=[408, 500, 502, 503, 504],
            ),
        ),
    )

    (
        session_history,
        shown_preview_id,
        session_updated_at,
    ) = _load_session_state(user.id, sid)
    profile = _load_profile_dict(user.id)
    request_budget = extract_request_budget(message)
    request_max_dish_price = extract_request_max_dish_price(message)
    system_instruction = build_system_instruction(
        profile,
        request_budget=request_budget,
        request_max_dish_price=request_max_dish_price,
        is_hinglish=message_is_hinglish,
    )
    profile_budget = Decimal(str(profile.get("budget", "0")))
    effective_budget = (
        request_budget
        if request_budget is not None
        else profile_budget if profile_budget > 0 else None
    )
    tools = _build_tool_declarations()

    config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        tools=tools,
        temperature=0.2,
    )

    history = list(session_history)

    history.append(
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=message)],
        )
    )

    recorded_tool_calls: list[dict[str, Any]] = []
    model_used: str | None = None
    successful_order_addition = False
    tool_result_cache: dict[tuple[str, str], dict[str, Any]] = {}
    seen_tool_batches: set[tuple[tuple[str, str], ...]] = set()
    repeated_tool_loop = False

    def finish_order_reply(reply_text: str) -> str:
        if (
            request_intent is not RequestIntent.ORDER
            or not successful_order_addition
        ):
            return reply_text

        try:
            return _ensure_final_order_preview(
                user=user,
                message=message,
                session_id=sid,
                effective_budget=effective_budget,
                request_budget=request_budget,
                shown_preview_id=shown_preview_id,
                existing_preview_result=None,
                recorded_tool_calls=recorded_tool_calls,
            )
        except Exception:
            logger.exception("Could not ensure final order preview")
            return (
                "Items were added to your cart, but the order preview service "
                "failed. No order was placed; please review your cart and try "
                "creating a preview again."
            )

    turn_deadline = time.monotonic() + GENIE_TURN_TIMEOUT_SECONDS

    try:
        for tool_round in range(MAX_TOOL_ROUNDS + 1):

            response, model_used = _generate_with_fallback(
                genai_client,
                history,
                config,
                DEFAULT_MODELS,
                deadline=turn_deadline,
            )

            function_calls = getattr(response, "function_calls", None) or []

            # If Gemini returns normal text instead of a tool call.
            if not function_calls:

                reply_text = (
                    getattr(response, "text", None)
                    or "I'm ready to help with your order."
                )
                reply_text = finish_order_reply(reply_text)

                history.append(
                    types.Content(
                        role="model",
                        parts=[types.Part.from_text(text=reply_text)],
                    )
                )

                shown_preview_id = _remember_returned_preview(
                    shown_preview_id,
                    recorded_tool_calls,
                )
                _save_session_state(
                    user.id,
                    sid,
                    history,
                    shown_preview_id,
                    expected_updated_at=session_updated_at,
                )

                return {
                    "session_id": sid,
                    "status": "ok",
                    "reply": reply_text,
                    "tool_calls": _public_tool_calls(recorded_tool_calls),
                    "model_used": model_used,
                    "error": None,
                }

            call_specs = []
            for fc in function_calls:
                fc_name = fc.name
                fc_args = dict(fc.args or {})
                call_key = _canonical_tool_call_key(fc_name, fc_args)
                call_specs.append((fc_name, fc_args, call_key))

            batch_key = tuple(sorted(spec[2] for spec in call_specs))
            no_new_calls = all(
                call_key in tool_result_cache
                for _, _, call_key in call_specs
            )
            if batch_key in seen_tool_batches and no_new_calls:
                repeated_tool_loop = True
                break
            if no_new_calls:
                repeated_tool_loop = True
                break
            if tool_round >= MAX_TOOL_ROUNDS:
                break
            seen_tool_batches.add(batch_key)

            # Append model's function-call turn.

            candidate_content = response.candidates[0].content
            history.append(candidate_content)

            response_parts: list[types.Part] = []

            for fc_name, fc_args, call_key in call_specs:
                cached_result = tool_result_cache.get(call_key)
                if cached_result is not None:
                    if fc_name in _MUTATING_TOOL_NAMES:
                        result = {
                            "ok": False,
                            "blocked_by_guardrail": True,
                            "duplicate_suppressed": True,
                            "error": (
                                "This identical mutation was already attempted "
                                "during the current turn and was not repeated."
                            ),
                        }
                        recorded_tool_calls.append(
                            {
                                "name": fc_name,
                                "args": fc_args,
                                "result": result,
                            }
                        )
                    else:
                        result = cached_result
                elif fc_name == "preview_order":
                    if (
                        request_intent is RequestIntent.ORDER
                        and successful_order_addition
                    ):
                        result = {
                            "ok": False,
                            "deferred": True,
                            "error": (
                                "The final order preview will be generated "
                                "after all cart changes in this turn are complete."
                            ),
                        }
                    else:
                        result = {
                            "ok": False,
                            "blocked_by_guardrail": True,
                            "error": (
                                "An order preview requires a successful cart "
                                "addition during an explicit order request."
                            ),
                        }
                    tool_result_cache[call_key] = result
                    recorded_tool_calls.append(
                        {
                            "name": fc_name,
                            "args": fc_args,
                            "result": result,
                        }
                    )
                else:
                    _raise_if_turn_deadline_exceeded(turn_deadline)
                    result = execute_guarded_tool(
                        fc_name,
                        fc_args,
                        user,
                        message,
                        effective_budget=effective_budget,
                        session_id=sid,
                        shown_preview_id=shown_preview_id,
                        request_budget=request_budget,
                        request_max_dish_price=request_max_dish_price,
                    )
                    tool_result_cache[call_key] = result
                    recorded_tool_calls.append(
                        {
                            "name": fc_name,
                            "args": fc_args,
                            "result": result,
                        }
                    )

                    if fc_name == "place_order" and result.get("ok") is True:
                        shown_preview_id = None

                    if (
                        result.get("ok") is True
                        and fc_name
                        in {
                            "add_to_cart",
                            "remove_from_cart",
                            "place_order",
                            "cancel_order",
                        }
                    ):
                        tool_result_cache = {
                            key: value
                            for key, value in tool_result_cache.items()
                            if key[0]
                            not in {
                                "view_cart",
                                "preview_order",
                                "track_order",
                            }
                        }

                if (
                    request_intent is RequestIntent.ORDER
                    and fc_name == "add_to_cart"
                    and result.get("ok") is True
                ):
                    successful_order_addition = True

                # Stop immediately when an explicitly requested dish has no matches.
                # Do not allow Gemini to broaden the search or execute unrelated tools.
                if (
                    fc_name == "search_restaurants"
                    and str(fc_args.get("dish_name") or "").strip()
                    and result.get("ok") is True
                    and result.get("count") == 0
                ):
                    requested_dish = str(fc_args["dish_name"]).strip()

                    reply_text = (
                        f"I couldn't find {requested_dish} at any eligible open "
                        "restaurant in your selected city. I haven't added anything "
                        "to your cart or placed an order. Would you like me to "
                        "explore alternative dishes?"
                    )
                    reply_text = finish_order_reply(reply_text)

                    # The model function-call turn has no matching function response
                    # because execution stops here. Start a fresh session next turn.
                    shown_preview_id = _remember_returned_preview(
                        shown_preview_id,
                        recorded_tool_calls,
                    )
                    _save_session_state(
                        user.id,
                        sid,
                        [],
                        shown_preview_id,
                        expected_updated_at=session_updated_at,
                    )

                    return {
                        "session_id": sid,
                        "status": "ok",
                        "reply": reply_text,
                        "tool_calls": _public_tool_calls(recorded_tool_calls),
                        "model_used": model_used,
                        "error": None,
                    }

                if (
                    fc_name == "search_restaurants"
                    and not str(fc_args.get("dish_name") or "").strip()
                    and str(fc_args.get("cuisine") or "").strip()
                    and result.get("ok") is True
                    and result.get("count") == 0
                ):
                    reply_text = (
                        "I couldn't find any restaurants matching that cuisine "
                        "in your selected city with your current filters. I "
                        "haven't verified an alternative dish yet. Would you "
                        "like to explore another cuisine or alternative? I "
                        "won't add anything to your cart unless you ask."
                    )
                    shown_preview_id = _remember_returned_preview(
                        shown_preview_id,
                        recorded_tool_calls,
                    )
                    _save_session_state(
                        user.id,
                        sid,
                        [],
                        shown_preview_id,
                        expected_updated_at=session_updated_at,
                    )
                    return {
                        "session_id": sid,
                        "status": "ok",
                        "reply": reply_text,
                        "tool_calls": _public_tool_calls(recorded_tool_calls),
                        "model_used": model_used,
                        "error": None,
                    }

                response_parts.append(
                    types.Part.from_function_response(
                        name=fc_name,
                        response=result,
                    )
                )

            history.append(
                types.Content(
                    role="user",
                    parts=response_parts,
                )
            )

        if repeated_tool_loop:
            fallback_reply = (
                "I stopped because the same tool request repeated without "
                "making progress. Please try a narrower request and check your "
                "cart before retrying. No order was placed."
            )
            error_code = "repeated_tool_call_loop"
        else:
            fallback_reply = (
                "I hit the maximum tool-call limit for this turn. "
                "Please rephrase or narrow your request."
            )
            error_code = "max_tool_rounds_exceeded"
        reply_text = finish_order_reply(fallback_reply)
        shown_preview_id = _remember_returned_preview(
            shown_preview_id,
            recorded_tool_calls,
        )
        _save_session_state(
            user.id,
            sid,
            history,
            shown_preview_id,
            expected_updated_at=session_updated_at,
        )

        return {
            "session_id": sid,
            "status": "error",
            "reply": reply_text,
            "tool_calls": _public_tool_calls(recorded_tool_calls),
            "model_used": model_used,
            "error": error_code,
        }

    except GenieSessionStoreError:
        raise
    except GenieTurnDeadlineExceeded:
        logger.warning("Genie turn reached its overall time budget")
        reply_text = finish_order_reply(
            "This request took longer than the available time. "
            "I stopped further AI steps. Please check your cart and "
            "order preview before trying again. No order was placed "
            "automatically."
        )
        shown_preview_id = _remember_returned_preview(
            shown_preview_id,
            recorded_tool_calls,
        )
        safe_history = [] if recorded_tool_calls else session_history
        _save_session_state(
            user.id,
            sid,
            safe_history,
            shown_preview_id,
            expected_updated_at=session_updated_at,
        )
        return {
            "session_id": sid,
            "status": "error",
            "reply": reply_text,
            "tool_calls": _public_tool_calls(recorded_tool_calls),
            "model_used": model_used,
            "error": "genie_turn_deadline_exceeded",
        }
    except Exception as exc:
        logger.error("Genie turn failed: %s", type(exc).__name__)
        reply_text = finish_order_reply(
            "Sorry, I couldn't reach the AI service right now. "
            "Please try again in a moment."
        )
        shown_preview_id = _remember_returned_preview(
            shown_preview_id,
            recorded_tool_calls,
        )
        _save_session_state(
            user.id,
            sid,
            session_history,
            shown_preview_id,
            expected_updated_at=session_updated_at,
        )

        return {
            "session_id": sid,
            "status": "error",
            "reply": reply_text,
            "tool_calls": _public_tool_calls(recorded_tool_calls),
            "model_used": model_used,
            "error": (
                "gemini_transient_error"
                if _is_transient_gemini_error(exc)
                else "genie_request_failed"
            ),
        }