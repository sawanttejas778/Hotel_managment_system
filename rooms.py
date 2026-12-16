import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation

import mysql.connector
from flask import flash, jsonify, redirect, render_template, request, session, url_for

from connection import get_db


logger = logging.getLogger(__name__)
_ROOM_TYPES = {"standard", "deluxe", "suite", "other"}
_ID_TYPES = {"aadhar", "pan", "driving_license"}
_ID_TYPE_LABELS = {
    "aadhar": "आधार कार्ड",
    "pan": "पॅन कार्ड",
    "driving_license": "ड्रायव्हिंग लायसन्स",
}


def _owner_id():
    if str(session.get("role") or "").lower() not in {"owner", "admin"}:
        return None
    return session.get("userid")


def _to_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
        return int(value)
    return None


def _format_date(value):
    return value.strftime("%d %b %Y") if hasattr(value, "strftime") else value


def _redirect(tab="rooms"):
    return redirect(url_for("owner_rooms", tab=tab))


def _close_resources(cursor, conn):
    try:
        if cursor:
            cursor.close()
    finally:
        if conn:
            conn.close()


def owner_rooms_page():
    owner_id = _owner_id()
    if owner_id is None:
        return redirect(url_for("signin"))

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            "SELECT hotel_id, hotel_name FROM hotels WHERE userid = %s ORDER BY hotel_name",
            (owner_id,),
        )
        hotels = cursor.fetchall()

        cursor.execute(
            """
            SELECT COUNT(*) AS total_rooms,
                   SUM(status = 'available') AS available,
                   SUM(status = 'occupied') AS occupied,
                   SUM(status = 'cleaning') AS cleaning
            FROM rooms r
            JOIN hotels h ON h.hotel_id = r.hotel_id
            WHERE h.userid = %s
            """,
            (owner_id,),
        )
        stats = cursor.fetchone() or {}
        stats = {key: int(value or 0) for key, value in stats.items()}

        cursor.execute(
            """
            SELECT r.room_id, r.hotel_id, r.room_number, r.room_type,
                   r.price_per_night, r.capacity, r.floor, r.room_desc, r.status,
                   h.hotel_name,
                   b.booking_id, b.customer_name, b.customer_phone, b.id_type,
                   b.id_number, b.check_in_date, b.check_out_date
            FROM rooms r
            JOIN hotels h ON h.hotel_id = r.hotel_id
            LEFT JOIN room_bookings b
                ON b.booking_id = (
                    SELECT MAX(rb.booking_id)
                    FROM room_bookings rb
                    WHERE rb.room_id = r.room_id AND rb.booking_status = 'active'
                )
            WHERE h.userid = %s
            ORDER BY h.hotel_name, r.room_number
            """,
            (owner_id,),
        )
        rooms = cursor.fetchall()
        for room in rooms:
            if room.get("booking_id"):
                room["booking"] = {
                    "booking_id": room["booking_id"],
                    "customer_name": room["customer_name"],
                    "customer_phone": room["customer_phone"],
                    "id_type_label": _ID_TYPE_LABELS.get(room["id_type"], "इतर"),
                    "id_number": room["id_number"],
                    "check_in_date": _format_date(room["check_in_date"]),
                    "check_out_date": _format_date(room["check_out_date"]),
                }
            else:
                room["booking"] = None

        cursor.execute(
            """
            SELECT b.booking_id, b.room_id, b.hotel_id, b.customer_name,
                   b.customer_phone, b.customer_email, b.id_type, b.id_number,
                   b.check_in_date, b.check_out_date, b.total_amount,
                   b.booking_status, b.notes, r.room_number, r.room_type,
                   h.hotel_name
            FROM room_bookings b
            JOIN rooms r ON r.room_id = b.room_id
            JOIN hotels h ON h.hotel_id = r.hotel_id
            WHERE h.userid = %s
            ORDER BY b.created_at DESC, b.booking_id DESC
            """,
            (owner_id,),
        )
        bookings = cursor.fetchall()
        for booking in bookings:
            booking["id_type_label"] = _ID_TYPE_LABELS.get(booking["id_type"], "इतर")
            booking["check_in_date"] = _format_date(booking["check_in_date"])
            booking["check_out_date"] = _format_date(booking["check_out_date"])

        return render_template(
            "rooms.html",
            rooms=rooms,
            bookings=bookings,
            hotels=hotels,
            stats=stats,
        )
    except mysql.connector.Error:
        logger.exception("Could not load rooms for owner %s", owner_id)
        flash("रूम माहिती लोड करता आली नाही. कृपया पुन्हा प्रयत्न करा.", "error")
        return redirect(url_for("owner_dashboard"))
    finally:
        _close_resources(cursor, conn)


