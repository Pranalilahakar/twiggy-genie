
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest

from app.api.orders import create_order_preview_for_user
from app.database import SessionLocal
from app.models import Dish, OrderPreview, Restaurant, User, UserProfile
from app.services.order_service import advance_order_status


@pytest.fixture
def created_users():
    user_ids = []
    yield user_ids

    if user_ids:
        db = SessionLocal()
        try:
            db.query(User).filter(User.id.in_(user_ids)).delete(
                synchronize_session=False
            )
            db.commit()
        finally:
            db.close()


def create_user(client, created_users, budget=5000):
    response = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": [],
            "city": "Pune",
            "budget": budget,
        },
    )
    assert response.status_code == 200, response.text

    token = response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    profile_response = client.get("/api/me", headers=headers)
    assert profile_response.status_code == 200, profile_response.text

    created_users.append(profile_response.json()["user_id"])
    return headers


def get_safe_dish():
    db = SessionLocal()
    try:
        dishes = (
            db.query(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .filter(
                Restaurant.city == "Pune",
                Restaurant.is_open.is_(True),
                Dish.veg_type == "veg",
            )
            .all()
        )

        for dish in dishes:
            if not dish.allergens:
                return dish

        raise AssertionError("No safe vegetarian dish found in Pune.")
    finally:
        db.close()


def add_dish_to_cart(client, headers, dish_id, quantity=1):
    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish_id, "quantity": quantity},
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_preview(client, headers):
    response = client.post("/api/orders/preview", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def place_order(client, headers, preview_id, high_value_confirmed=False):
    return client.post(
        "/api/orders/place",
        headers=headers,
        json={
            "preview_id": preview_id,
            "confirm": True,
            "high_value_confirmed": high_value_confirmed,
        },
    )


def create_placed_order(client, headers):
    dish = get_safe_dish()
    add_dish_to_cart(client, headers, dish.id)
    preview = create_preview(client, headers)

    response = place_order(client, headers, preview["preview_id"])
    assert response.status_code == 200, response.text

    return response.json()


def test_order_endpoints_require_authentication(client):
    assert client.get("/api/orders").status_code == 401
    assert client.post("/api/orders/preview").status_code == 401

    response = client.post(
        "/api/orders/place",
        json={"preview_id": "invalid-preview", "confirm": True},
    )
    assert response.status_code == 401


def test_preview_does_not_modify_cart(client, created_users):
    headers = create_user(client, created_users)
    dish = get_safe_dish()

    add_dish_to_cart(client, headers, dish.id)
    cart_before = client.get("/api/cart", headers=headers).json()

    preview = create_preview(client, headers)

    cart_after = client.get("/api/cart", headers=headers).json()

    assert preview["requires_explicit_confirmation"] is True
    assert preview["status"] == "pending"
    assert preview["items"]
    assert cart_before == cart_after


def test_request_budget_preview_uses_grand_total_and_preserves_profile_budget(
    client, created_users, monkeypatch
):
    headers = create_user(client, created_users, budget=5000)
    dish = get_safe_dish()
    unit_price = Decimal(str(dish.price))
    delivery_fee = Decimal("20.00")
    applicable_budget = unit_price + Decimal("10.00")
    monkeypatch.setattr(
        "app.api.orders.DEFAULT_DELIVERY_FEE",
        delivery_fee,
    )
    add_dish_to_cart(client, headers, dish.id)

    profile_response = client.get("/api/me", headers=headers)
    user_id = UUID(profile_response.json()["user_id"])

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).one()
        preview = create_order_preview_for_user(
            current_user=user,
            db=db,
            budget_override=applicable_budget,
        )
        saved_profile = (
            db.query(UserProfile)
            .filter(UserProfile.user_id == user_id)
            .one()
        )

        assert Decimal(preview.subtotal) < applicable_budget
        assert Decimal(preview.delivery_fee) == delivery_fee
        assert Decimal(preview.grand_total) > applicable_budget
        assert preview.budget_exceeded is True
        assert Decimal(preview.user_budget) == applicable_budget
        assert Decimal(saved_profile.budget) == Decimal("5000.00")

        rejected = place_order(
            client,
            headers,
            preview.preview_id,
        )
        assert rejected.status_code == 400
        assert "exceeds the applicable budget" in rejected.json()["detail"]
    finally:
        db.close()


def test_place_order_confirmation_ownership_and_single_use(
    client, created_users
):
    headers1 = create_user(client, created_users)
    headers2 = create_user(client, created_users)

    dish = get_safe_dish()
    add_dish_to_cart(client, headers1, dish.id)
    preview = create_preview(client, headers1)

    preview_id = preview["preview_id"]

    # Explicit confirmation is required.
    unconfirmed = client.post(
        "/api/orders/place",
        headers=headers1,
        json={"preview_id": preview_id, "confirm": False},
    )
    assert unconfirmed.status_code == 400

    # Another user cannot use this preview.
    cross_user = place_order(client, headers2, preview_id)
    assert cross_user.status_code == 404

    # The owner can place the order.
    placed = place_order(client, headers1, preview_id)
    assert placed.status_code == 200, placed.text
    assert placed.json()["status"] == "PLACED"

    # The same preview cannot be used twice.
    reused = place_order(client, headers1, preview_id)
    assert reused.status_code == 409


def test_changed_cart_invalidates_preview(client, created_users):
    headers = create_user(client, created_users)
    dish = get_safe_dish()

    add_dish_to_cart(client, headers, dish.id, quantity=1)
    preview = create_preview(client, headers)

    # Change the cart after creating the preview.
    update = client.patch(
        f"/api/cart/items/{dish.id}",
        headers=headers,
        json={"quantity": 2},
    )
    assert update.status_code == 200, update.text

    response = place_order(client, headers, preview["preview_id"])
    assert response.status_code == 409


