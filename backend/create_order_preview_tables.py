from app.database import engine
from app.models import OrderPreview


def create_order_preview_tables() -> None:
    OrderPreview.__table__.create(bind=engine, checkfirst=True)
    print("Order preview table ensured successfully!")
    print("- order_previews")


if __name__ == "__main__":
    create_order_preview_tables()
