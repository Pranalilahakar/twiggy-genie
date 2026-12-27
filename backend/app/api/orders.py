import asyncio
import json
import secrets
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.cart import TWO_PLACES, _get_user_profile, _validate_dish_for_user
from app.database import SessionLocal, get_db
from app.models import (
    Cart,
    CartItem,
    Dish,
    Order,
    OrderItem,
    OrderPreview,
    OrderStatusHistory,
    Restaurant,
)
from app.schemas.order import (
    CancelOrderRequest,
    OrderItemResponse,
    OrderPreviewItem,
    OrderPreviewResponse,
    OrderPreviewRestaurant,
    OrderResponse,
    OrderStatusHistoryResponse,
    OrderSummaryResponse,
    OrderTrackingResponse,
    PlaceOrderRequest,
)
from app.services.auth import get_current_user
from app.services.order_service import CANCELLABLE_STATUSES, TERMINAL_STATUSES


router = APIRouter(
    prefix="/api/orders",
    tags=["Orders"],
)

PREVIEW_TTL_MINUTES = 10
HIGH_VALUE_THRESHOLD = Decimal("2000.00")
DEFAULT_DELIVERY_FEE = Decimal("0.00")
SSE_POLL_INTERVAL_SECONDS = 2.0
SSE_MAX_DURATION_SECONDS = 120.0


def _build_order_response(
    order: Order,
    db: Session,
    message: str | None = None,
) -> OrderResponse:
    order_items = (
        db.query(OrderItem)
        .filter(OrderItem.order_id == order.id)
        .order_by(OrderItem.dish_name.asc())
        .all()
    )
    restaurants = [
        OrderPreviewRestaurant(**rest)
        for rest in (order.restaurants_snapshot or [])
    ]
    return OrderResponse(
        order_id=order.id,
        status=order.status,
        items=[OrderItemResponse.model_validate(item) for item in order_items],
        restaurants=restaurants,
        subtotal=Decimal(order.subtotal).quantize(TWO_PLACES),
        delivery_fee=Decimal(order.delivery_fee).quantize(TWO_PLACES),
        grand_total=Decimal(order.grand_total).quantize(TWO_PLACES),
        created_at=order.created_at,
        updated_at=order.updated_at,
        cancelled_at=order.cancelled_at,
        cancellation_reason=order.cancellation_reason,
        message=message,
    )


def _get_owned_order(
    order_id: UUID,
    user_id: UUID,
    db: Session,
    for_update: bool = False,
) -> Order:
    query = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == user_id,
    )
    if for_update:
        query = query.with_for_update()
    order = query.first()
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )
    return order


@router.post("/preview", response_model=OrderPreviewResponse)
def create_order_preview(
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return create_order_preview_for_user(current_user=current_user, db=db)


def create_order_preview_for_user(
    current_user,
    db: Session,
    *,
    budget_override: Decimal | None = None,
):
    profile = _get_user_profile(current_user, db)

    cart = db.query(Cart).filter(Cart.user_id == current_user.id).first()
    if cart is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cart is empty",
        )

    rows = (
        db.query(CartItem, Dish, Restaurant)
        .join(Dish, CartItem.dish_id == Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(CartItem.cart_id == cart.id)
        .order_by(Dish.name.asc())
        .all()
    )

    if not rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cart is empty",
        )

    items: list[OrderPreviewItem] = []
    restaurants_by_id: dict[str, OrderPreviewRestaurant] = {}
    subtotal = Decimal("0.00")

    for cart_item, dish, restaurant in rows:
        # Re-validate city, open status, diet, and allergens against live DB state
        _validate_dish_for_user(dish, restaurant, profile)

        # Always compute pricing from current database dish price
        unit_price = Decimal(dish.price).quantize(TWO_PLACES)
        line_total = (unit_price * cart_item.quantity).quantize(TWO_PLACES)
        subtotal += line_total

        items.append(
            OrderPreviewItem(
                dish_id=dish.id,
                dish_name=dish.name,
                restaurant_id=restaurant.id,
                restaurant_name=restaurant.name,
                quantity=cart_item.quantity,
                unit_price=unit_price,
                line_total=line_total,
            )
        )

        if restaurant.id not in restaurants_by_id:
            restaurants_by_id[restaurant.id] = OrderPreviewRestaurant(
                id=restaurant.id,
                name=restaurant.name,
                city=restaurant.city,
                cuisine=restaurant.cuisine,
                rating=restaurant.rating,
                is_open=restaurant.is_open,
            )

    subtotal = subtotal.quantize(TWO_PLACES)
    delivery_fee = DEFAULT_DELIVERY_FEE.quantize(TWO_PLACES)
    grand_total = (subtotal + delivery_fee).quantize(TWO_PLACES)
    user_budget = Decimal(
        budget_override if budget_override is not None else profile.budget
    ).quantize(TWO_PLACES)
    budget_exceeded = grand_total > user_budget
    high_value_required = grand_total > HIGH_VALUE_THRESHOLD

    if high_value_required:
        confirmation_message = (
            f"Order total (₹{grand_total}) exceeds ₹{HIGH_VALUE_THRESHOLD}. "
            "Additional explicit confirmation is required before placing this order."
        )
    elif budget_exceeded:
        confirmation_message = (
            f"Order total (₹{grand_total}) exceeds your budget (₹{user_budget}). "
            "This order cannot be placed within the applicable budget."
        )
    else:
        confirmation_message = (
            "Please explicitly confirm this preview before placing the order."
        )

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=PREVIEW_TTL_MINUTES)
    preview_token = secrets.token_urlsafe(32)

    restaurants = list(restaurants_by_id.values())

    preview = OrderPreview(
        preview_id=preview_token,
        user_id=current_user.id,
        cart_id=cart.id,
        status="pending",
        items_snapshot=[item.model_dump(mode="json") for item in items],
        restaurants_snapshot=[
            rest.model_dump(mode="json") for rest in restaurants
        ],
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        grand_total=grand_total,
        user_budget=user_budget,
        budget_exceeded=budget_exceeded,
        requires_explicit_confirmation=True,
        high_value_confirmation_required=high_value_required,
        created_at=now,
        expires_at=expires_at,
    )

    try:
        db.add(preview)
        db.commit()
        db.refresh(preview)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create order preview",
        )

    return OrderPreviewResponse(
        preview_id=preview.preview_id,
        status=preview.status,
        created_at=preview.created_at,
        expires_at=preview.expires_at,
        restaurants=restaurants,
        items=items,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        grand_total=grand_total,
        user_budget=user_budget,
        budget_exceeded=budget_exceeded,
        requires_explicit_confirmation=True,
        high_value_confirmation_required=high_value_required,
        confirmation_message=confirmation_message,
    )


