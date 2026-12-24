from app.database import engine
from app.models import Order, OrderItem, OrderStatusHistory


def create_order_tables() -> None:
    Order.__table__.create(bind=engine, checkfirst=True)
    OrderItem.__table__.create(bind=engine, checkfirst=True)
    OrderStatusHistory.__table__.create(bind=engine, checkfirst=True)
    print("Order tables ensured successfully!")
    print("- orders")
    print("- order_items")
    print("- order_status_history")


if __name__ == "__main__":
    create_order_tables()