def add_room():
    owner_id = _owner_id()
    if owner_id is None:
        return redirect(url_for("signin"))

    room_number = (request.form.get("room_number") or "").strip()
    room_type = (request.form.get("room_type") or "").strip()
    hotel_id = _to_int(request.form.get("hotel_id"))
    capacity = _to_int(request.form.get("capacity"))
    floor = (request.form.get("floor") or "").strip() or None
    room_desc = (request.form.get("room_desc") or "").strip() or None

    try:
        price = Decimal((request.form.get("price_per_night") or "").strip())
    except InvalidOperation:
        price = Decimal("0")

    if (
        not room_number
        or len(room_number) > 20
        or room_type not in _ROOM_TYPES
        or hotel_id is None
        or capacity is None
        or not 1 <= capacity <= 20
        or not price.is_finite()
        or not Decimal("1") <= price <= Decimal("99999999.99")
        or price.quantize(Decimal("0.01")) != price
        or (floor and len(floor) > 10)
        or (room_desc and len(room_desc) > 255)
    ):
        flash("रूमची माहिती तपासा आणि आवश्यक तपशील योग्य भरा.", "error")
        return _redirect("add")

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            "SELECT hotel_id FROM hotels WHERE hotel_id = %s AND userid = %s",
            (hotel_id, owner_id),
        )
        if not cursor.fetchone():
            flash("हे हॉटेल तुमच्या खात्याशी जोडलेले नाही.", "error")
            return _redirect("add")

        cursor.execute(
            """
            INSERT INTO rooms
                (hotel_id, room_number, room_type, price_per_night,
                 capacity, floor, room_desc, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'available')
            """,
            (hotel_id, room_number, room_type, price, capacity, floor, room_desc),
        )
        conn.commit()
        flash("रूम यशस्वीरित्या जोडली.", "success")
        return _redirect("rooms")
    except mysql.connector.IntegrityError as exc:
        if conn:
            conn.rollback()
        if getattr(exc, "errno", None) == 1062:
            flash("या हॉटेलमध्ये हा रूम क्रमांक आधीपासून आहे.", "error")
            return _redirect("add")
        logger.exception("Could not add a room for owner %s", owner_id)
        flash("रूम जोडता आली नाही. कृपया पुन्हा प्रयत्न करा.", "error")
        return _redirect("add")
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        logger.exception("Could not add a room for owner %s", owner_id)
        flash("रूम जोडता आली नाही. कृपया पुन्हा प्रयत्न करा.", "error")
        return _redirect("add")
    finally:
        _close_resources(cursor, conn)


