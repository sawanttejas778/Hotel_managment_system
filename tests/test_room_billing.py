import unittest
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch

import app as app_module
import billing as billing_module
import mysql.connector


class FakeCursor:
    def __init__(self, fail_room_query=False):
        self.query = ""
        self.params = None
        self.executed = []
        self.fail_room_query = fail_room_query

    def execute(self, query, params=None):
        self.query = query
        self.params = params
        self.executed.append((query, params))
        if self.fail_room_query and "FROM room_bookings b" in query:
            raise mysql.connector.Error("Unknown column payment_status")

    def fetchall(self):
        if "SELECT hotel_id, hotel_name, gst_rate" in self.query:
            return [{"hotel_id": 9, "hotel_name": "Test Hotel", "gst_rate": Decimal("12.00")}]
        if "FROM room_bookings b" in self.query:
            return [self.booking()]
        return []

    def fetchone(self):
        if "FROM room_bookings b" in self.query:
            return self.booking()
        return None

    @staticmethod
    def booking():
        return {
            "booking_id": 12,
            "hotel_id": 9,
            "customer_name": "Test Guest",
            "customer_phone": "9876543210",
            "check_in_date": date(2026, 12, 1),
            "check_out_date": date(2026, 12, 3),
            "total_amount": Decimal("200.00"),
            "payment_status": "unpaid",
            "created_at": datetime(2026, 11, 20, 10, 0),
            "room_number": "101",
            "room_type": "standard",
            "price_per_night": Decimal("100.00"),
            "hotel_name": "Test Hotel",
            "hotel_gstin": "GSTIN",
            "gst_rate": Decimal("12.00"),
            "hotel_address": "Main Road",
            "hotel_city": "Pune",
            "hotel_state": "Maharashtra",
        }

    def close(self):
        pass


class FakeConnection:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class RoomBillingTest(unittest.TestCase):
    def setUp(self):
        self.app = app_module.app
        self.app.config.update(TESTING=True, SECRET_KEY="test")
        self.client = self.app.test_client()
        with self.client.session_transaction() as state:
            state["userid"] = "owner@example.test"
            state["role"] = "owner"

    def test_owner_billing_lists_unpaid_room_booking(self):
        cursor = FakeCursor()
        conn = FakeConnection()
        with patch.object(billing_module, "get_db", return_value=(conn, cursor)):
            response = self.client.get("/owner/billing")

        self.assertEqual(response.status_code, 200)
        self.assertIn("रूम बिल #12".encode(), response.data)
        self.assertIn("रूम 101".encode(), response.data)
        self.assertIn("₹200.00".encode(), response.data)
        self.assertTrue(conn.closed)

    def test_customer_print_bill_includes_stay_and_tax_details(self):
        cursor = FakeCursor()
        conn = FakeConnection()
        with patch.object(billing_module, "get_db", return_value=(conn, cursor)):
            response = self.client.get("/owner/billing/room/12/print")

        self.assertEqual(response.status_code, 200)
        page = response.data.decode()
        self.assertIn("रूम बिल", page)
        self.assertIn("Test Guest", page)
        self.assertIn("करपात्र", page)
        self.assertIn("window.print()", page)

    def test_room_bill_payment_status_is_saved(self):
        cursor = FakeCursor()
        conn = FakeConnection()
        with patch.object(billing_module, "get_db", return_value=(conn, cursor)):
            response = self.client.post(
                "/owner/billing/room/12/payment",
                data={"payment_status": "paid"},
            )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(any(
            "UPDATE room_bookings SET payment_status" in query
            and params == ("paid", 12)
            for query, params in cursor.executed
        ))
        self.assertEqual(conn.commits, 1)

    def test_food_bills_remain_visible_when_room_schema_is_not_migrated(self):
        cursor = FakeCursor(fail_room_query=True)
        conn = FakeConnection()
        food_bill = {
            "bill_id": 17,
            "order_id": 17,
            "hotel_id": 9,
            "hotel_name": "Test Hotel",
            "hotel_gstin": "GSTIN",
            "table_number": 4,
            "customer_name": "Food Guest",
            "customer_phone": "9876543210",
            "bill_status": "open",
            "payment_status": "unpaid",
            "gst_rate": Decimal("0"),
            "bill_total": Decimal("150.00"),
            "bill_taxable": Decimal("150.00"),
            "bill_cgst": Decimal("0"),
            "bill_sgst": Decimal("0"),
            "bill_igst": Decimal("0"),
            "bill_items": [],
            "created_at": datetime(2026, 12, 1),
        }
        with (
            patch.object(billing_module, "get_db", return_value=(conn, cursor)),
            patch("food.track_orders", return_value=[food_bill]),
        ):
            response = self.client.get("/owner/billing")

        page = response.data.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn("बिल #17", page)
        self.assertIn("रूम बिले लोड झाली नाहीत", page)


if __name__ == "__main__":
    unittest.main()
