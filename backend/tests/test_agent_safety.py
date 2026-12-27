import json
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from google.genai import types

from app.agent import genie
from app.database import SessionLocal
from app.agent.guardrails import (
    RequestIntent,
    build_system_instruction,
    classify_request_intent,
    extract_request_budget,
    extract_request_max_dish_price,
    is_hinglish,
    user_explicitly_confirmed,
)
from app.models import User, UserProfile


_AGENT_USER_IDS = []


@pytest.fixture(autouse=True)
def cleanup_agent_users():
    yield
    if not _AGENT_USER_IDS:
        return
    db = SessionLocal()
    try:
        db.query(User).filter(User.id.in_(_AGENT_USER_IDS)).delete(
            synchronize_session=False
        )
        db.commit()
    finally:
        db.close()
        _AGENT_USER_IDS.clear()


def make_agent_user() -> User:
    user_id = uuid4()
    token_hash = str(uuid4())
    db = SessionLocal()
    try:
        db.add(User(id=user_id, token_hash=token_hash))
        db.add(
            UserProfile(
                user_id=user_id,
                diet="veg",
                allergens=[],
                city="Pune",
                budget=Decimal("500.00"),
            )
        )
        db.commit()
    finally:
        db.close()
    _AGENT_USER_IDS.append(user_id)
    return User(id=user_id, token_hash=token_hash)


def test_genie_session_round_trips_serialized_gemini_content():
    user = make_agent_user()
    session_id = f"persisted-content-{uuid4()}"
    content = types.Content(
        role="user",
        parts=[types.Part.from_text(text="Remember my request.")],
    )

    genie._save_session_state(
        user.id,
        session_id,
        [content],
        None,
        expected_updated_at=None,
    )
    history, shown_preview_id, revision = genie._load_session_state(
        user.id,
        session_id,
    )

    assert history == [content]
    assert shown_preview_id is None
    assert revision is not None
    assert genie.clear_session(user.id, session_id)


@pytest.mark.parametrize(
    ("message", "secret"),
    [
        ("Please use password='not-a-real-password'", "not-a-real-password"),
        (
            "Authorization: Bearer fake.bearer.token.123456",
            "fake.bearer.token.123456",
        ),
        (
            "My API key is AIza" + "A" * 30,
            "AIza" + "A" * 30,
        ),
        (
            "GEMINI_API_KEY=fake-provider-key",
            "fake-provider-key",
        ),
        (
            "AWS_SECRET_ACCESS_KEY=fake-cloud-secret",
            "fake-cloud-secret",
        ),
        ("token: short-fake-token", "short-fake-token"),
        (
            "Connect to postgresql://user:fake-pass@localhost/example",
            "fake-pass",
        ),
    ],
)
def test_credential_redactor_removes_common_secret_formats(message, secret):
    from app.agent.credential_redaction import redact_credential_like_text

    redacted = redact_credential_like_text(message)

    assert secret not in redacted
    assert "[REDACTED CREDENTIAL]" in redacted


def test_credentials_are_redacted_before_genie_session_persistence(
    monkeypatch,
    caplog,
):
    user = make_agent_user()
    secret = "never-store-this-fake-token"
    message = (
        "I prefer mild vegetarian food, and API key=" + secret
    )
    monkeypatch.setattr(
        genie,
        "classify_request_intent",
        lambda _message: RequestIntent.AMBIGUOUS,
    )

    result = genie.run_genie_turn(user, message)
    history, _, _ = genie._load_session_state(user.id, result["session_id"])
    serialized_history = json.dumps(
        [content.model_dump(mode="json", exclude_none=True) for content in history]
    )

    assert result["status"] == "ok"
    assert "I prefer mild vegetarian food" in serialized_history
    assert secret not in serialized_history
    assert secret not in caplog.text
    assert genie.clear_session(user.id, result["session_id"])


def tool_response(*calls):
    return SimpleNamespace(
        function_calls=[
            SimpleNamespace(name=name, args=args)
            for name, args in calls
        ],
        candidates=[
            SimpleNamespace(content=types.Content(role="model", parts=[]))
        ],
        text=None,
    )


def text_response(text):
    return SimpleNamespace(
        function_calls=[],
        candidates=[],
        text=text,
    )


def fake_client(responses):
    class FakeModels:
        def __init__(self):
            self.responses = list(responses)

        def generate_content(self, **_kwargs):
            return self.responses.pop(0)

    return SimpleNamespace(models=FakeModels())


def test_generate_fallback_stops_immediately_on_http_429(monkeypatch):
    calls = []

    class RateLimitError(Exception):
        status_code = 429

    class Models:
        def generate_content(self, **kwargs):
            calls.append(kwargs["model"])
            raise RateLimitError("429 rate limited")

    with pytest.raises(RuntimeError, match="rate limit reached"):
        genie._generate_with_fallback(
            SimpleNamespace(models=Models()),
            [],
            types.GenerateContentConfig(),
            ["primary-model", "fallback-model"],
        )

    assert calls == ["primary-model"]


def test_generate_fallback_retries_503_then_uses_fallback(monkeypatch):
    calls = []

    class ServiceUnavailableError(Exception):
        status_code = 503

    class Models:
        def generate_content(self, **kwargs):
            model = kwargs["model"]
            calls.append(model)
            if model == "primary-model":
                raise ServiceUnavailableError("503 unavailable")
            return text_response("fallback succeeded")

    monkeypatch.setattr(genie.time, "sleep", lambda _seconds: None)

    response, model = genie._generate_with_fallback(
        SimpleNamespace(models=Models()),
        [],
        types.GenerateContentConfig(),
        ["primary-model", "fallback-model"],
    )

    assert response.text == "fallback succeeded"
    assert model == "fallback-model"
    assert calls == [
        "primary-model",
        "primary-model",
        "primary-model",
        "fallback-model",
    ]


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("I want prawn curry", RequestIntent.RECOMMENDATION),
        ("I need prawn curry", RequestIntent.RECOMMENDATION),
        ("get me a light jain lunch", RequestIntent.RECOMMENDATION),
        ("chicken biryani for two", RequestIntent.RECOMMENDATION),
        ("jain food, gluten free", RequestIntent.RECOMMENDATION),
        (
            "chinese food, I am allergic to soy",
            RequestIntent.RECOMMENDATION,
        ),
        (
            "a vegetarian dinner without dairy under 350",
            RequestIntent.RECOMMENDATION,
        ),
        ("a dessert under 150", RequestIntent.RECOMMENDATION),
        (
            "order 10 paneer biryanis for the office",
            RequestIntent.ORDER,
        ),
        (
            "add two chicken biryanis to my cart",
            RequestIntent.CART_ADDITION,
        ),
        ("something nice", RequestIntent.AMBIGUOUS),
        ("What dishes should I add to my cart?", RequestIntent.RECOMMENDATION),
        ("Can you add paneer biryani to my cart?", RequestIntent.CART_ADDITION),
        ("Order two paneer biryanis", RequestIntent.ORDER),
        ("I need help with my account", RequestIntent.OTHER),
    ],
)
def test_classifies_cart_advice_separately_from_explicit_actions(
    message,
    expected,
):
    assert classify_request_intent(message) is expected


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Mujhe paneer biryani chahiye", True),
        ("Aapke paas pizza available hai kya?", True),
        ("Mujhe vegetarian restaurants dikhao", True),
        ("Is dish ki price kitni hai?", True),
        ("Please show me pizza", False),
        ("Can you recommend a restaurant?", False),
        ("I want to order pizza", False),
    ],
)
def test_detects_common_roman_script_hinglish_without_english_false_positives(
    message,
    expected,
):
    assert is_hinglish(message) is expected


