from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Cart, CartItem, Dish, Restaurant, UserProfile
from app.schemas.cart import (
    AddCartItemRequest,
    CartItemResponse,
    CartResponse,
    UpdateCartItemRequest,
)
from app.services.auth import get_current_user


router = APIRouter(
    prefix="/api/cart",
    tags=["Cart"],
)

TWO_PLACES = Decimal("0.01")


def _get_user_profile(current_user, db: Session) -> UserProfile:
    profile = (
        db.query(UserProfile)
        .filter(UserProfile.user_id == current_user.id)
        .first()
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User profile not found",
        )
    return profile


def _build_cart_response(
    cart: Cart | None,
    profile: UserProfile,
    db: Session,
) -> CartResponse:
    budget = Decimal(profile.budget).quantize(TWO_PLACES)

    if cart is None:
        return CartResponse(
            cart_id=None,
            items=[],
            subtotal=Decimal("0.00"),
            budget=budget,
            budget_exceeded=False,
        )

    rows = (
        db.query(CartItem, Dish, Restaurant)
        .join(Dish, CartItem.dish_id == Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(CartItem.cart_id == cart.id)
        .order_by(Dish.name.asc())
        .all()
    )

    items: list[CartItemResponse] = []
    subtotal = Decimal("0.00")

    for cart_item, dish, restaurant in rows:
        unit_price = Decimal(cart_item.unit_price).quantize(TWO_PLACES)
        line_total = (unit_price * cart_item.quantity).quantize(TWO_PLACES)
        subtotal += line_total

        items.append(
            CartItemResponse(
                id=cart_item.id,
                dish_id=cart_item.dish_id,
                dish_name=dish.name,
                restaurant_name=restaurant.name,
                quantity=cart_item.quantity,
                unit_price=unit_price,
                line_total=line_total,
            )
        )

    subtotal = subtotal.quantize(TWO_PLACES)

    return CartResponse(
        cart_id=cart.id,
        items=items,
        subtotal=subtotal,
        budget=budget,
        budget_exceeded=subtotal > budget,
    )


def _validate_dish_for_user(
    dish: Dish,
    restaurant: Restaurant,
    profile: UserProfile,
) -> None:
    if restaurant.city.lower() != profile.city.lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dish belongs to a restaurant outside your selected city",
        )

    if not restaurant.is_open:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot add items from a closed restaurant",
        )

    if profile.diet == "veg" and dish.veg_type != "veg":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dish violates your vegetarian dietary restriction",
        )

    if profile.diet == "jain" and (
        dish.veg_type != "veg" or not dish.jain_friendly
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dish violates your Jain dietary restriction",
        )

    if profile.diet == "eggetarian" and dish.veg_type not in ("veg", "egg"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dish violates your eggetarian dietary restriction",
        )

    dish_allergens = {a.lower() for a in (dish.allergens or [])}
    user_allergens = {a.lower() for a in (profile.allergens or [])}
    matched_allergens = sorted(dish_allergens & user_allergens)
    if matched_allergens:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Dish contains restricted allergen(s): {', '.join(matched_allergens)}",
        )


@router.post("/items", response_model=CartResponse)
def add_cart_item(
    payload: AddCartItemRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_user_profile(current_user, db)

    dish = db.query(Dish).filter(Dish.id == payload.dish_id).first()
    if dish is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dish not found",
        )

    restaurant = (
        db.query(Restaurant)
        .filter(Restaurant.id == dish.restaurant_id)
        .first()
    )
    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Restaurant not found for this dish",
        )

    _validate_dish_for_user(dish, restaurant, profile)

    try:
        cart = db.query(Cart).filter(Cart.user_id == current_user.id).first()
        if cart is None:
            cart = Cart(user_id=current_user.id)
            db.add(cart)
            db.flush()

        existing_item = (
            db.query(CartItem)
            .filter(
                CartItem.cart_id == cart.id,
                CartItem.dish_id == dish.id,
            )
            .first()
        )

        if existing_item is not None:
            existing_item.quantity += payload.quantity
        else:
            db.add(
                CartItem(
                    cart_id=cart.id,
                    dish_id=dish.id,
                    quantity=payload.quantity,
                    unit_price=Decimal(dish.price).quantize(TWO_PLACES),
                )
            )

        cart.updated_at = func.now()
        db.commit()
        db.refresh(cart)
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update cart",
        )

    return _build_cart_response(cart, profile, db)


@router.get("", response_model=CartResponse)
def get_cart(
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_user_profile(current_user, db)
    cart = db.query(Cart).filter(Cart.user_id == current_user.id).first()
    return _build_cart_response(cart, profile, db)


@router.patch("/items/{dish_id}", response_model=CartResponse)
def update_cart_item_quantity(
    dish_id: str,
    payload: UpdateCartItemRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_user_profile(current_user, db)
    cart = db.query(Cart).filter(Cart.user_id == current_user.id).first()

    if cart is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dish not found in your cart",
        )

    item = (
        db.query(CartItem)
        .filter(
            CartItem.cart_id == cart.id,
            CartItem.dish_id == dish_id,
        )
        .first()
    )

    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dish not found in your cart",
        )

    try:
        item.quantity = payload.quantity
        cart.updated_at = func.now()
        db.commit()
        db.refresh(cart)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update cart item quantity",
        )

    return _build_cart_response(cart, profile, db)


@router.delete("/items/{dish_id}", response_model=CartResponse)
def remove_cart_item(
    dish_id: str,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_user_profile(current_user, db)
    cart = db.query(Cart).filter(Cart.user_id == current_user.id).first()

    if cart is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dish not found in your cart",
        )

    item = (
        db.query(CartItem)
        .filter(
            CartItem.cart_id == cart.id,
            CartItem.dish_id == dish_id,
        )
        .first()
    )

    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dish not found in your cart",
        )

    try:
        db.delete(item)
        cart.updated_at = func.now()
        db.commit()
        db.refresh(cart)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to remove cart item",
        )

    return _build_cart_response(cart, profile, db)


@router.delete("", response_model=CartResponse)
def clear_cart(
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_user_profile(current_user, db)
    cart = db.query(Cart).filter(Cart.user_id == current_user.id).first()

    if cart is not None:
        try:
            db.query(CartItem).filter(CartItem.cart_id == cart.id).delete(
                synchronize_session=False
            )
            cart.updated_at = func.now()
            db.commit()
            db.refresh(cart)
        except Exception:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to clear cart",
            )

    return _build_cart_response(cart, profile, db)
