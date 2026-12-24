import uuid
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Uuid,
    func,
)

from app.database import Base


class Order(Base):
    __tablename__ = "orders"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)

    user_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    preview_id = Column(
        String(64),
        ForeignKey("order_previews.preview_id"),
        unique=True,
        nullable=False,
        index=True,
    )

    status = Column(String(25), nullable=False, default="PLACED")

    restaurants_snapshot = Column(JSON, nullable=False)

    subtotal = Column(Numeric(10, 2), nullable=False)
    delivery_fee = Column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    grand_total = Column(Numeric(10, 2), nullable=False)

    cancellation_reason = Column(String(500), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')",
            name="check_valid_order_status",
        ),
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)

    order_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    dish_id = Column(
        String(10),
        ForeignKey("dishes.id"),
        nullable=False,
    )

    restaurant_id = Column(
        String(10),
        ForeignKey("restaurants.id"),
        nullable=False,
    )

    # Immutable snapshots captured from the confirmed preview
    dish_name = Column(String(255), nullable=False)
    restaurant_name = Column(String(255), nullable=False)

    quantity = Column(Integer, nullable=False)
    unit_price = Column(Numeric(10, 2), nullable=False)
    line_total = Column(Numeric(10, 2), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="check_order_item_positive_quantity",
        ),
    )


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)

    order_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    previous_status = Column(String(25), nullable=True)
    new_status = Column(String(25), nullable=False)
    note = Column(String(500), nullable=True)

    changed_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
