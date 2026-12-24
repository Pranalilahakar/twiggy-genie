from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AddCartItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(min_length=1, max_length=10)
    quantity: int = Field(ge=1)


class UpdateCartItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=1)


class CartItemResponse(BaseModel):
    id: UUID
    dish_id: str
    dish_name: str
    restaurant_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class CartResponse(BaseModel):
    cart_id: UUID | None
    items: list[CartItemResponse]
    subtotal: Decimal
    budget: Decimal
    budget_exceeded: bool