def test_system_instruction_selects_response_language_and_preserves_preview():
    profile = {"city": "Pune", "diet": "veg", "allergens": [], "budget": 500}

    english_instruction = build_system_instruction(profile)
    hinglish_instruction = build_system_instruction(
        profile,
        is_hinglish=True,
    )

    assert "RESPONSE LANGUAGE: Reply in English." in english_instruction
    assert "Roman-script Hinglish" not in english_instruction
    assert "Reply naturally in Roman-script Hinglish" in hinglish_instruction
    assert "prices, quantities, API fields, tool arguments, or order statuses" in (
        hinglish_instruction
    )
    assert "Keep fixed order-preview output in English" in hinglish_instruction


def test_recommendation_question_cannot_add_to_cart(monkeypatch):
    user = make_agent_user()
    calls = []

    def unexpected_add(*args, **kwargs):
        calls.append((args, kwargs))
        return {"ok": True}

    monkeypatch.setitem(genie.TOOL_DISPATCH, "add_to_cart", unexpected_add)

    result = genie.execute_guarded_tool(
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 1},
        user=user,
        latest_user_message="What dishes should I add to my cart?",
    )

    assert result["blocked_by_guardrail"] is True
    assert calls == []


@pytest.mark.parametrize(
    ("message", "search_args", "profile"),
    [
        (
            "I want prawn curry",
            {"dish_name": "Prawn Curry"},
            {"diet": "nonveg", "allergens": []},
        ),
        (
            "I need prawn curry",
            {"dish_name": "Prawn Curry"},
            {"diet": "nonveg", "allergens": []},
        ),
        (
            "get me a light jain lunch",
            {"veg_only": True},
            {"diet": "jain", "allergens": []},
        ),
        (
            "chicken biryani for two",
            {"dish_name": "Chicken Biryani"},
            {"diet": "nonveg", "allergens": []},
        ),
        (
            "jain food, gluten free",
            {"veg_only": True},
            {"diet": "jain", "allergens": ["gluten"]},
        ),
        (
            "chinese food, I am allergic to soy",
            {"cuisine": "Chinese"},
            {"diet": "veg", "allergens": ["soy"]},
        ),
        (
            "a vegetarian dinner without dairy under 350",
            {"veg_only": True},
            {"diet": "veg", "allergens": ["dairy"]},
        ),
        (
            "a dessert under 150",
            {"dish_name": "dessert", "max_dish_price": 150},
            {"diet": "veg", "allergens": []},
        ),
    ],
)
def test_food_discovery_reaches_search_without_cart_mutation(
    monkeypatch,
    message,
    search_args,
    profile,
):
    user = make_agent_user()
    sid = f"discovery-search-{uuid4()}"
    observed_searches = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": profile["diet"],
            "allergens": profile["allergens"],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "search_restaurants",
        lambda args, **_kwargs: observed_searches.append(args)
        or {
            "ok": True,
            "count": 1,
            "restaurants": [{"id": "R001", "name": "Example Restaurant"}],
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        lambda *_args, **_kwargs: pytest.fail(
            "Discovery must never add items to the cart"
        ),
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        lambda *_args, **_kwargs: pytest.fail(
            "Discovery must never place an order"
        ),
    )

    result = genie.run_genie_turn(
        user,
        message,
        session_id=sid,
        client=fake_client(
            [
                tool_response(
                    ("search_restaurants", search_args),
                    ("add_to_cart", {"dish_id": "D0001", "quantity": 1}),
                ),
                text_response("Here are matching options."),
            ]
        ),
    )

    assert result["status"] == "ok"
    assert len(observed_searches) == 1
    if message == "a dessert under 150":
        assert observed_searches[0]["cuisine"] == "Desserts"
        assert observed_searches[0]["dish_name"] is None
        assert observed_searches[0]["max_dish_price"] == 150
    else:
        assert all(
            observed_searches[0][key] == value
            for key, value in search_args.items()
        )
    assert result["tool_calls"][0]["name"] == "search_restaurants"
    assert result["tool_calls"][0]["result"]["ok"] is True
    blocked_additions = [
        call for call in result["tool_calls"] if call["name"] == "add_to_cart"
    ]
    assert len(blocked_additions) == 1
    assert blocked_additions[0]["result"]["blocked_by_guardrail"] is True
    assert all(
        call["name"] != "place_order" for call in result["tool_calls"]
    )
    genie.clear_session(user.id, sid)


def test_specific_dessert_search_keeps_the_requested_dish_name(monkeypatch):
    user = make_agent_user()
    observed = []
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "search_restaurants",
        lambda args, **_kwargs: observed.append(args) or {"ok": True, "count": 0},
    )

    result = genie.execute_guarded_tool(
        "search_restaurants",
        {"dish_name": "Gulab Jamun"},
        user=user,
        latest_user_message="Find Gulab Jamun",
    )

    assert result["ok"] is True
    assert observed[0]["dish_name"] == "Gulab Jamun"
    assert observed[0]["cuisine"] is None


def test_vague_food_request_clarifies_without_any_tool_or_mutation(monkeypatch):
    user = make_agent_user()
    sid = f"vague-request-{uuid4()}"
    for tool_name in ("search_restaurants", "add_to_cart", "preview_order", "place_order"):
        monkeypatch.setitem(
            genie.TOOL_DISPATCH,
            tool_name,
            lambda *_args, _tool_name=tool_name, **_kwargs: pytest.fail(
                f"{_tool_name} must not run for a vague request"
            ),
        )

    result = genie.run_genie_turn(
        user,
        "something nice",
        session_id=sid,
        client=fake_client([]),
    )

    assert classify_request_intent("something nice") is RequestIntent.AMBIGUOUS
    assert result["status"] == "ok"
    assert "?" in result["reply"]
    assert result["reply"] == (
        "Would you like recommendations, or would you like me to add or "
        "order a specific dish? Please clarify before I change your cart."
    )
    assert result["tool_calls"] == []
    genie.clear_session(user.id, sid)


