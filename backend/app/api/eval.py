
import hashlib
import secrets

from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Restaurant, User, UserProfile


router = APIRouter(
    prefix="/api/eval",
    tags=["Evaluation"]
)


# Request format
class EvalTokenRequest(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]

    allergens: list[str] = Field(default_factory=list)

    city: str = Field(min_length=2, max_length=100)

    budget: Decimal = Field(gt=0)


# Response format
class EvalTokenResponse(BaseModel):
    token: str


@router.post(
    "/token",
    response_model=EvalTokenResponse
)
def create_eval_token(
    request: EvalTokenRequest,
    db: Session = Depends(get_db)
):
    # Validate the requested city before creating any user.
    requested_city = request.city.strip()
    restaurant = db.query(Restaurant).filter(
        Restaurant.city.ilike(requested_city)
    ).first()

    if restaurant is None:
        raise HTTPException(
            status_code=422,
            detail="This city is not currently supported.",
        )

    # Use the canonical city spelling from the restaurant dataset.
    selected_city = restaurant.city

    # Generate a secure random token
    token = secrets.token_urlsafe(32)

    # Store only the SHA-256 hash of the token
    token_hash = hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()

    # Create a new user
    new_user = User(
        token_hash=token_hash
    )

    try:
        db.add(new_user)
        db.flush()

        # Create the user's food preference profile
        new_profile = UserProfile(
            user_id=new_user.id,
            diet=request.diet,
            allergens=request.allergens,
            city=selected_city,
            budget=request.budget
        )

        db.add(new_profile)
        db.commit()

        # Return the original token only once
        return {
            "token": token
        }

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Could not create user token. Please try again."
        )

    except Exception:
        db.rollback()
        raise
