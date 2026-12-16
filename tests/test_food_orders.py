import unittest
from decimal import Decimal
from unittest.mock import patch

import app as app_module
import food as food_module


class FakeCursor:
    def __init__(self):
        self.query = ""

    def execute(self, query, params=None):
        self.query = query

    def fetchall(self):
        return []

    def close(self):
        pass


class FakeConnection:
    def close(self):
        pass


def order(order_id, payment_status, bill_status, status):
    return {
        "order_id": order_id,
        "bill_id": order_id,
        "bill_status": bill_status,
        "payment_status": payment_status,
        "hotel_id": 9,
        "gst_rate": Decimal("0"),
        "cgst": Decimal("0"),
        "sgst": Decimal("0"),
        "igst": Decimal("0"),
        "hotel_name": "Test Hotel",
        "hotel_gstin": "GSTIN",
        "hotel_address": "Main Road",
        "status": status,
        "status_label": status,
        "table_number": 2,
        "customer_name": f"Guest {order_id}",
        "customer_initial": "G",
        "customer_phone": "9876543210",
        "customer_address": "—",
        "items": [],
        "total": Decimal("100.00"),
        "created_at": "16 Dec 2026",
        "bill_total": Decimal("100.00"),
        "bill_taxable": Decimal("100.00"),
        "bill_cgst": Decimal("0"),
        "bill_sgst": Decimal("0"),
        "bill_igst": Decimal("0"),
        "bill_items": [],
    }


class FoodOrdersTest(unittest.TestCase):
    def setUp(self):
        self.app = app_module.app
        self.app.config.update(TESTING=True, SECRET_KEY="test")
        self.client = self.app.test_client()
        with self.client.session_transaction() as state:
            state["userid"] = "owner@example.test"
            state["role"] = "owner"

    def test_orders_tab_shows_paid_and_unpaid_orders_by_default(self):
        cursor = FakeCursor()
        orders = [
            order(41, "unpaid", "open", "pending"),
            order(42, "paid", "closed", "delivered"),
        ]
        with (
            patch.object(food_module, "get_db", return_value=(FakeConnection(), cursor)),
            patch.object(food_module, "track_orders", return_value=orders),
        ):
            response = self.client.get("/owner/food-orders#orders")

        page = response.data.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn("Guest 41", page)
        self.assertIn("Guest 42", page)
        self.assertIn("दाखवलेले ऑर्डर: 2", page)


if __name__ == "__main__":
    unittest.main()