@router.post("/place", response_model=OrderResponse)
def place_order(
    payload: PlaceOrderRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_user_profile(current_user, db)

    if not payload.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirm=true) is required to place an order",
        )

    try:
        # Lock the preview row to prevent concurrent duplicate orders
        preview = (
            db.query(OrderPreview)
            .filter(
                OrderPreview.preview_id == payload.preview_id,
                OrderPreview.user_id == current_user.id,
            )
            .with_for_update()
            .first()
        )

        if preview is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Order preview not found",
            )

        if preview.status != "pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Order preview has already been used",
            )

        now = datetime.now(timezone.utc)
        expires_at = preview.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= now:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Order preview has expired. Please generate a new preview.",
            )

        grand_total = Decimal(preview.grand_total).quantize(TWO_PLACES)
        if preview.budget_exceeded:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Order total (₹{grand_total}) exceeds the applicable "
                    f"budget (₹{Decimal(preview.user_budget).quantize(TWO_PLACES)})."
                ),
            )

        if grand_total > HIGH_VALUE_THRESHOLD and not payload.high_value_confirmed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Order total (₹{grand_total}) exceeds ₹{HIGH_VALUE_THRESHOLD}. "
                    "Set high_value_confirmed=true to place this order."
                ),
            )

        # Ensure the user's cart has not changed since preview generation
        cart = (
            db.query(Cart)
            .filter(Cart.user_id == current_user.id)
            .with_for_update()
            .first()
        )
        if cart is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cart has changed since the preview was generated. Please create a new preview.",
            )

        cart_items = (
            db.query(CartItem)
            .filter(CartItem.cart_id == cart.id)
            .all()
        )
        snapshot_items = preview.items_snapshot or []

        cart_signature = Counter({ci.dish_id: ci.quantity for ci in cart_items})
        preview_signature = Counter(
            {item["dish_id"]: int(item["quantity"]) for item in snapshot_items}
        )
        if not snapshot_items or cart_signature != preview_signature:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cart has changed since the preview was generated. Please create a new preview.",
            )

        # Re-validate live restaurant & dish eligibility before placing order
        for snap in snapshot_items:
            dish = db.query(Dish).filter(Dish.id == snap["dish_id"]).first()
            if dish is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Dish {snap['dish_id']} is no longer available",
                )
            restaurant = (
                db.query(Restaurant)
                .filter(Restaurant.id == dish.restaurant_id)
                .first()
            )
            if restaurant is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Restaurant for dish {snap['dish_id']} is no longer available",
                )
            _validate_dish_for_user(dish, restaurant, profile)

        # Create order strictly from stored preview snapshot using Decimal
        subtotal = Decimal(preview.subtotal).quantize(TWO_PLACES)
        delivery_fee = Decimal(preview.delivery_fee).quantize(TWO_PLACES)

        order = Order(
            user_id=current_user.id,
            preview_id=preview.preview_id,
            status="PLACED",
            restaurants_snapshot=preview.restaurants_snapshot,
            subtotal=subtotal,
            delivery_fee=delivery_fee,
            grand_total=grand_total,
        )
        db.add(order)
        db.flush()

        for snap in snapshot_items:
            unit_price = Decimal(str(snap["unit_price"])).quantize(TWO_PLACES)
            qty = int(snap["quantity"])
            line_total = (unit_price * qty).quantize(TWO_PLACES)
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=snap["dish_id"],
                    restaurant_id=snap["restaurant_id"],
                    dish_name=snap["dish_name"],
                    restaurant_name=snap["restaurant_name"],
                    quantity=qty,
                    unit_price=unit_price,
                    line_total=line_total,
                )
            )

        db.add(
            OrderStatusHistory(
                order_id=order.id,
                previous_status=None,
                new_status="PLACED",
                note="Order placed successfully after explicit confirmation",
            )
        )

        # Atomically mark preview consumed and clear only this user's cart
        preview.status = "consumed"
        db.query(CartItem).filter(CartItem.cart_id == cart.id).delete(
            synchronize_session=False
        )
        cart.updated_at = func.now()

        db.commit()
        db.refresh(order)
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to place order",
        )

    return _build_order_response(
        order,
        db,
        message="Order placed successfully",
    )


