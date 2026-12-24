from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import cast
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Dish, Restaurant, UserProfile
from app.schemas.dish import DishMenuResponse
from app.services.auth import get_current_user


router = APIRouter(
    prefix="/api/restaurants",
    tags=["Menu"]
)


@router.get("/{restaurant_id}/menu", response_model=list[DishMenuResponse])
def get_restaurant_menu(
    restaurant_id: str,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Load the authenticated user's profile
    profile = db.query(UserProfile).filter(
        UserProfile.user_id == current_user.id
    ).first()

    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User profile not found"
        )

    # Validate that the restaurant exists in the user's selected city
    restaurant = db.query(Restaurant).filter(
        Restaurant.id == restaurant_id,
        Restaurant.city.ilike(profile.city)
    ).first()

    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Restaurant not found in your selected city"
        )

    # Fetch dishes belonging only to this restaurant
    query = db.query(Dish).filter(
        Dish.restaurant_id == restaurant_id
    )

    # Apply dietary restrictions
    if profile.diet == "veg":
        query = query.filter(Dish.veg_type == "veg")

    elif profile.diet == "jain":
        query = query.filter(
            Dish.veg_type == "veg",
            Dish.jain_friendly.is_(True)
        )

    elif profile.diet == "eggetarian":
        query = query.filter(Dish.veg_type.in_(["veg", "egg"]))

    # Exclude dishes containing any allergen from the user's profile
    for allergen in (profile.allergens or []):
        query = query.filter(
            ~cast(Dish.allergens, JSONB).contains([allergen])
        )

    dishes = query.order_by(
        Dish.rating.desc().nulls_last(),
        Dish.name.asc()
    ).all()

    return dishes
