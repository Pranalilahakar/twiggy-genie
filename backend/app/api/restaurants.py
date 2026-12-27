
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, exists, cast
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Restaurant, Dish, UserProfile
from app.services.auth import get_current_user
from app.schemas.restaurant import RestaurantSearchResult


router = APIRouter(
    prefix="/api/restaurants",
    tags=["Restaurants"]
)


@router.get("/search", response_model=list[RestaurantSearchResult])
def search_restaurants(
    cuisine: str | None = None,
    dish_name: str | None = None,
    veg_only: bool = False,
    min_rating: float = Query(default=0, ge=0, le=5),
    max_dish_price: float | None = Query(default=None, gt=0),
    open_only: bool = True,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Load the authenticated user's profile
    profile = db.query(UserProfile).filter(
        UserProfile.user_id == current_user.id
    ).first()

    if profile is None:
        return []

    # Start with dishes that satisfy the user's diet
    dish_conditions = []

    if profile.diet == "veg":
        dish_conditions.append(Dish.veg_type == "veg")

    elif profile.diet == "jain":
        dish_conditions.append(Dish.veg_type == "veg")
        dish_conditions.append(Dish.jain_friendly.is_(True))

    elif profile.diet == "eggetarian":
        dish_conditions.append(Dish.veg_type.in_(["veg", "egg"]))

    # A veg-only request is stricter than the saved profile
    if veg_only:
        dish_conditions.append(Dish.veg_type == "veg")

    # Apply the user's saved allergy restrictions
    for allergen in profile.allergens:
        dish_conditions.append(
        ~cast(Dish.allergens, JSONB).contains([allergen])
    )

    # Apply the requested dish-name filter
    if dish_name:
        dish_conditions.append(
        Dish.name.ilike(f"%{dish_name.strip()}%")
    )

    # Apply the maximum price to individual dishes
    if max_dish_price is not None:
        dish_conditions.append(Dish.price <= max_dish_price)

    # Find restaurants with at least one eligible dish
    eligible_dish = select(Dish.id).where(
        Dish.restaurant_id == Restaurant.id,
        *dish_conditions
    )

    query = db.query(Restaurant).filter(
        Restaurant.city.ilike(profile.city),
        exists(eligible_dish)
    )

    # Optional cuisine filter
    if cuisine:
        query = query.filter(
            Restaurant.cuisine.ilike(f"%{cuisine.strip()}%")
        )

    # Optional minimum rating
    query = query.filter(Restaurant.rating >= min_rating)

    # Exclude closed restaurants when requested
    if open_only:
        query = query.filter(Restaurant.is_open.is_(True))

    restaurants = query.order_by(
        Restaurant.rating.desc()
    ).all()

    return restaurants