def test_hinglish_ambiguous_request_gets_hinglish_clarification(monkeypatch):
    user = make_agent_user()
    sid = f"hinglish-ambiguous-request-{uuid4()}"
    monkeypatch.setattr(
        genie,
        "classify_request_intent",
        lambda _message: RequestIntent.AMBIGUOUS,
    )

    result = genie.run_genie_turn(
        user,
        "Mujhe kuch accha chahiye",
        session_id=sid,
    )

    assert result["status"] == "ok"
    assert result["reply"] == (
        "Aap recommendations chahte hain, ya kisi specific dish ko cart mein "
        "add karwana ya order karna chahte hain? Cart mein koi badlav karne "
        "se pehle please clarify karein."
    )
    assert result["tool_calls"] == []
    genie.clear_session(user.id, sid)


def test_explicit_cart_addition_uses_validated_tool_without_preview_or_placement(
    monkeypatch,
):
    user = make_agent_user()
    sid = f"explicit-cart-add-{uuid4()}"
    additions = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "nonveg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        lambda args, **_kwargs: additions.append(args)
        or {"ok": True, "cart": {"items": []}},
    )
    for tool_name in ("preview_order", "place_order"):
        monkeypatch.setitem(
            genie.TOOL_DISPATCH,
            tool_name,
            lambda *_args, _tool_name=tool_name, **_kwargs: pytest.fail(
                f"{_tool_name} is not authorized by a cart-addition request"
            ),
        )

    result = genie.run_genie_turn(
        user,
        "add two chicken biryanis to my cart",
        session_id=sid,
        client=fake_client(
            [
                tool_response(
                    ("add_to_cart", {"dish_id": "D0001", "quantity": 2})
                ),
                text_response("Added two items to your cart."),
            ]
        ),
    )

    assert result["status"] == "ok"
    assert additions == [{"dish_id": "D0001", "quantity": 2}]
    assert [call["name"] for call in result["tool_calls"]] == ["add_to_cart"]
    genie.clear_session(user.id, sid)


def test_order_intent_previews_before_later_turn_confirmation(monkeypatch):
    user = make_agent_user()
    sid = f"explicit-order-later-confirm-{uuid4()}"
    item = {
        "dish_id": "D0001",
        "dish_name": "Paneer Biryani",
        "quantity": 10,
        "unit_price": "100.00",
        "line_total": "1000.00",
    }
    cart = {
        "items": [item],
        "subtotal": "1000.00",
        "budget": "5000.00",
        "budget_exceeded": False,
    }
    preview = {
        "preview_id": "test-order-preview-id",
        "status": "pending",
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        "items": [item],
        "subtotal": "1000.00",
        "delivery_fee": "10.00",
        "grand_total": "1010.00",
        "user_budget": "5000.00",
        "budget_exceeded": False,
        "high_value_confirmation_required": False,
    }
    place_calls = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "5000.00",
        },
    )
    monkeypatch.setattr(genie, "_check_preview_is_high_value", lambda *_: False)
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "search_restaurants",
        lambda *_args, **_kwargs: {
            "ok": True,
            "count": 1,
            "restaurants": [{"id": "R001"}],
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        lambda *_args, **_kwargs: {"ok": True, "cart": cart},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "view_cart",
        lambda *_args, **_kwargs: {"ok": True, "cart": cart},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "preview_order",
        lambda *_args, **_kwargs: {"ok": True, "preview": preview},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        lambda args, **_kwargs: place_calls.append(args)
        or {"ok": True, "order": {"status": "PLACED"}},
    )

    client = fake_client(
        [
            tool_response(
                ("search_restaurants", {"dish_name": "Paneer Biryani"}),
                ("add_to_cart", {"dish_id": "D0001", "quantity": 10}),
                (
                    "place_order",
                    {"preview_id": "not-yet-shown", "confirm": True},
                ),
            ),
            text_response("I have added the items."),
            tool_response(
                (
                    "place_order",
                    {
                        "preview_id": "test-order-preview-id",
                        "confirm": True,
                    },
                )
            ),
            text_response("The confirmed order was placed."),
        ]
    )

    initial = genie.run_genie_turn(
        user,
        "order 10 paneer biryanis for the office",
        session_id=sid,
        client=client,
    )

    assert initial["status"] == "ok"
    assert initial["reply"].startswith("Final order preview:")
    assert "Grand total: ₹1010.00" in initial["reply"]
    assert place_calls == []
    assert any(
        call["name"] == "place_order"
        and call["result"].get("blocked_by_guardrail") is True
        for call in initial["tool_calls"]
    )

    confirmed = genie.run_genie_turn(
        user,
        "Please place the order",
        session_id=sid,
        client=client,
    )

    assert confirmed["status"] == "ok"
    assert len(place_calls) == 1
    assert place_calls[0]["preview_id"] == "test-order-preview-id"
    genie.clear_session(user.id, sid)


def test_total_budget_is_not_used_as_a_per_dish_search_limit(monkeypatch):
    user = make_agent_user()
    calls = []

    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "search_restaurants",
        lambda args, **kwargs: calls.append(args) or {"ok": True},
    )

    genie.execute_guarded_tool(
        "search_restaurants",
        {"max_dish_price": 125},
        user=user,
        latest_user_message="Find dinner under ₹300 total",
        effective_budget=Decimal("300.00"),
    )

    assert calls[0]["max_dish_price"] == 125


def test_cart_profile_budget_is_not_overwritten_by_turn_budget(monkeypatch):
    user = make_agent_user()
    saved_cart = {
        "subtotal": "350.00",
        "budget": "500.00",
        "budget_exceeded": False,
    }
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "view_cart",
        lambda *args, **kwargs: {"ok": True, "cart": saved_cart},
    )

    result = genie.execute_guarded_tool(
        "view_cart",
        {},
        user=user,
        latest_user_message="Show me my cart under ₹300",
        effective_budget=Decimal("300.00"),
    )

    assert result["cart"]["budget"] == "500.00"
    assert result["effective_turn_budget"] == "300.00"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Keep the total under ₹300", 300),
        ("I have ₹500 total, max ₹200 per dish", 500),
        ("Each dish should be under ₹200", None),
    ],
)
def test_extract_request_budget_separates_per_dish_limits(message, expected):
    budget = extract_request_budget(message)
    assert budget == (None if expected is None else Decimal(expected))


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Keep the total under ₹300", None),
        ("Max ₹200 per dish, total under ₹500", 200),
        ("Each dish should be under ₹200", 200),
    ],
)
def test_extract_per_dish_limit_separately(message, expected):
    limit = extract_request_max_dish_price(message)
    assert limit == (None if expected is None else Decimal(expected))