def test_expired_preview_cannot_be_used(client, created_users):
    headers = create_user(client, created_users)
    dish = get_safe_dish()

    add_dish_to_cart(client, headers, dish.id)
    preview = create_preview(client, headers)

    db = SessionLocal()
    try:
        record = (
            db.query(OrderPreview)
            .filter(OrderPreview.preview_id == preview["preview_id"])
            .first()
        )
        assert record is not None

        record.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()

    response = place_order(client, headers, preview["preview_id"])
    assert response.status_code == 400


def test_high_value_order_requires_extra_confirmation(
    client, created_users
):
    headers = create_user(client, created_users, budget=10000)
    dish = get_safe_dish()

    unit_price = Decimal(str(dish.price))
    quantity = int(Decimal("2000.00") // unit_price) + 1

    add_dish_to_cart(client, headers, dish.id, quantity=quantity)
    preview = create_preview(client, headers)

    assert Decimal(preview["grand_total"]) > Decimal("2000.00")
    assert preview["high_value_confirmation_required"] is True

    # Normal confirmation is not enough.
    blocked = place_order(
        client, headers, preview["preview_id"],
        high_value_confirmed=False,
    )
    assert blocked.status_code == 400

    # Explicit high-value confirmation allows placement.
    accepted = place_order(
        client, headers, preview["preview_id"],
        high_value_confirmed=True,
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "PLACED"


def test_order_ownership_tracking_and_status_lifecycle(
    client, created_users
):
    headers1 = create_user(client, created_users)
    headers2 = create_user(client, created_users)

    order = create_placed_order(client, headers1)
    order_id = order["order_id"]

    # Other users cannot view or track this order.
    assert client.get(
        f"/api/orders/{order_id}", headers=headers2
    ).status_code == 404

    assert client.get(
        f"/api/orders/{order_id}/track", headers=headers2
    ).status_code == 404

    # The owner can view and track it.
    detail = client.get(f"/api/orders/{order_id}", headers=headers1)
    assert detail.status_code == 200
    assert detail.json()["status"] == "PLACED"

    tracking = client.get(
        f"/api/orders/{order_id}/track", headers=headers1
    )
    assert tracking.status_code == 200
    assert tracking.json()["status"] == "PLACED"

    # Advance through the existing service in the valid sequence.
    db = SessionLocal()
    try:
        for expected in [
            "ACCEPTED",
            "PREPARING",
            "OUT_FOR_DELIVERY",
        ]:
            updated = advance_order_status(
                db,
                order_id=order_id,
                target_status=expected,
                note="Automated API test",
            )
            assert updated.status == expected
    finally:
        db.close()

    # Cancellation must be rejected after dispatch.
    cancel = client.post(
        f"/api/orders/{order_id}/cancel",
        headers=headers1,
        json={"reason": "Test cancellation"},
    )
    assert cancel.status_code == 400

    # Complete the order.
    db = SessionLocal()
    try:
        updated = advance_order_status(
            db,
            order_id=order_id,
            target_status="DELIVERED",
            note="Automated API test completed",
        )
        assert updated.status == "DELIVERED"
    finally:
        db.close()

    final_tracking = client.get(
        f"/api/orders/{order_id}/track", headers=headers1
    )
    assert final_tracking.status_code == 200
    assert final_tracking.json()["status"] == "DELIVERED"
    assert len(final_tracking.json()["history"]) >= 5


def test_update_profile_city_preserves_other_preferences(client, created_users):
    headers = create_user(client, created_users, budget=5000)

    before = client.get("/api/me", headers=headers)
    assert before.status_code == 200
    original = before.json()

    response = client.patch(
        "/api/me",
        headers=headers,
        json={"city": "Mumbai"},
    )

    assert response.status_code == 200, response.text
    updated = response.json()

    assert updated["city"] == "Mumbai"
    assert updated["user_id"] == original["user_id"]
    assert updated["diet"] == original["diet"]
    assert updated["allergens"] == original["allergens"]
    assert updated["budget"] == original["budget"]

    persisted = client.get("/api/me", headers=headers)
    assert persisted.status_code == 200
    assert persisted.json()["city"] == "Mumbai"


def test_update_profile_rejects_unsupported_city_without_changes(
    client, created_users
):
    headers = create_user(client, created_users)

    response = client.patch(
        "/api/me",
        headers=headers,
        json={"city": "Atlantis"},
    )

    assert response.status_code == 422

    profile = client.get("/api/me", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["city"] == "Pune"


def test_update_profile_city_requires_authentication(client):
    response = client.patch(
        "/api/me",
        json={"city": "Mumbai"},
    )

    assert response.status_code == 401



def test_create_profile_accepts_supported_city_and_normalizes_case(
    client, created_users
):
    response = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": [],
            "city": "mumbai",
            "budget": 500,
        },
    )

    assert response.status_code == 200, response.text

    token = response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    profile = client.get("/api/me", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["city"] == "Mumbai"

    created_users.append(profile.json()["user_id"])


def test_create_profile_rejects_unsupported_city_without_creating_user(
    client,
):
    db = SessionLocal()
    try:
        users_before = db.query(User).count()
    finally:
        db.close()

    response = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": [],
            "city": "Atlantis",
            "budget": 500,
        },
    )

    assert response.status_code == 422
    assert "not currently supported" in response.text

    db = SessionLocal()
    try:
        users_after = db.query(User).count()
    finally:
        db.close()

    assert users_after == users_before
