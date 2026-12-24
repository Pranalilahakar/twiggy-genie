
from pydantic import BaseModel, ConfigDict


class RestaurantSearchResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    city: str
    cuisine: str
    description: str | None
    rating: float | None
    open_hours: str | None
    is_open: bool
    price_band: int | None