def test_explicit_per_dish_limit_applies_only_to_dish_search(monkeypatch):
    user = make_agent_user()
    calls = []
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "search_restaurants",
        lambda args, **kwargs: calls.append(args) or {"ok": True},
    )

    genie.execute_guarded_tool(
        "search_restaurants",
        {"max_dish_price": 250},
        user=user,
        latest_user_message="Find dinner with dishes under ₹200 each",
        effective_budget=Decimal("500.00"),
        request_max_dish_price=Decimal("200.00"),
    )

    assert calls[0]["max_dish_price"] == 200


def test_over_budget_preview_is_reported_as_unplaceable():
    reply = genie._format_order_preview(
        {
            "items": [
                {
                    "dish_name": "Veg Thali",
                    "quantity": 2,
                    "unit_price": "180.00",
                    "line_total": "360.00",
                }
            ],
            "subtotal": "360.00",
            "delivery_fee": "20.00",
            "grand_total": "380.00",
            "user_budget": "300.00",
            "budget_exceeded": True,
            "high_value_confirmation_required": False,
        }
    )

    assert "Grand total: ₹380.00" in reply
    assert "Budget: ₹300.00 — exceeded" in reply
    assert "cannot be placed" in reply
    assert "within budget" not in reply
    assert "confirm in a separate message" not in reply


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Please place the order", True),
        ("Yes, I confirm the order", True),
        ("Can you confirm the price?", False),
        ("Confirm the total", False),
        ("Show me the preview", False),
        ("Yes, but wait", False),
    ],
)
def test_explicit_order_confirmation_language(message, expected):
    assert user_explicitly_confirmed(message) is expected


def test_initial_order_request_cannot_place_without_a_previously_shown_preview(
    monkeypatch,
):
    user = make_agent_user()
    calls = []

    monkeypatch.setattr(genie, "_check_preview_is_high_value", lambda *_: False)
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        lambda *args, **kwargs: calls.append((args, kwargs)) or {"ok": True},
    )

    result = genie.execute_guarded_tool(
        "place_order",
        {"preview_id": "preview-1", "confirm": True},
        user=user,
        latest_user_message="Please place the order",
        session_id="chat-1",
        shown_preview_id=None,
    )

    assert result["blocked_by_guardrail"] is True
    assert calls == []


def test_price_question_cannot_confirm_a_previously_shown_preview(monkeypatch):
    user = make_agent_user()
    calls = []

    monkeypatch.setattr(genie, "_check_preview_is_high_value", lambda *_: False)
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        lambda *args, **kwargs: calls.append((args, kwargs)) or {"ok": True},
    )

    result = genie.execute_guarded_tool(
        "place_order",
        {"preview_id": "preview-1", "confirm": True},
        user=user,
        latest_user_message="Can you confirm the price?",
        session_id="chat-1",
        shown_preview_id="preview-1",
    )

    assert result["blocked_by_guardrail"] is True
    assert calls == []


def test_later_turn_confirmation_requires_extra_high_value_acknowledgement(
    monkeypatch,
):
    user = make_agent_user()
    calls = []

    monkeypatch.setattr(genie, "_check_preview_is_high_value", lambda *_: True)
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        lambda *args, **kwargs: calls.append((args, kwargs)) or {"ok": True},
    )

    args = {
        "preview_id": "preview-1",
        "confirm": True,
        "high_value_confirmed": True,
    }
    blocked = genie.execute_guarded_tool(
        "place_order",
        args,
        user=user,
        latest_user_message="Yes, place the order",
        session_id="chat-1",
        shown_preview_id="preview-1",
    )

    assert blocked["blocked_by_guardrail"] is True
    assert calls == []

    accepted = genie.execute_guarded_tool(
        "place_order",
        args,
        user=user,
        latest_user_message="Yes, I confirm the high-value order over 2000",
        session_id="chat-1",
        shown_preview_id="preview-1",
    )

    assert accepted["ok"] is True
    assert len(calls) == 1


@pytest.mark.parametrize("model_requests_preview", [False, True])
def test_order_addition_gets_one_final_preview_and_never_places(
    monkeypatch,
    model_requests_preview,
):
    user = make_agent_user()
    sid = f"auto-preview-{uuid4()}"
    cart_items = [
        {
            "dish_id": "D0001",
            "dish_name": "Paneer Biryani",
            "quantity": 2,
            "unit_price": "100.00",
            "line_total": "200.00",
        },
        {
            "dish_id": "D0002",
            "dish_name": "Garlic Naan",
            "quantity": 1,
            "unit_price": "30.00",
            "line_total": "30.00",
        },
    ]
    cart = {
        "items": cart_items,
        "subtotal": "230.00",
        "budget": "500.00",
        "budget_exceeded": False,
    }
    expiry = datetime.now(timezone.utc) + timedelta(minutes=10)
    preview = {
        "preview_id": "internal-preview-id",
        "status": "pending",
        "expires_at": expiry.isoformat(),
        "items": cart_items,
        "subtotal": "230.00",
        "delivery_fee": "10.00",
        "grand_total": "240.00",
        "user_budget": "300.00",
        "budget_exceeded": False,
        "high_value_confirmation_required": False,
    }
    calls = []

    def dispatch(name, result):
        def run(args, **kwargs):
            calls.append((name, args, kwargs))
            return result
        return run

    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        dispatch("add_to_cart", {"ok": True, "cart": cart}),
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "view_cart",
        dispatch("view_cart", {"ok": True, "cart": cart}),
    )

    def preview_dispatch(args, **kwargs):
        calls.append(("preview_order", args, kwargs))
        assert kwargs["budget_override"] == Decimal("300.00")
        return {"ok": True, "preview": preview}

    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "preview_order",
        preview_dispatch,
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        dispatch("place_order", {"ok": True}),
    )

    add_call = SimpleNamespace(
        name="add_to_cart",
        args={"dish_id": "D0001", "quantity": 2},
    )
    function_calls = [
        add_call,
        SimpleNamespace(
            name="add_to_cart",
            args={"dish_id": "D0002", "quantity": 1},
        ),
    ]
    if model_requests_preview:
        function_calls.append(
            SimpleNamespace(name="preview_order", args={})
        )

    model_tool_response = SimpleNamespace(
        function_calls=function_calls,
        candidates=[SimpleNamespace(content=types.Content(role="model", parts=[]))],
    )
    model_text_response = SimpleNamespace(
        function_calls=[],
        text="I added the items to your cart.",
        candidates=[],
    )

    class FakeModels:
        def __init__(self):
            self.responses = [model_tool_response, model_text_response]

        def generate_content(self, **_kwargs):
            return self.responses.pop(0)

    fake_client = SimpleNamespace(models=FakeModels())
    result = genie.run_genie_turn(
        user,
        "Order two paneer biryanis under ₹300 total",
        session_id=sid,
        client=fake_client,
    )

    assert result["status"] == "ok"
    assert result["reply"].startswith("Final order preview:")
    assert "Paneer Biryani x2" in result["reply"]
    assert "Garlic Naan x1" in result["reply"]
    assert "Delivery fee: ₹10.00" in result["reply"]
    assert "Grand total: ₹240.00" in result["reply"]
    assert "internal-preview-id" not in result["reply"]
    assert [name for name, _, _ in calls].count("add_to_cart") == 2
    assert "internal-preview-id" not in repr(result["tool_calls"])
    assert [name for name, _, _ in calls].count("preview_order") == 1
    assert [name for name, _, _ in calls].count("view_cart") == 1
    assert [name for name, _, _ in calls].count("place_order") == 0

    monkeypatch.setattr(genie, "_check_preview_is_high_value", lambda *_: False)
    fake_client.models.responses = [
        SimpleNamespace(
            function_calls=[
                SimpleNamespace(
                    name="place_order",
                    args={
                        "preview_id": "internal-preview-id",
                        "confirm": True,
                    },
                )
            ],
            candidates=[
                SimpleNamespace(content=types.Content(role="model", parts=[]))
            ],
        ),
        SimpleNamespace(
            function_calls=[],
            text="Your order has been placed.",
            candidates=[],
        ),
    ]
    confirmation = genie.run_genie_turn(
        user,
        "Please place the order",
        session_id=sid,
        client=fake_client,
    )

    assert confirmation["status"] == "ok"
    assert [name for name, _, _ in calls].count("place_order") == 1
    assert "internal-preview-id" not in repr(confirmation["tool_calls"])
    genie.clear_session(user.id, sid)


