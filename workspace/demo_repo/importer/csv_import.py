import csv
import io
from datetime import date


def parse_date(value: str) -> date | None:
    return date.fromisoformat(value.strip())


def import_orders(text: str) -> list[dict]:
    """Read orders from CSV text with columns id, amount, order_date."""
    orders = []
    for row in csv.DictReader(io.StringIO(text)):
        orders.append(
            {
                "id": int(row["id"]),
                "amount": float(row["amount"]),
                "order_date": parse_date(row["order_date"]),
            }
        )
    return orders
