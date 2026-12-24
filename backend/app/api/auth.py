
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import UserProfile
from app.services.auth import get_current_user


router = APIRouter(
    prefix="/api",
    tags=["Authentication"]
)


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