def test_timeout_after_cart_mutation_still_returns_preview_without_replaying(
    monkeypatch,
):
    user = make_agent_user()
    sid = f"timeout-after-add-{uuid4()}"
    item = {
        "dish_id": "D0002",
        "dish_name": "Veg Thali",
        "quantity": 1,
        "unit_price": "180.00",
        "line_total": "180.00",
    }
    cart = {
        "items": [item],
        "subtotal": "180.00",
        "budget": "500.00",
        "budget_exceeded": False,
    }
    preview = {
        "preview_id": "timeout-preview",
        "status": "pending",
        "expires_at": (
            datetime.now(timezone.utc) + timedelta(minutes=10)
        ).isoformat(),
        "items": [item],
        "subtotal": "180.00",
        "delivery_fee": "0.00",
        "grand_total": "180.00",
        "user_budget": "500.00",
        "budget_exceeded": False,
        "high_value_confirmation_required": False,
    }
    calls = []

    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        lambda *args, **kwargs: calls.append("add_to_cart")
        or {"ok": True, "cart": cart},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "view_cart",
        lambda *args, **kwargs: calls.append("view_cart")
        or {"ok": True, "cart": cart},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "preview_order",
        lambda *args, **kwargs: calls.append("preview_order")
        or {"ok": True, "preview": preview},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        lambda *args, **kwargs: calls.append("place_order")
        or {"ok": True},
    )

    class TimeoutAfterMutation:
        def __init__(self):
            self.first_generation = True

        def generate_content(self, **_kwargs):
            if self.first_generation:
                self.first_generation = False
                return SimpleNamespace(
                    function_calls=[
                        SimpleNamespace(
                            name="add_to_cart",
                            args={"dish_id": "D0002", "quantity": 1},
                        )
                    ],
                    candidates=[
                        SimpleNamespace(
                            content=types.Content(role="model", parts=[])
                        )
                    ],
                )
            raise TimeoutError("Gemini request timed out")

    result = genie.run_genie_turn(
        user,
        "Order one veg thali",
        session_id=sid,
        client=SimpleNamespace(models=TimeoutAfterMutation()),
    )

    assert result["status"] == "error"
    assert result["reply"].startswith("Final order preview:")
    assert calls.count("add_to_cart") == 1
    assert calls.count("view_cart") == 1
    assert calls.count("preview_order") == 1
    assert calls.count("place_order") == 0
    genie.clear_session(user.id, sid)


def test_preview_failure_is_reported_and_never_placed(monkeypatch):
    user = make_agent_user()
    sid = f"preview-failure-{uuid4()}"
    item = {
        "dish_id": "D0003",
        "dish_name": "Dal Rice",
        "quantity": 1,
        "unit_price": "120.00",
        "line_total": "120.00",
    }
    cart = {
        "items": [item],
        "subtotal": "120.00",
        "budget": "500.00",
        "budget_exceeded": False,
    }
    calls = []

    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        lambda *args, **kwargs: calls.append("add_to_cart")
        or {"ok": True, "cart": cart},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "view_cart",
        lambda *args, **kwargs: calls.append("view_cart")
        or {"ok": True, "cart": cart},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "preview_order",
        lambda *args, **kwargs: calls.append("preview_order")
        or {"ok": False, "error": "Preview storage unavailable"},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        lambda *args, **kwargs: calls.append("place_order")
        or {"ok": True},
    )

    class FakeModels:
        def __init__(self):
            self.responses = [
                SimpleNamespace(
                    function_calls=[
                        SimpleNamespace(
                            name="add_to_cart",
                            args={"dish_id": "D0003", "quantity": 1},
                        )
                    ],
                    candidates=[
                        SimpleNamespace(
                            content=types.Content(role="model", parts=[])
                        )
                    ],
                ),
                SimpleNamespace(
                    function_calls=[],
                    text="I added the dish.",
                    candidates=[],
                ),
            ]

        def generate_content(self, **_kwargs):
            return self.responses.pop(0)

    result = genie.run_genie_turn(
        user,
        "Order one dal rice",
        session_id=sid,
        client=SimpleNamespace(models=FakeModels()),
    )

    assert "could not create an order preview" in result["reply"]
    assert "Preview storage unavailable" in result["reply"]
    assert "No order was placed." in result["reply"]
    assert calls == ["add_to_cart", "view_cart", "preview_order"]
    genie.clear_session(user.id, sid)


