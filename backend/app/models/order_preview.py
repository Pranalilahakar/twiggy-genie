import uuid
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    JSON,
    Numeric,
    String,
    Uuid,
    func,
)

from app.database import Base


class OrderPreview(Base):
    __tablename__ = "order_previews"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Cryptographically secure unique confirmation token
    preview_id = Column(String(64), unique=True, nullable=False, index=True)

    user_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    cart_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("carts.id", ondelete="SET NULL"),
        nullable=True,
    )

    status = Column(String(20), nullable=False, default="pending")

    # Exact immutable snapshot of what the user reviewed
    items_snapshot = Column(JSON, nullable=False)
    restaurants_snapshot = Column(JSON, nullable=False)

    subtotal = Column(Numeric(10, 2), nullable=False)
    delivery_fee = Column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    grand_total = Column(Numeric(10, 2), nullable=False)
    user_budget = Column(Numeric(10, 2), nullable=False)
    budget_exceeded = Column(Boolean, nullable=False)

    requires_explicit_confirmation = Column(
        Boolean, nullable=False, default=True
    )
    high_value_confirmation_required = Column(
        Boolean, nullable=False, default=False
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    expires_at = Column(DateTime(timezone=True), nullable=False)
