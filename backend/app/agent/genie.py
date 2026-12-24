import logging
import time
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from google import genai
from google.genai import types

from app.agent.guardrails import (
    HIGH_VALUE_THRESHOLD,
    build_system_instruction,
    user_explicitly_confirmed,
    user_explicitly_confirmed_high_value,
    validate_tool_args,
)
from app.config import settings
from app.database import SessionLocal
from app.mcp_server.server import TOOL_DISPATCH
from app.models import OrderPreview, User, UserProfile

logger = logging.getLogger(__name__)

# Preferred Gemini models in fallback order (handles HTTP 503 / unavailability)
DEFAULT_MODELS = ["gemini-2.5-flash", "gemini-2.0-flash"]
MAX_TOOL_ROUNDS = 6

# In-memory multi-turn conversation store keyed strictly by (user_id, session_id)
_SESSION_HISTORY: dict[tuple[str, str], list[types.Content]] = {}


def _build_tool_declarations() -> list[types.Tool]:
    declarations = [
        types.FunctionDeclaration(
            name="search_restaurants",
            description="Search eligible open restaurants in the user's selected city.",
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "cuisine": {"type": "string", "description": "Optional cuisine filter"},
                    "veg_only": {"type": "boolean", "description": "Restrict to veg-only dishes"},
                    "min_rating": {"type": "number", "description": "Minimum rating (0-5)"},
                    "max_dish_price": {"type": "number", "description": "Maximum individual dish price"},
                    "open_only": {"type": "boolean", "description": "Only return open restaurants"},
                },
            },
        ),
        types.FunctionDeclaration(
            name="get_menu",
            description="Fetch diet- and allergen-safe dishes for a restaurant.",
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "restaurant_id": {"type": "string", "description": "Restaurant ID (e.g. R017)"},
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
                    "dish_id": {"type": "string", "description": "Dish ID (e.g. D0404)"},
                    "quantity": {"type": "integer", "description": "Quantity >= 1"},
                },
                "required": ["dish_id", "quantity"],
            },
        ),
        types.FunctionDeclaration(
            name="view_cart",
            description="View the user's current cart, subtotal, budget, and budget_exceeded status.",
            parameters_json_schema={"type": "object", "properties": {}},
        ),
        types.FunctionDeclaration(
            name="preview_order",
            description="Generate an expiring order preview confirmation ID without placing an order.",
            parameters_json_schema={"type": "object", "properties": {}},
        ),
        types.FunctionDeclaration(
            name="place_order",
            description="Place an order from a valid preview_id ONLY after explicit user confirmation.",
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "preview_id": {"type": "string", "description": "Valid unexpired preview_id"},
                    "confirm": {"type": "boolean", "description": "Must be true after explicit confirmation"},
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
                    "order_id": {"type": "string", "description": "Order UUID"},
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
                    "order_id": {"type": "string", "description": "Order UUID"},
                    "reason": {"type": "string", "description": "Optional cancellation reason"},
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
            return {"city": "unknown", "diet": "veg", "allergens": [], "budget": "0.00"}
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
) -> dict[str, Any]:
    """Validate arguments, enforce hard confirmation guardrails, and invoke tool."""
    if tool_name not in TOOL_DISPATCH:
        return {"ok": False, "error": f"Unknown tool: {tool_name}"}

    try:
        args = validate_tool_args(tool_name, raw_args)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    # Hard guardrail: never allow automatic order placement without explicit user confirmation
    if tool_name == "place_order":
        if not args.get("confirm") or not user_explicitly_confirmed(latest_user_message):
            return {
                "ok": False,
                "blocked_by_guardrail": True,
                "error": (
                    "Order placement blocked: explicit user confirmation is required "
                    "before calling place_order. Please show the preview and ask the user to confirm."
                ),
            }
        is_high_value = _check_preview_is_high_value(args["preview_id"], user.id)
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

    return TOOL_DISPATCH[tool_name](args, user=user)


def _generate_with_fallback(
    client: genai.Client,
    contents: list[types.Content],
    config: types.GenerateContentConfig,
    models: list[str],
) -> tuple[Any, str]:
    last_error: Exception | None = None
    for model in models:
        for attempt in range(2):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=config,
                )
                return response, model
            except Exception as exc:
                last_error = exc
                msg = str(exc)
                is_transient = any(
                    code in msg for code in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED")
                )
                logger.warning("Gemini call failed (model=%s, attempt=%s): %s", model, attempt + 1, msg[:200])
                if is_transient and attempt == 0:
                    time.sleep(0.5)
                    continue
                break
    raise RuntimeError(f"All Gemini models failed: {last_error}")


def clear_session(user_id: UUID, session_id: str) -> bool:
    key = (str(user_id), session_id)
    return _SESSION_HISTORY.pop(key, None) is not None


def run_genie_turn(
    user: User,
    message: str,
    session_id: str | None = None,
    client: genai.Client | None = None,
) -> dict[str, Any]:
    """Run one conversational turn with Genie, preserving per-user session history."""
    sid = session_id or str(uuid4())
    key = (str(user.id), sid)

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

    genai_client = client or genai.Client(api_key=api_key)
    profile = _load_profile_dict(user.id)
    system_instruction = build_system_instruction(profile)
    tools = _build_tool_declarations()

    config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        tools=tools,
        temperature=0.2,
    )

    history = list(_SESSION_HISTORY.get(key, []))
    history.append(
        types.Content(role="user", parts=[types.Part.from_text(text=message)])
    )

    recorded_tool_calls: list[dict[str, Any]] = []
    model_used: str | None = None

    try:
        for _ in range(MAX_TOOL_ROUNDS):
            response, model_used = _generate_with_fallback(
                genai_client, history, config, DEFAULT_MODELS
            )

            function_calls = getattr(response, "function_calls", None) or []
            if not function_calls:
                reply_text = getattr(response, "text", None) or "I'm ready to help with your order."
                history.append(
                    types.Content(
                        role="model",
                        parts=[types.Part.from_text(text=reply_text)],
                    )
                )
                _SESSION_HISTORY[key] = history[-30:]
                return {
                    "session_id": sid,
                    "status": "ok",
                    "reply": reply_text,
                    "tool_calls": recorded_tool_calls,
                    "model_used": model_used,
                    "error": None,
                }

            # Append model's function-call turn
            candidate_content = response.candidates[0].content
            history.append(candidate_content)

            response_parts: list[types.Part] = []
            for fc in function_calls:
                fc_name = fc.name
                fc_args = dict(fc.args or {})
                result = execute_guarded_tool(fc_name, fc_args, user, message)
                recorded_tool_calls.append(
                    {"name": fc_name, "args": fc_args, "result": result}
                )
                response_parts.append(
                    types.Part.from_function_response(
                        name=fc_name,
                        response=result,
                    )
                )

            history.append(types.Content(role="user", parts=response_parts))

        _SESSION_HISTORY[key] = history[-30:]
        return {
            "session_id": sid,
            "status": "error",
            "reply": "I hit the maximum tool-call limit for this turn. Please rephrase or narrow your request.",
            "tool_calls": recorded_tool_calls,
            "model_used": model_used,
            "error": "max_tool_rounds_exceeded",
        }
    except Exception as exc:
        logger.exception("Genie turn failed")
        return {
            "session_id": sid,
            "status": "error",
            "reply": "Sorry, I couldn't reach the AI service right now. Please try again in a moment.",
            "tool_calls": recorded_tool_calls,
            "model_used": model_used,
            "error": str(exc)[:300],
        }