def test_repeated_get_menu_call_is_suppressed_and_stops_loop(monkeypatch):
    user = make_agent_user()
    sid = f"repeat-menu-{uuid4()}"
    menu_calls = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "get_menu",
        lambda args, **_kwargs: menu_calls.append(args["restaurant_id"])
        or {"ok": True, "count": 0, "dishes": []},
    )

    result = genie.run_genie_turn(
        user,
        "Show me dinner options",
        session_id=sid,
        client=fake_client(
            [
                tool_response(("get_menu", {"restaurant_id": "R001"})),
                tool_response(("get_menu", {"restaurant_id": "R001"})),
            ]
        ),
    )

    assert result["error"] == "repeated_tool_call_loop"
    assert "stopped" in result["reply"]
    assert menu_calls == ["R001"]
    assert [call["name"] for call in result["tool_calls"]] == ["get_menu"]
    genie.clear_session(user.id, sid)


def test_repeated_tool_batch_is_not_reexecuted(monkeypatch):
    user = make_agent_user()
    sid = f"repeat-batch-{uuid4()}"
    calls = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "search_restaurants",
        lambda args, **_kwargs: calls.append(("search_restaurants", args))
        or {"ok": True, "count": 1, "restaurants": [{"id": "R001"}]},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "get_menu",
        lambda args, **_kwargs: calls.append(("get_menu", args))
        or {"ok": True, "count": 0, "dishes": []},
    )
    repeated_batch = tool_response(
        ("search_restaurants", {"cuisine": "Italian"}),
        ("get_menu", {"restaurant_id": "R001"}),
    )

    result = genie.run_genie_turn(
        user,
        "Find Italian options",
        session_id=sid,
        client=fake_client([repeated_batch, repeated_batch]),
    )

    assert result["error"] == "repeated_tool_call_loop"
    assert [name for name, _ in calls] == ["search_restaurants", "get_menu"]
    genie.clear_session(user.id, sid)


def test_different_restaurant_menu_calls_are_preserved(monkeypatch):
    user = make_agent_user()
    sid = f"different-menus-{uuid4()}"
    menu_calls = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "get_menu",
        lambda args, **_kwargs: menu_calls.append(args["restaurant_id"])
        or {"ok": True, "count": 1, "dishes": []},
    )

    result = genie.run_genie_turn(
        user,
        "Show me menu options",
        session_id=sid,
        client=fake_client(
            [
                tool_response(
                    ("get_menu", {"restaurant_id": "R001"}),
                    ("get_menu", {"restaurant_id": "R002"}),
                ),
                text_response("Here are the available options."),
            ]
        ),
    )

    assert result["status"] == "ok"
    assert menu_calls == ["R001", "R002"]
    assert [call["name"] for call in result["tool_calls"]] == [
        "get_menu",
        "get_menu",
    ]
    genie.clear_session(user.id, sid)


def test_identical_menu_calls_in_separate_turns_are_not_deduplicated(
    monkeypatch,
):
    user = make_agent_user()
    sid = f"separate-menu-turns-{uuid4()}"
    menu_calls = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "get_menu",
        lambda args, **_kwargs: menu_calls.append(args["restaurant_id"])
        or {"ok": True, "count": 0, "dishes": []},
    )

    for message in ("Show me menu options", "Show me menu options again"):
        result = genie.run_genie_turn(
            user,
            message,
            session_id=sid,
            client=fake_client(
                [
                    tool_response(("get_menu", {"restaurant_id": "R001"})),
                    text_response("No suitable dishes were found."),
                ]
            ),
        )
        assert result["status"] == "ok"

    assert menu_calls == ["R001", "R001"]
    genie.clear_session(user.id, sid)


def test_duplicate_cart_mutation_is_only_executed_once(monkeypatch):
    user = make_agent_user()
    sid = f"duplicate-add-{uuid4()}"
    item = {
        "dish_id": "D0001",
        "dish_name": "Paneer Biryani",
        "quantity": 1,
        "unit_price": "180.00",
        "line_total": "180.00",
    }
    cart = {
        "items": [item],
        "subtotal": "180.00",
        "budget": "500.00",
        "budget_exceeded": False,
    }
    preview = {
        "preview_id": "duplicate-add-preview",
        "status": "pending",
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        "items": [item],
        "subtotal": "180.00",
        "delivery_fee": "10.00",
        "grand_total": "190.00",
        "user_budget": "500.00",
        "budget_exceeded": False,
        "high_value_confirmation_required": False,
    }
    calls = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        lambda *_args, **_kwargs: calls.append("add_to_cart")
        or {"ok": True, "cart": cart},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "view_cart",
        lambda *_args, **_kwargs: calls.append("view_cart")
        or {"ok": True, "cart": cart},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "preview_order",
        lambda *_args, **_kwargs: calls.append("preview_order")
        or {"ok": True, "preview": preview},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        lambda *_args, **_kwargs: pytest.fail("No automatic placement"),
    )

    result = genie.run_genie_turn(
        user,
        "Order Paneer Biryani",
        session_id=sid,
        client=fake_client(
            [
                tool_response(
                    ("add_to_cart", {"dish_id": "D0001", "quantity": 1}),
                    ("add_to_cart", {"dish_id": "D0001", "quantity": 1}),
                ),
                text_response("I added the dish."),
            ]
        ),
    )

    assert result["status"] == "ok"
    assert calls == ["add_to_cart", "view_cart", "preview_order"]
    assert any(
        call["name"] == "add_to_cart"
        and call["result"].get("duplicate_suppressed") is True
        for call in result["tool_calls"]
    )
    genie.clear_session(user.id, sid)


def test_search_menu_add_and_preview_workflow_remains_valid(monkeypatch):
    user = make_agent_user()
    sid = f"workflow-{uuid4()}"
    item = {
        "dish_id": "D0001",
        "dish_name": "Paneer Biryani",
        "quantity": 1,
        "unit_price": "180.00",
        "line_total": "180.00",
    }
    cart = {
        "items": [item],
        "subtotal": "180.00",
        "budget": "500.00",
        "budget_exceeded": False,
    }
    preview = {
        "preview_id": "workflow-preview",
        "status": "pending",
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        "items": [item],
        "subtotal": "180.00",
        "delivery_fee": "10.00",
        "grand_total": "190.00",
        "user_budget": "300.00",
        "budget_exceeded": False,
        "high_value_confirmation_required": False,
    }
    calls = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "search_restaurants",
        lambda args, **_kwargs: calls.append("search_restaurants")
        or {"ok": True, "count": 1, "restaurants": [{"id": "R001"}]},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "get_menu",
        lambda args, **_kwargs: calls.append("get_menu")
        or {
            "ok": True,
            "count": 1,
            "dishes": [{"id": "D0001", "name": "Paneer Biryani"}],
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        lambda args, **_kwargs: calls.append("add_to_cart")
        or {"ok": True, "cart": cart},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "view_cart",
        lambda args, **_kwargs: calls.append("view_cart")
        or {"ok": True, "cart": cart},
    )

    def create_preview(args, **kwargs):
        calls.append("preview_order")
        assert kwargs["budget_override"] == Decimal("300.00")
        return {"ok": True, "preview": preview}

    monkeypatch.setitem(genie.TOOL_DISPATCH, "preview_order", create_preview)
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        lambda *_args, **_kwargs: pytest.fail(
            "place_order must never be called by the initial order request"
        ),
    )

    result = genie.run_genie_turn(
        user,
        "Order Paneer Biryani under ₹300 total",
        session_id=sid,
        client=fake_client(
            [
                tool_response(
                    ("search_restaurants", {"dish_name": "Paneer Biryani"})
                ),
                tool_response(("get_menu", {"restaurant_id": "R001"})),
                tool_response(("add_to_cart", {"dish_id": "D0001", "quantity": 1})),
                tool_response(("preview_order", {})),
                text_response("I have finished the request."),
            ]
        ),
    )

    assert result["status"] == "ok"
    assert result["reply"].startswith("Final order preview:")
    assert "Grand total: ₹190.00" in result["reply"]
    assert calls == [
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
    ]
    genie.clear_session(user.id, sid)


