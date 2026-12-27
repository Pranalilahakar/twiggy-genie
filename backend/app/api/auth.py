
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from app.database import get_db
from app.models import Restaurant, UserProfile
from app.services.auth import get_current_user


router = APIRouter(
    prefix="/api",
    tags=["Authentication"]
)


class CityUpdateRequest(BaseModel):
    city: str = Field(min_length=1, max_length=100)


@router.patch("/me")
def update_my_city(
    payload: CityUpdateRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    requested_city = payload.city.strip()

    if not requested_city:
        raise HTTPException(status_code=422, detail="City cannot be empty")

    restaurant = db.query(Restaurant).filter(
        Restaurant.city.ilike(requested_city)
    ).first()

    if restaurant is None:
        raise HTTPException(
            status_code=422,
            detail="This city is not currently supported."
        )

    profile = db.query(UserProfile).filter(
        UserProfile.user_id == current_user.id
    ).first()

    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="User profile not found"
        )

    profile.city = restaurant.city
    db.commit()
    db.refresh(profile)

    return {
        "user_id": str(current_user.id),
        "diet": profile.diet,
        "allergens": profile.allergens,
        "city": profile.city,
        "budget": float(profile.budget),
    }


@router.get("/me")
def get_my_profile(
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Find only this user's profile
    profile = db.query(UserProfile).filter(
        UserProfile.user_id == current_user.id
    ).first()

    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="User profile not found"
        )

    return {
        "user_id": str(current_user.id),
        "diet": profile.diet,
        "allergens": profile.allergens,
        "city": profile.city,
        "budget": float(profile.budget)
    }
