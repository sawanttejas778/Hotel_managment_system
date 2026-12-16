import unittest
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import app as app_module
import rooms as rooms_module


class FakeCursor:
    def __init__(self, room_status="available", active_booking=False):
        self.room_status = room_status
        self.active_booking = active_booking
        self.executed = []
        self.query = ""

    def execute(self, query, params=None):
        self.query = query
        self.executed.append((query, params))

    def fetchone(self):
        if "SELECT r.hotel_id, r.price_per_night, r.status" in self.query:
            return {
                "hotel_id": 9,
                "price_per_night": Decimal("100.00"),
                "status": self.room_status,
            }
        if "SELECT booking_id FROM room_bookings" in self.query:
            return {"booking_id": 5} if self.active_booking else None
        return None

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


class RoomRoutesTest(unittest.TestCase):
    def setUp(self):
        self.app = app_module.app
        self.app.config.update(TESTING=True, SECRET_KEY="test")
        self.client = self.app.test_client()
        with self.client.session_transaction() as state:
            state["userid"] = "owner@example.test"
            state["role"] = "owner"

    def booking_data(self):
        check_in = date.today()
        return {
            "room_id": "2",
            "customer_name": "Test Guest",
            "customer_phone": "9876543210",
            "id_type": "aadhar",
            "id_number": "123456789012",
            "check_in_date": check_in.isoformat(),
            "check_out_date": (check_in + timedelta(days=2)).isoformat(),
        }

    def test_booking_saves_total_and_marks_room_occupied(self):
        cursor = FakeCursor()
        conn = FakeConnection()
        with patch.object(rooms_module, "get_db", return_value=(conn, cursor)):
            response = self.client.post("/owner/rooms/book", data=self.booking_data())

        inserts = [
            params for query, params in cursor.executed
            if "INSERT INTO room_bookings" in query
        ]
        self.assertEqual(response.status_code, 302)
        self.assertEqual(inserts[0][9], Decimal("200.00"))
        self.assertTrue(any("SET status = 'occupied'" in query for query, _ in cursor.executed))
        self.assertEqual(conn.commits, 1)
        self.assertTrue(conn.closed)

    def test_room_with_existing_active_booking_cannot_be_booked_again(self):
        cursor = FakeCursor(room_status="available", active_booking=True)
        conn = FakeConnection()
        with patch.object(rooms_module, "get_db", return_value=(conn, cursor)):
            response = self.client.post("/owner/rooms/book", data=self.booking_data())

        self.assertEqual(response.status_code, 302)
        self.assertFalse(any("INSERT INTO room_bookings" in query for query, _ in cursor.executed))
        self.assertEqual(conn.commits, 0)
        self.assertEqual(conn.rollbacks, 1)

    def test_status_endpoint_rejects_non_integer_room_ids(self):
        with patch.object(rooms_module, "get_db", side_effect=AssertionError("database should not be used")):
            response = self.client.post(
                "/owner/rooms/status",
                json={"room_id": True, "status": ["available"]},
            )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.get_json()["success"])


if __name__ == "__main__":
    unittest.main()