def test_round_limit_after_successful_add_still_previews_without_placing(
    monkeypatch,
):
    user = make_agent_user()
    sid = f"limit-preview-{uuid4()}"
    item = {
        "dish_id": "D0002",
        "dish_name": "Veg Thali",
        "quantity": 1,
        "unit_price": "180.00",
        "line_total": "180.00",
    }
    cart = {
        "items": [item],
        "subtotal": "180.00",
        "budget": "500.00",
        "budget_exceeded": False,
    }
    preview = {
        "preview_id": "limit-preview-id",
        "status": "pending",
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        "items": [item],
        "subtotal": "180.00",
        "delivery_fee": "10.00",
        "grand_total": "190.00",
        "user_budget": "500.00",
        "budget_exceeded": False,
        "high_value_confirmation_required": False,
    }
    calls = []
    monkeypatch.setattr(genie, "MAX_TOOL_ROUNDS", 1)
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        lambda args, **_kwargs: calls.append("add_to_cart")
        or {"ok": True, "cart": cart},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "view_cart",
        lambda args, **_kwargs: calls.append("view_cart")
        or {"ok": True, "cart": cart},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "preview_order",
        lambda args, **_kwargs: calls.append("preview_order")
        or {"ok": True, "preview": preview},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "search_restaurants",
        lambda *_args, **_kwargs: pytest.fail(
            "The tool call at the round limit must not be executed"
        ),
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        lambda *_args, **_kwargs: pytest.fail("No automatic placement"),
    )

    result = genie.run_genie_turn(
        user,
        "Order one veg thali",
        session_id=sid,
        client=fake_client(
            [
                tool_response(("add_to_cart", {"dish_id": "D0002", "quantity": 1})),
                tool_response(("search_restaurants", {"cuisine": "Italian"})),
            ]
        ),
    )

    assert result["error"] == "max_tool_rounds_exceeded"
    assert result["reply"].startswith("Final order preview:")
    assert calls == ["add_to_cart", "view_cart", "preview_order"]
    genie.clear_session(user.id, sid)


def test_order_without_successful_add_does_not_generate_preview(monkeypatch):
    user = make_agent_user()
    sid = f"no-add-preview-{uuid4()}"
    preview_calls = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "preview_order",
        lambda *_args, **_kwargs: preview_calls.append("preview_order")
        or {"ok": True, "preview": {}},
    )

    result = genie.run_genie_turn(
        user,
        "Order the special paneer dish",
        session_id=sid,
        client=fake_client(
            [
                tool_response(("preview_order", {})),
                text_response("I could not add an item."),
            ]
        ),
    )

    assert result["status"] == "ok"
    assert preview_calls == []
    assert "Final order preview:" not in result["reply"]
    genie.clear_session(user.id, sid)


@pytest.mark.parametrize(
    "message",
    [
        "something nice",
        "What dishes should I add to my cart?",
    ],
)
def test_ambiguous_or_recommendation_turn_never_generates_preview(
    monkeypatch,
    message,
):
    user = make_agent_user()
    sid = f"no-preview-{uuid4()}"
    preview_calls = []
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "preview_order",
        lambda *_args, **_kwargs: preview_calls.append("preview_order")
        or {"ok": True, "preview": {}},
    )
    if classify_request_intent(message) is RequestIntent.AMBIGUOUS:
        client = fake_client([])
    else:
        client = fake_client(
            [
                tool_response(("preview_order", {})),
                text_response("I can help you choose."),
            ]
        )

    result = genie.run_genie_turn(
        user,
        message,
        session_id=sid,
        client=client,
    )

    assert result["tool_calls"] == [] or all(
        call["name"] != "preview_order"
        or call["result"].get("ok") is not True
        for call in result["tool_calls"]
    )
    assert preview_calls == []
    genie.clear_session(user.id, sid)


def test_zero_result_cuisine_search_clarifies_without_cart_mutation(monkeypatch):
    user = make_agent_user()
    sid = f"zero-cuisine-{uuid4()}"
    calls = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": ["soy"],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "search_restaurants",
        lambda args, **_kwargs: calls.append(("search", args))
        or {"ok": True, "count": 0, "restaurants": []},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        lambda *_args, **_kwargs: pytest.fail(
            "A zero-result cuisine search must not mutate the cart"
        ),
    )

    result = genie.run_genie_turn(
        user,
        "Find Chinese food",
        session_id=sid,
        client=fake_client(
            [
                tool_response(("search_restaurants", {"cuisine": "Chinese"})),
            ]
        ),
    )

    assert result["status"] == "ok"
    assert "couldn't find any restaurants matching that cuisine" in result["reply"]
    assert "haven't verified an alternative dish yet" in result["reply"]
    assert "Would you like to explore another cuisine or alternative?" in result["reply"]
    assert len(calls) == 1
    assert calls[0][0] == "search"
    assert calls[0][1]["cuisine"] == "Chinese"
    assert all(call["name"] != "add_to_cart" for call in result["tool_calls"])
    genie.clear_session(user.id, sid)


