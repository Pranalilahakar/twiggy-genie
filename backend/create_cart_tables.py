from app.database import engine
from app.models import Cart, CartItem


def create_cart_tables() -> None:
    Cart.__table__.create(bind=engine, checkfirst=True)
    CartItem.__table__.create(bind=engine, checkfirst=True)
    print("Cart tables ensured successfully!")
    print("- carts")
    print("- cart_items")


if __name__ == "__main__":
    create_cart_tables()