def book_room():
    owner_id = _owner_id()
    if owner_id is None:
        return redirect(url_for("signin"))

    room_id = _to_int(request.form.get("room_id"))
    name = (request.form.get("customer_name") or "").strip()
    phone = (request.form.get("customer_phone") or "").strip()
    email = (request.form.get("customer_email") or "").strip() or None
    id_type = (request.form.get("id_type") or "").strip()
    id_number = (request.form.get("id_number") or "").strip()
    notes = (request.form.get("notes") or "").strip() or None
    try:
        check_in = date.fromisoformat(request.form.get("check_in_date", ""))
        check_out = date.fromisoformat(request.form.get("check_out_date", ""))
    except ValueError:
        check_in = check_out = None

    valid_email = not email or (
        len(email) <= 100 and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
    )
    if (
        room_id is None
        or not name
        or len(name) > 100
        or not re.fullmatch(r"[0-9+\s-]{10,15}", phone)
        or not valid_email
        or id_type not in _ID_TYPES
        or not 6 <= len(id_number) <= 30
        or not check_in
        or not check_out
        or check_in < date.today()
        or check_out <= check_in
        or (notes and len(notes) > 255)
    ):
        flash("बुकिंगची माहिती तपासा आणि योग्य तपशील भरा.", "error")
        return _redirect("rooms")

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            """
            SELECT r.hotel_id, r.price_per_night, r.status
            FROM rooms r
            JOIN hotels h ON h.hotel_id = r.hotel_id
            WHERE r.room_id = %s AND h.userid = %s
            FOR UPDATE
            """,
            (room_id, owner_id),
        )
        room = cursor.fetchone()
        if not room:
            conn.rollback()
            flash("ही रूम उपलब्ध नाही.", "error")
            return _redirect("rooms")
        if room["status"] != "available":
            conn.rollback()
            flash("ही रूम सध्या बुकिंगसाठी उपलब्ध नाही.", "error")
            return _redirect("rooms")

        cursor.execute(
            """
            SELECT booking_id FROM room_bookings
            WHERE room_id = %s AND booking_status = 'active'
            FOR UPDATE
            """,
            (room_id,),
        )
        if cursor.fetchone():
            conn.rollback()
            flash("या रूमसाठी आधीच सक्रिय बुकिंग आहे.", "error")
            return _redirect("rooms")

        nights = (check_out - check_in).days
        total_amount = (Decimal(str(room["price_per_night"])) * nights).quantize(
            Decimal("0.01")
        )
        cursor.execute(
            """
            INSERT INTO room_bookings
                (room_id, hotel_id, customer_name, customer_phone, customer_email,
                 id_type, id_number, check_in_date, check_out_date, total_amount,
                 booking_status, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'active', %s)
            """,
            (
                room_id,
                room["hotel_id"],
                name,
                phone,
                email,
                id_type,
                id_number,
                check_in,
                check_out,
                total_amount,
                notes,
            ),
        )
        cursor.execute(
            "UPDATE rooms SET status = 'occupied' WHERE room_id = %s",
            (room_id,),
        )
        conn.commit()
        flash("रूम बुकिंग यशस्वीरित्या नोंदवली.", "success")
        return _redirect("bookings")
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        logger.exception("Could not book room %s for owner %s", room_id, owner_id)
        flash("बुकिंग पूर्ण करता आली नाही. कृपया पुन्हा प्रयत्न करा.", "error")
        return _redirect("rooms")
    finally:
        _close_resources(cursor, conn)


def checkout_room():
    owner_id = _owner_id()
    if owner_id is None:
        return redirect(url_for("signin"))

    booking_id = _to_int(request.form.get("booking_id"))
    if booking_id is None:
        flash("सक्रिय बुकिंग सापडली नाही.", "error")
        return _redirect("rooms")

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            """
            SELECT b.room_id
            FROM room_bookings b
            JOIN rooms r ON r.room_id = b.room_id
            JOIN hotels h ON h.hotel_id = r.hotel_id
            WHERE b.booking_id = %s AND b.booking_status = 'active'
              AND h.userid = %s
            FOR UPDATE
            """,
            (booking_id, owner_id),
        )
        booking = cursor.fetchone()
        if not booking:
            conn.rollback()
            flash("सक्रिय बुकिंग सापडली नाही.", "error")
            return _redirect("rooms")

        cursor.execute(
            "UPDATE room_bookings SET booking_status = 'completed' WHERE booking_id = %s",
            (booking_id,),
        )
        cursor.execute(
            "UPDATE rooms SET status = 'cleaning' WHERE room_id = %s",
            (booking["room_id"],),
        )
        conn.commit()
        flash("चेक-आउट पूर्ण. रूम साफसफाईसाठी ठेवली आहे.", "success")
        return _redirect("bookings")
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        logger.exception("Could not check out booking %s for owner %s", booking_id, owner_id)
        flash("चेक-आउट पूर्ण करता आला नाही. कृपया पुन्हा प्रयत्न करा.", "error")
        return _redirect("rooms")
    finally:
        _close_resources(cursor, conn)


