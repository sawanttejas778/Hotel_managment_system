import re
import secrets
from decimal import Decimal

import mysql.connector
from flask import current_app, jsonify, request, session

from billing import insert_order_ticket
from connection import get_db


def ensure_device_id():
    device_id = session.get("device_id")
    if not isinstance(device_id, str) or not device_id or len(device_id) > 64:
        device_id = secrets.token_urlsafe(32)
        session["device_id"] = device_id
    session.permanent = True
    return device_id


def place_customer_order():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "ऑर्डरची माहिती अवैध आहे."}), 400

    hotel_token = str(data.get("hotel_token") or "").strip()
    customer_name = str(data.get("customer_name") or "").strip()
    phone_digits = re.sub(r"\D", "", str(data.get("customer_phone") or ""))
    customer_phone = phone_digits[-10:] if 10 <= len(phone_digits) <= 15 else ""
    raw_table_number = data.get("table_number")
    items = data.get("items")

    if not hotel_token:
        return jsonify({"success": False, "message": "हॉटेल लिंक वैध नाही."}), 400
    if not customer_name or len(customer_name) > 255:
        return jsonify({"success": False, "message": "कृपया वैध नाव भरा."}), 400
    if not customer_phone:
        return jsonify({"success": False, "message": "कृपया वैध 10-अंकी फोन नंबर भरा."}), 400
    if not isinstance(items, list) or not items or len(items) > 50:
        return jsonify({"success": False, "message": "कार्टमध्ये वैध पदार्थ निवडा."}), 400

    table_number = None
    if raw_table_number not in (None, ""):
        if isinstance(raw_table_number, bool) or not re.fullmatch(
            r"[0-9]+", str(raw_table_number).strip()
        ):
            return jsonify({"success": False, "message": "टेबल क्रमांक अवैध आहे."}), 400
        try:
            table_number = int(raw_table_number)
        except (TypeError, ValueError):
            return jsonify({"success": False, "message": "टेबल क्रमांक अवैध आहे."}), 400
        if not 1 <= table_number <= 30:
            return jsonify({"success": False, "message": "टेबल क्रमांक 1 ते 30 दरम्यान असावा."}), 400

    quantities = {}
    try:
        for item in items:
            if (
                isinstance(item.get("id"), bool)
                or isinstance(item.get("qty"), bool)
                or not re.fullmatch(r"[0-9]+", str(item.get("id") or "").strip())
                or not re.fullmatch(r"[0-9]+", str(item.get("qty") or "").strip())
            ):
                raise ValueError
            product_id = int(item.get("id"))
            quantity = int(item.get("qty"))
            if product_id < 1 or not 1 <= quantity <= 50:
                raise ValueError
            quantities[product_id] = quantities.get(product_id, 0) + quantity
            if quantities[product_id] > 50:
                raise ValueError
    except (AttributeError, TypeError, ValueError):
        return jsonify({"success": False, "message": "कार्टमधील पदार्थ किंवा प्रमाण अवैध आहे."}), 400

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            "SELECT hotel_id, gst_rate FROM hotels WHERE token = %s",
            (hotel_token,),
        )
        hotel = cursor.fetchone()
        if not hotel:
            return jsonify({"success": False, "message": "हॉटेल सापडले नाही."}), 404
        hotel_id = hotel["hotel_id"]
        table_context = session.get("table_order_context") or {}
        context_matches_hotel = table_context.get("hotel_id") == hotel_id
        if table_number is not None and (
            not context_matches_hotel
            or table_context.get("table_number") != table_number
        ):
            return jsonify({
                "success": False,
                "message": "टेबल QR लिंक उघडून पुन्हा ऑर्डर करा.",
            }), 400
        if table_number is None and context_matches_hotel:
            table_number = table_context.get("table_number")

        device_id = ensure_device_id()
        bill_id = None
        cursor.execute(
            """
            SELECT orderid, gst_rate
            FROM orders
            WHERE hotel_id = %s
              AND table_number <=> %s
              AND device_id = %s
              AND customer_phone = %s
              AND bill_id = orderid
              AND bill_status = 'open'
              AND payment_status = 'unpaid'
            ORDER BY orderid DESC
            LIMIT 1
            """,
            (hotel_id, table_number, device_id, customer_phone),
        )
        open_bill = cursor.fetchone()
        if open_bill:
            bill_id = open_bill["orderid"]

        placeholders = ", ".join(["%s"] * len(quantities))
        cursor.execute(
            "SELECT product_id, price FROM products "
            f"WHERE hotel_id = %s AND product_id IN ({placeholders})",
            (hotel_id, *quantities.keys()),
        )
        products = {
            row["product_id"]: Decimal(str(row["price"]))
            for row in cursor.fetchall()
        }
        if products.keys() != quantities.keys():
            return jsonify({
                "success": False,
                "message": "कार्टमधील एक किंवा अधिक पदार्थ या हॉटेलमध्ये उपलब्ध नाहीत.",
            }), 400

        subtotal = sum(
            (products[product_id] * quantity for product_id, quantity in quantities.items()),
            Decimal("0.00"),
        )
        delivery_charge = (
            Decimal("0.00")
            if table_number is not None or subtotal > Decimal("200.00")
            else Decimal("30.00")
        )
        gst_rate = Decimal(str(
            open_bill["gst_rate"] if open_bill else hotel["gst_rate"]
        ))
        userid = session.get("userid")
        if not userid or str(userid).lower() == "guest":
            userid = None

        order = insert_order_ticket(
            cursor=cursor,
            hotel_id=hotel_id,
            userid=userid,
            table_number=table_number,
            customer_name=customer_name,
            customer_phone=customer_phone,
            delivery_charge=delivery_charge,
            device_id=device_id,
            bill_id=bill_id,
            gst_rate=gst_rate,
            quantities=quantities,
            product_prices=products,
        )
        order_id = order["order_id"]
        bill_id = order["bill_id"]
        gst = order["gst"]
        gross_total = order["gross_total"]

        conn.commit()
        session["device_customer_name"] = customer_name
        session["device_customer_phone"] = customer_phone
        if table_number is not None:
            session["table_order_context"] = {
                "hotel_id": hotel_id,
                "table_number": table_number,
                "customer_phone": customer_phone,
            }
        return jsonify({
            "success": True,
            "message": "ऑर्डर यशस्वीरित्या पाठवली.",
            "order_id": order_id,
            "bill_id": bill_id,
            "table_number": table_number,
            "gst_rate": str(gst_rate),
            "taxable_amount": str(gst["taxable"]),
            "cgst": str(gst["cgst"]),
            "sgst": str(gst["sgst"]),
            "igst": str(gst["igst"]),
            "total": str(gross_total),
        }), 201
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        current_app.logger.exception("Unable to place customer order")
        return jsonify({
            "success": False,
            "message": "ऑर्डर पाठवता आली नाही. कृपया पुन्हा प्रयत्न करा.",
        }), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()