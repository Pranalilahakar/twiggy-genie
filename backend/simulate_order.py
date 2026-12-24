import argparse
from uuid import UUID

from app.database import SessionLocal
from app.services.order_service import advance_order_status


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Development-only Twiggy Genie order status simulator"
    )
    parser.add_argument("--order-id", required=True, help="Order UUID")
    parser.add_argument(
        "--to",
        dest="target_status",
        default=None,
        choices=["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"],
        help="Optional explicit next status to validate",
    )
    parser.add_argument(
        "--note",
        default=None,
        help="Optional note to record in order status history",
    )
    args = parser.parse_args()

    order_uuid = UUID(args.order_id)
    db = SessionLocal()
    try:
        order = advance_order_status(
            db,
            order_id=order_uuid,
            target_status=args.target_status,
            note=args.note,
        )
        print(f"Order {order.id} transitioned to {order.status}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