def delete_room():
    owner_id = _owner_id()
    if owner_id is None:
        return redirect(url_for("signin"))

    room_id = _to_int(request.form.get("room_id"))
    if room_id is None:
        flash("रूम सापडली नाही.", "error")
        return _redirect()

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            """
            SELECT r.room_id
            FROM rooms r JOIN hotels h ON h.hotel_id = r.hotel_id
            WHERE r.room_id = %s AND h.userid = %s
            FOR UPDATE
            """,
            (room_id, owner_id),
        )
        if not cursor.fetchone():
            conn.rollback()
            flash("ही रूम तुमच्या खात्यात सापडली नाही.", "error")
            return _redirect()

        cursor.execute(
            """
            SELECT COUNT(*) AS active_bookings FROM room_bookings
            WHERE room_id = %s AND booking_status = 'active'
            """,
            (room_id,),
        )
        if int((cursor.fetchone() or {}).get("active_bookings") or 0):
            conn.rollback()
            flash("सक्रिय बुकिंग असलेली रूम हटवता येत नाही.", "error")
            return _redirect()

        cursor.execute("DELETE FROM rooms WHERE room_id = %s", (room_id,))
        conn.commit()
        flash("रूम हटवली.", "success")
        return _redirect()
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        logger.exception("Could not delete room %s for owner %s", room_id, owner_id)
        flash("रूम हटवता आली नाही. कृपया पुन्हा प्रयत्न करा.", "error")
        return _redirect()
    finally:
        _close_resources(cursor, conn)


def update_room_status():
    owner_id = _owner_id()
    if owner_id is None:
        return jsonify({"success": False, "message": "कृपया मालक म्हणून लॉगिन करा."}), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "अवैध विनंती."}), 400
    room_id = _to_int(data.get("room_id"))
    status = data.get("status")
    if (
        room_id is None
        or not isinstance(status, str)
        or status not in {"available", "cleaning"}
    ):
        return jsonify({"success": False, "message": "अवैध रूम स्थिती."}), 400

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            """
            SELECT r.status
            FROM rooms r JOIN hotels h ON h.hotel_id = r.hotel_id
            WHERE r.room_id = %s AND h.userid = %s
            FOR UPDATE
            """,
            (room_id, owner_id),
        )
        room = cursor.fetchone()
        if not room:
            conn.rollback()
            return jsonify({"success": False, "message": "रूम सापडली नाही."}), 404

        expected_status = "available" if status == "cleaning" else "cleaning"
        if room["status"] != expected_status:
            conn.rollback()
            return jsonify({"success": False, "message": "या रूमची स्थिती बदलता येत नाही."}), 409

        if status == "available":
            cursor.execute(
                """
                SELECT booking_id FROM room_bookings
                WHERE room_id = %s AND booking_status = 'active'
                FOR UPDATE
                """,
                (room_id,),
            )
            if cursor.fetchone():
                conn.rollback()
                return jsonify({"success": False, "message": "सक्रिय बुकिंग असताना रूम उपलब्ध करता येत नाही."}), 409

        cursor.execute("UPDATE rooms SET status = %s WHERE room_id = %s", (status, room_id))
        conn.commit()
        return jsonify({"success": True, "status": status})
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        logger.exception("Could not update room status for room %s", room_id)
        return jsonify({"success": False, "message": "स्थिती बदलता आली नाही."}), 500
    finally:
        _close_resources(cursor, conn)