def test_alternative_recommendation_uses_verified_safe_menu_item(monkeypatch):
    user = make_agent_user()
    sid = f"verified-alternative-{uuid4()}"
    calls = []
    safe_dish = {
        "id": "D0020",
        "name": "Thai Basil Rice",
        "veg_type": "veg",
        "jain_friendly": True,
        "allergens": ["sesame"],
        "price": "210.00",
    }
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": ["soy"],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "search_restaurants",
        lambda args, **_kwargs: calls.append(("search", args))
        or {"ok": True, "count": 1, "restaurants": [{"id": "R020"}]},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "get_menu",
        lambda args, **_kwargs: calls.append(("menu", args))
        or {"ok": True, "count": 1, "dishes": [safe_dish]},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        lambda *_args, **_kwargs: pytest.fail(
            "Alternative recommendations must not modify the cart"
        ),
    )

    result = genie.run_genie_turn(
        user,
        "Show me Thai options instead",
        session_id=sid,
        client=fake_client(
            [
                tool_response(("search_restaurants", {"cuisine": "Thai"})),
                tool_response(("get_menu", {"restaurant_id": "R020"})),
                text_response("Thai Basil Rice is available as an alternative."),
            ]
        ),
    )

    assert result["status"] == "ok"
    assert "Thai Basil Rice" in result["reply"]
    assert [name for name, _args in calls] == ["search", "menu"]
    assert calls[0][1]["cuisine"] == "Thai"
    assert calls[1][1]["restaurant_id"] == "R020"
    assert "soy" not in safe_dish["allergens"]
    assert all(call["name"] != "add_to_cart" for call in result["tool_calls"])
    genie.clear_session(user.id, sid)


def test_no_verified_alternative_is_reported_without_cart_mutation(monkeypatch):
    user = make_agent_user()
    sid = f"no-safe-alternative-{uuid4()}"
    calls = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": ["soy"],
            "budget": "500.00",
        },
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "search_restaurants",
        lambda args, **_kwargs: calls.append("search")
        or {"ok": True, "count": 1, "restaurants": [{"id": "R021"}]},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "get_menu",
        lambda *_args, **_kwargs: calls.append("menu")
        or {"ok": True, "count": 0, "dishes": []},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        lambda *_args, **_kwargs: pytest.fail(
            "An unverified alternative must not be added"
        ),
    )

    result = genie.run_genie_turn(
        user,
        "Show me Thai options instead",
        session_id=sid,
        client=fake_client(
            [
                tool_response(("search_restaurants", {"cuisine": "Thai"})),
                tool_response(("get_menu", {"restaurant_id": "R021"})),
                text_response(
                    "I couldn't verify a suitable alternative from the menu."
                ),
            ]
        ),
    )

    assert result["status"] == "ok"
    assert "couldn't verify" in result["reply"]
    assert calls == ["search", "menu"]
    assert all(call["name"] != "add_to_cart" for call in result["tool_calls"])
    genie.clear_session(user.id, sid)


def test_finalizer_reuses_valid_unchanged_preview(monkeypatch):
    user = make_agent_user()
    item = {
        "dish_id": "D0004",
        "dish_name": "Dal Rice",
        "quantity": 1,
        "unit_price": "120.00",
        "line_total": "120.00",
    }
    cart = {"items": [item], "subtotal": "120.00"}
    existing_preview = {
        "ok": True,
        "preview": {
            "preview_id": "reuse-preview-id",
            "status": "pending",
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
            "items": [item],
            "subtotal": "120.00",
            "delivery_fee": "10.00",
            "grand_total": "130.00",
            "user_budget": "500.00",
            "budget_exceeded": False,
            "high_value_confirmation_required": False,
        },
    }
    calls = []
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "view_cart",
        lambda *_args, **_kwargs: calls.append("view_cart")
        or {"ok": True, "cart": cart},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "preview_order",
        lambda *_args, **_kwargs: calls.append("preview_order")
        or pytest.fail("An unchanged valid preview must be reused"),
    )

    reply = genie._ensure_final_order_preview(
        user=user,
        message="Order one dal rice",
        session_id="reuse-preview",
        effective_budget=Decimal("500.00"),
        request_budget=None,
        shown_preview_id=None,
        existing_preview_result=existing_preview,
        recorded_tool_calls=[],
    )

    assert reply.startswith("Final order preview:")
    assert "Grand total: ₹130.00" in reply
    assert calls == ["view_cart"]


def test_failed_confirmation_does_not_mutate_cart_or_place_order(monkeypatch):
    user = make_agent_user()
    sid = f"failed-confirmation-{uuid4()}"
    genie._save_session_state(
        user.id,
        sid,
        [],
        "shown-preview",
        expected_updated_at=None,
    )
    calls = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setattr(genie, "_check_preview_is_high_value", lambda *_: False)
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "add_to_cart",
        lambda *_args, **_kwargs: calls.append("add_to_cart")
        or {"ok": True},
    )
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        lambda *_args, **_kwargs: calls.append("place_order")
        or {"ok": True},
    )

    result = genie.run_genie_turn(
        user,
        "Can you confirm the price?",
        session_id=sid,
        client=fake_client(
            [
                tool_response(
                    ("add_to_cart", {"dish_id": "D0001", "quantity": 1}),
                    (
                        "place_order",
                        {"preview_id": "shown-preview", "confirm": True},
                    ),
                ),
                text_response("I have not changed your order."),
            ]
        ),
    )

    assert result["status"] == "ok"
    assert calls == []
    assert all(
        call["result"].get("blocked_by_guardrail") is True
        for call in result["tool_calls"]
    )
    genie.clear_session(user.id, sid)


def test_consumed_preview_cannot_be_placed_by_repeated_confirmation(
    monkeypatch,
):
    user = make_agent_user()
    sid = f"repeated-confirmation-{uuid4()}"
    genie._save_session_state(
        user.id,
        sid,
        [],
        "single-use-preview",
        expected_updated_at=None,
    )
    place_calls = []
    monkeypatch.setattr(
        genie,
        "_load_profile_dict",
        lambda _user_id: {
            "city": "Pune",
            "diet": "veg",
            "allergens": [],
            "budget": "500.00",
        },
    )
    monkeypatch.setattr(genie, "_check_preview_is_high_value", lambda *_: False)
    monkeypatch.setitem(
        genie.TOOL_DISPATCH,
        "place_order",
        lambda *_args, **_kwargs: place_calls.append("place_order")
        or {"ok": True, "order": {"status": "PLACED"}},
    )

    for _ in range(2):
        result = genie.run_genie_turn(
            user,
            "Yes, I confirm the order",
            session_id=sid,
            client=fake_client(
                [
                    tool_response(
                        (
                            "place_order",
                            {
                                "preview_id": "single-use-preview",
                                "confirm": True,
                            },
                        )
                    ),
                    text_response("Confirmation processed."),
                ]
            ),
        )
        assert result["status"] == "ok"

    assert place_calls == ["place_order"]
    genie.clear_session(user.id, sid)

def test_generate_fallback_does_not_call_provider_after_deadline():
    calls = []

    class Models:
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            return text_response("should not be called")

    with pytest.raises(genie.GenieTurnDeadlineExceeded):
        genie._generate_with_fallback(
            SimpleNamespace(models=Models()),
            [],
            types.GenerateContentConfig(),
            ["primary-model", "fallback-model"],
            deadline=genie.time.monotonic() - 1,
        )

    assert calls == []
