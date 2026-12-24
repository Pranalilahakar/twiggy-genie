from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class DishMenuResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int | None
    allergens: list[str]
    price: Decimal
    prep_minutes: int
    rating: float | None