@router.get("", response_model=list[OrderSummaryResponse])
def list_orders(
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    orders = (
        db.query(Order)
        .filter(Order.user_id == current_user.id)
        .order_by(Order.created_at.desc())
        .all()
    )

    if not orders:
        return []

    order_ids = [o.id for o in orders]
    counts = dict(
        db.query(OrderItem.order_id, func.coalesce(func.sum(OrderItem.quantity), 0))
        .filter(OrderItem.order_id.in_(order_ids))
        .group_by(OrderItem.order_id)
        .all()
    )

    return [
        OrderSummaryResponse(
            order_id=o.id,
            status=o.status,
            subtotal=Decimal(o.subtotal).quantize(TWO_PLACES),
            delivery_fee=Decimal(o.delivery_fee).quantize(TWO_PLACES),
            grand_total=Decimal(o.grand_total).quantize(TWO_PLACES),
            item_count=int(counts.get(o.id, 0)),
            created_at=o.created_at,
            updated_at=o.updated_at,
            cancelled_at=o.cancelled_at,
        )
        for o in orders
    ]


@router.get("/{order_id}", response_model=OrderResponse)
def get_order_details(
    order_id: UUID,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = _get_owned_order(order_id, current_user.id, db)
    return _build_order_response(order, db)


@router.get("/{order_id}/track", response_model=OrderTrackingResponse)
def track_order(
    order_id: UUID,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = _get_owned_order(order_id, current_user.id, db)
    history = (
        db.query(OrderStatusHistory)
        .filter(OrderStatusHistory.order_id == order.id)
        .order_by(OrderStatusHistory.changed_at.asc())
        .all()
    )
    return OrderTrackingResponse(
        order_id=order.id,
        status=order.status,
        updated_at=order.updated_at,
        history=[
            OrderStatusHistoryResponse.model_validate(entry)
            for entry in history
        ],
    )


@router.get("/{order_id}/track/stream")
async def stream_order_tracking(
    order_id: UUID,
    max_events: int | None = Query(default=None, ge=1, le=60),
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Verify ownership before opening the SSE stream
    _get_owned_order(order_id, current_user.id, db)
    owner_id = current_user.id

    async def event_generator():
        last_status: str | None = None
        started = asyncio.get_running_loop().time()
        emitted = 0

        while True:
            poll_db = SessionLocal()
            try:
                order = (
                    poll_db.query(Order)
                    .filter(Order.id == order_id, Order.user_id == owner_id)
                    .first()
                )
                if order is None:
                    break

                current_status = order.status
                updated_at_iso = order.updated_at.isoformat()
            finally:
                poll_db.close()

            if current_status != last_status:
                payload = json.dumps(
                    {
                        "order_id": str(order_id),
                        "status": current_status,
                        "updated_at": updated_at_iso,
                    }
                )
                yield f"event: status\ndata: {payload}\n\n"
                last_status = current_status
                emitted += 1

                if current_status in TERMINAL_STATUSES:
                    break

                if max_events is not None and emitted >= max_events:
                    break

            elapsed = asyncio.get_running_loop().time() - started
            if elapsed >= SSE_MAX_DURATION_SECONDS:
                break

            await asyncio.sleep(SSE_POLL_INTERVAL_SECONDS)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )


@router.post("/{order_id}/cancel", response_model=OrderResponse)
def cancel_order(
    order_id: UUID,
    payload: CancelOrderRequest | None = None,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    reason = payload.reason if payload is not None else None

    try:
        order = _get_owned_order(
            order_id, current_user.id, db, for_update=True
        )

        if order.status == "CANCELLED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Order is already cancelled",
            )

        if order.status not in CANCELLABLE_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Order cannot be cancelled once it is {order.status}",
            )

        previous_status = order.status
        now = datetime.now(timezone.utc)
        order.status = "CANCELLED"
        order.cancelled_at = now
        order.cancellation_reason = reason
        order.updated_at = now

        db.add(
            OrderStatusHistory(
                order_id=order.id,
                previous_status=previous_status,
                new_status="CANCELLED",
                note=reason or "Order cancelled by user",
            )
        )

        db.commit()
        db.refresh(order)
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to cancel order",
        )

    return _build_order_response(
        order,
        db,
        message="Order cancelled successfully",
    )
