from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class OrderPreviewRestaurant(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float | None
    is_open: bool


class OrderPreviewItem(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class OrderPreviewResponse(BaseModel):
    preview_id: str
    status: str
    created_at: datetime
    expires_at: datetime
    restaurants: list[OrderPreviewRestaurant]
    items: list[OrderPreviewItem]
    subtotal: Decimal
    delivery_fee: Decimal
    grand_total: Decimal
    user_budget: Decimal
    budget_exceeded: bool
    requires_explicit_confirmation: bool
    high_value_confirmation_required: bool
    confirmation_message: str


class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preview_id: str = Field(min_length=1, max_length=64)
    confirm: bool
    high_value_confirmed: bool = False


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dish_id: str
    restaurant_id: str
    dish_name: str
    restaurant_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class OrderStatusHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    previous_status: str | None
    new_status: str
    note: str | None
    changed_at: datetime


class OrderResponse(BaseModel):
    order_id: UUID
    status: str
    items: list[OrderItemResponse]
    restaurants: list[OrderPreviewRestaurant]
    subtotal: Decimal
    delivery_fee: Decimal
    grand_total: Decimal
    created_at: datetime
    updated_at: datetime
    cancelled_at: datetime | None = None
    cancellation_reason: str | None = None
    message: str | None = None


class OrderSummaryResponse(BaseModel):
    order_id: UUID
    status: str
    subtotal: Decimal
    delivery_fee: Decimal
    grand_total: Decimal
    item_count: int
    created_at: datetime
    updated_at: datetime
    cancelled_at: datetime | None = None


class OrderTrackingResponse(BaseModel):
    order_id: UUID
    status: str
    updated_at: datetime
    history: list[OrderStatusHistoryResponse]


class CancelOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)
