from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import Order, OrderStatusHistory


VALID_NEXT_STATUS: dict[str, str] = {
    "PLACED": "ACCEPTED",
    "ACCEPTED": "PREPARING",
    "PREPARING": "OUT_FOR_DELIVERY",
    "OUT_FOR_DELIVERY": "DELIVERED",
}

TERMINAL_STATUSES: set[str] = {"DELIVERED", "CANCELLED"}
CANCELLABLE_STATUSES: set[str] = {"PLACED", "ACCEPTED", "PREPARING"}


def advance_order_status(
    db: Session,
    order_id: UUID,
    target_status: str | None = None,
    note: str | None = None,
) -> Order:
    """Advance an order to its next valid lifecycle status inside a transaction."""
    order = (
        db.query(Order)
        .filter(Order.id == order_id)
        .with_for_update()
        .first()
    )

    if order is None:
        raise ValueError("Order not found")

    if order.status in TERMINAL_STATUSES:
        raise ValueError(
            f"Cannot transition order from terminal status '{order.status}'"
        )

    expected_next = VALID_NEXT_STATUS.get(order.status)
    if expected_next is None:
        raise ValueError(f"No valid transition from status '{order.status}'")

    if target_status is not None and target_status != expected_next:
        raise ValueError(
            f"Invalid status transition: '{order.status}' -> '{target_status}'. "
            f"Expected '{expected_next}'."
        )

    previous_status = order.status
    order.status = expected_next
    order.updated_at = func.now()

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            previous_status=previous_status,
            new_status=expected_next,
            note=note or f"Status updated from {previous_status} to {expected_next}",
        )
    )

    try:
        db.commit()
        db.refresh(order)
    except Exception:
        db.rollback()
        raise

    return order
