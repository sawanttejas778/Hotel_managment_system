from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

import mysql.connector
from flask import current_app, flash, redirect, render_template, request, session, url_for

from connection import get_db


_CENT = Decimal("0.01")


def calculate_inclusive_gst(gross_amount, gst_rate):
    gross = Decimal(str(gross_amount)).quantize(_CENT, rounding=ROUND_HALF_UP)
    rate = Decimal(str(gst_rate or 0))
    if not rate.is_finite() or rate < 0 or rate > 100:
        raise ValueError("GST rate must be between 0 and 100.")
    if rate == 0:
        taxable = gross
        tax = Decimal("0.00")
    else:
        taxable = (gross * Decimal("100") / (Decimal("100") + rate)).quantize(
            _CENT, rounding=ROUND_HALF_UP
        )
        tax = gross - taxable
    cgst = (tax / 2).quantize(_CENT, rounding=ROUND_HALF_UP)
    sgst = tax - cgst
    return {
        "taxable": taxable,
        "cgst": cgst,
        "sgst": sgst,
        "igst": Decimal("0.00"),
    }


def insert_order_ticket(
    cursor,
    hotel_id,
    userid,
    table_number,
    customer_name,
    customer_phone,
    delivery_charge,
    device_id,
    bill_id,
    gst_rate,
    quantities,
    product_prices,
):
    subtotal = sum(
        (product_prices[product_id] * quantity for product_id, quantity in quantities.items()),
        Decimal("0.00"),
    )
    gross_total = subtotal + delivery_charge
    gst = calculate_inclusive_gst(gross_total, gst_rate)
    cursor.execute(
        """
        INSERT INTO orders (
            hotel_id, userid, table_number, customer_name,
            customer_phone, delivery_charge, order_status,
            bill_id, bill_status, payment_status, device_id,
            gst_rate, cgst, sgst, igst
        )
        VALUES (%s, %s, %s, %s, %s, %s, 'pending', %s, 'open', 'unpaid', %s, %s, %s, %s, %s)
        """,
        (
            hotel_id, userid, table_number, customer_name,
            customer_phone, delivery_charge, bill_id, device_id,
            gst_rate, gst["cgst"], gst["sgst"], gst["igst"],
        ),
    )
    order_id = cursor.lastrowid
    if bill_id is None:
        bill_id = order_id
        cursor.execute(
            "UPDATE orders SET bill_id = %s WHERE orderid = %s",
            (bill_id, order_id),
        )

    for product_id, quantity in quantities.items():
        cursor.execute(
            """
            INSERT INTO order_items (orderid, product_id, quantity, price)
            VALUES (%s, %s, %s, %s)
            """,
            (order_id, product_id, quantity, product_prices[product_id]),
        )

    return {
        "order_id": order_id,
        "bill_id": bill_id,
        "gross_total": gross_total,
        "gst": gst,
    }


def _owner_userid():
    if str(session.get("role") or "").lower() not in ("owner", "admin"):
        return None
    userid = session.get("userid")
    return str(userid) if userid else None


def _matches_bill_search(bill, search_query):
    term = search_query.casefold()
    if term in ("paid", "unpaid"):
        return bill["payment_status"] == term

    bill_number = str(bill["bill_id"])
    table_number = str(bill["table_number"] or "")
    fields = [
        bill_number,
        f"bill-{bill_number.zfill(6)}",
        f"bill {bill_number}",
        table_number,
        f"table {table_number}",
        bill["hotel_name"],
        bill["customer_name"],
        bill["customer_phone"],
        *(item["marathi_name"] for item in bill["bill_items"]),
    ]
    searchable_text = " ".join(
        str(value or "") for value in fields
    ).casefold()
    if term in searchable_text:
        return True

    phone_digits = "".join(
        character for character in str(bill["customer_phone"] or "")
        if character.isdigit()
    )
    query_digits = "".join(
        character for character in search_query if character.isdigit()
    )
    return bool(query_digits and query_digits in phone_digits)


def _matches_room_bill_search(bill, search_query):
    term = search_query.casefold()
    if term in ("paid", "unpaid"):
        return bill["payment_status"] == term

    fields = (
        bill["booking_id"],
        f"booking {bill['booking_id']}",
        bill["room_number"],
        f"room {bill['room_number']}",
        bill["hotel_name"],
        bill["customer_name"],
        bill["customer_phone"],
    )
    searchable_text = " ".join(str(value or "") for value in fields).casefold()
    if term in searchable_text:
        return True

    phone_digits = "".join(
        character for character in str(bill["customer_phone"] or "")
        if character.isdigit()
    )
    query_digits = "".join(character for character in search_query if character.isdigit())
    return bool(query_digits and query_digits in phone_digits)


def owner_settings():
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            "SELECT userid, firstname, lastname FROM users WHERE userid = %s",
            (userid,),
        )
        owner = cursor.fetchone()
        if not owner:
            return redirect(url_for("signin"))

        cursor.execute(
            """
            SELECT hotel_id, hotel_name, gstno, state, gst_rate
            FROM hotels
            WHERE userid = %s
            ORDER BY hotel_name
            """,
            (userid,),
        )
        hotels = cursor.fetchall()
        requested_hotel_id = request.args.get("hotel_id", type=int)
        selected_hotel = next(
            (hotel for hotel in hotels if hotel["hotel_id"] == requested_hotel_id),
            hotels[0] if hotels else None,
        )
        user = {
            "name": " ".join(
                part for part in (owner["firstname"], owner["lastname"]) if part
            ),
            "email": owner["userid"],
            "initial": (owner["firstname"] or "O")[:1],
            "role": str(session.get("role") or "").lower(),
        }
        return render_template(
            "setting.html",
            user=user,
            settings={
                "notify_orders": False,
                "sound_alert": False,
                "dark_theme": True,
                "language": "mr",
                "refresh_interval": 15,
                "keep_awake": False,
            },
            hotels=hotels,
            selected_hotel=selected_hotel,
        )
    except mysql.connector.Error:
        current_app.logger.exception("Unable to load owner billing settings")
        return render_template(
            "error.html",
            error_message="बिलिंग सेटिंग्ज लोड करता आल्या नाहीत. कृपया पुन्हा प्रयत्न करा.",
        ), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def save_owner_settings():
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    try:
        hotel_id = int(request.form.get("hotel_id") or "")
        gst_rate = Decimal(str(request.form.get("gst_rate") or "").strip() or "0")
        if not gst_rate.is_finite() or not Decimal("0") <= gst_rate <= Decimal("100"):
            raise ValueError
        gst_rate = gst_rate.quantize(_CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        flash("कृपया 0 ते 100 दरम्यान वैध GST दर भरा.", "error")
        return redirect(url_for("owner_settings"))

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            "SELECT hotel_id FROM hotels WHERE hotel_id = %s AND userid = %s",
            (hotel_id, userid),
        )
        if not cursor.fetchone():
            flash("हॉटेल सापडले नाही किंवा ते तुमच्या खात्यात नाही.", "error")
            return redirect(url_for("owner_settings"))

        cursor.execute(
            "UPDATE hotels SET gst_rate = %s WHERE hotel_id = %s AND userid = %s",
            (gst_rate, hotel_id, userid),
        )
        conn.commit()
        flash("हॉटेलचा GST दर सेव्ह केला.", "success")
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        current_app.logger.exception("Unable to save hotel GST rate")
        flash("GST दर सेव्ह करता आला नाही. कृपया डेटाबेस migration तपासा.", "error")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    return redirect(url_for("owner_settings", hotel_id=hotel_id))


def owner_billing_page():
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    conn = cursor = None
    try:
        from food import track_orders

        conn, cursor = get_db()
        cursor.execute(
            """
            SELECT hotel_id, hotel_name, gst_rate
            FROM hotels
            WHERE userid = %s
            ORDER BY hotel_name
            """,
            (userid,),
        )
        hotels = cursor.fetchall()
        requested_hotel_id = request.args.get("hotel_id", type=int)
        selected_hotel = next(
            (hotel for hotel in hotels if hotel["hotel_id"] == requested_hotel_id),
            hotels[0] if hotels else None,
        )
        products = []
        if selected_hotel:
            cursor.execute(
                """
                SELECT product_id, product_name, marathi_name, price
                FROM products
                WHERE hotel_id = %s
                ORDER BY marathi_name, product_id
                """,
                (selected_hotel["hotel_id"],),
            )
            products = cursor.fetchall()

        tickets = track_orders(cursor, userid)
        bill_map = {}
        for ticket in tickets:
            bill_id = ticket["bill_id"] or ticket["order_id"]
            if bill_id not in bill_map or ticket["order_id"] == bill_id:
                bill_map[bill_id] = {
                    "bill_id": bill_id,
                    "hotel_id": ticket["hotel_id"],
                    "hotel_name": ticket["hotel_name"],
                    "hotel_gstin": ticket["hotel_gstin"],
                    "table_number": ticket["table_number"],
                    "customer_name": ticket["customer_name"],
                    "customer_phone": ticket["customer_phone"],
                    "bill_status": ticket["bill_status"],
                    "payment_status": ticket["payment_status"],
                    "gst_rate": ticket["gst_rate"],
                    "bill_total": ticket["bill_total"],
                    "bill_taxable": ticket["bill_taxable"],
                    "bill_cgst": ticket["bill_cgst"],
                    "bill_sgst": ticket["bill_sgst"],
                    "bill_igst": ticket["bill_igst"],
                    "bill_items": ticket["bill_items"],
                    "created_at": ticket["created_at"],
                }
        bills = sorted(
            bill_map.values(),
            key=lambda bill: bill["bill_id"],
            reverse=True,
        )
        room_bills = []
        room_billing_error = None
        try:
            cursor.execute(
                """
                SELECT b.booking_id, b.hotel_id, b.customer_name, b.customer_phone,
                       b.check_in_date, b.check_out_date, b.total_amount,
                       b.payment_status, b.created_at,
                       r.room_number, r.room_type, r.price_per_night,
                       h.hotel_name, h.gstno AS hotel_gstin, h.gst_rate,
                       h.address AS hotel_address, h.city AS hotel_city,
                       h.state AS hotel_state
                FROM room_bookings b
                JOIN rooms r ON r.room_id = b.room_id
                JOIN hotels h ON h.hotel_id = b.hotel_id
                WHERE h.userid = %s AND b.booking_status != 'cancelled'
                ORDER BY b.created_at DESC, b.booking_id DESC
                """,
                (userid,),
            )
            for booking in cursor.fetchall():
                amount = Decimal(str(booking["total_amount"] or 0))
                gst = calculate_inclusive_gst(amount, booking["gst_rate"])
                check_in = booking["check_in_date"]
                check_out = booking["check_out_date"]
                nights = (check_out - check_in).days
                room_bills.append({
                    **booking,
                    "bill_total": amount,
                    "bill_taxable": gst["taxable"],
                    "bill_cgst": gst["cgst"],
                    "bill_sgst": gst["sgst"],
                    "bill_igst": gst["igst"],
                    "payment_status": booking["payment_status"] or "unpaid",
                    "nights": nights,
                    "hotel_address_full": ", ".join(
                        part for part in (
                            booking["hotel_address"],
                            booking["hotel_city"],
                            booking["hotel_state"],
                        ) if part
                    ),
                })
        except mysql.connector.Error:
            current_app.logger.exception(
                "Unable to load room bills; keeping food bills available"
            )
            room_billing_error = (
                "रूम बिले लोड झाली नाहीत. विद्यमान फूड बिले दिसत आहेत. "
                "रूम पेमेंट स्थितीसाठी डेटाबेसमध्ये "
                "`ALTER TABLE room_bookings ADD COLUMN payment_status "
                "varchar(16) NOT NULL DEFAULT 'unpaid';` एकदाच चालवा."
            )
        search_query = request.args.get("search", "").strip()
        unpaid_bills = [
            bill for bill in bills
            if bill["payment_status"] != "paid"
        ]
        unpaid_room_bills = [
            bill for bill in room_bills
            if bill["payment_status"] != "paid"
        ]
        if search_query:
            bills = [
                bill for bill in bills
                if _matches_bill_search(bill, search_query)
            ]
            room_bills = [
                bill for bill in room_bills
                if _matches_room_bill_search(bill, search_query)
            ]
        else:
            bills = unpaid_bills
            room_bills = unpaid_room_bills

        open_bills = [
            bill for bill in bill_map.values()
            if bill["bill_status"] == "open"
            and bill["payment_status"] != "paid"
            and bill["table_number"] is not None
        ]
        return render_template(
            "billing.html",
            hotels=hotels,
            selected_hotel=selected_hotel,
            products=products,
            bills=bills,
            room_bills=room_bills,
            room_billing_error=room_billing_error,
            open_bills=open_bills,
            search_query=search_query,
            unpaid_bill_count=len(unpaid_bills) + len(unpaid_room_bills),
        )
    except mysql.connector.Error:
        current_app.logger.exception("Unable to load owner billing page")
        return render_template(
            "error.html",
            error_message="बिलिंग माहिती लोड करता आली नाही. कृपया पुन्हा प्रयत्न करा.",
        ), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def print_room_bill(booking_id):
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            """
            SELECT b.booking_id, b.customer_name, b.customer_phone,
                   b.check_in_date, b.check_out_date, b.total_amount,
                   b.payment_status, b.created_at,
                   r.room_number, r.room_type, r.price_per_night,
                   h.hotel_name, h.gstno AS hotel_gstin, h.gst_rate,
                   h.address AS hotel_address, h.city AS hotel_city,
                   h.state AS hotel_state
            FROM room_bookings b
            JOIN rooms r ON r.room_id = b.room_id
            JOIN hotels h ON h.hotel_id = b.hotel_id
            WHERE b.booking_id = %s AND h.userid = %s
              AND b.booking_status != 'cancelled'
            """,
            (booking_id, userid),
        )
        bill = cursor.fetchone()
        if not bill:
            flash("रूम बिल सापडले नाही किंवा ते तुमच्या हॉटेलचे नाही.", "error")
            return redirect(url_for("owner_billing"))

        amount = Decimal(str(bill["total_amount"] or 0))
        gst = calculate_inclusive_gst(amount, bill["gst_rate"])
        bill["bill_total"] = amount
        bill["bill_taxable"] = gst["taxable"]
        bill["bill_cgst"] = gst["cgst"]
        bill["bill_sgst"] = gst["sgst"]
        bill["bill_igst"] = gst["igst"]
        bill["payment_status"] = bill["payment_status"] or "unpaid"
        bill["nights"] = (bill["check_out_date"] - bill["check_in_date"]).days
        bill["hotel_address_full"] = ", ".join(
            part for part in (
                bill["hotel_address"], bill["hotel_city"], bill["hotel_state"]
            ) if part
        )
        return render_template("print_room_bill.html", bill=bill)
    except mysql.connector.Error:
        current_app.logger.exception("Unable to load room bill %s", booking_id)
        return render_template(
            "error.html",
            error_message="रूम बिल लोड करता आले नाही. कृपया पुन्हा प्रयत्न करा.",
        ), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def update_room_bill_payment_status(booking_id):
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    payment_status = str(
        request.form.get("payment_status") or ""
    ).strip().lower()
    if payment_status not in ("paid", "unpaid"):
        flash("रूम बिलसाठी Paid किंवा Unpaid स्थिती निवडा.", "error")
        return redirect(url_for("owner_billing"))

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            """
            SELECT b.booking_id
            FROM room_bookings b
            JOIN hotels h ON h.hotel_id = b.hotel_id
            WHERE b.booking_id = %s AND h.userid = %s
              AND b.booking_status != 'cancelled'
            FOR UPDATE
            """,
            (booking_id, userid),
        )
        if not cursor.fetchone():
            conn.rollback()
            flash("रूम बिल सापडले नाही किंवा ते तुमच्या हॉटेलचे नाही.", "error")
            return redirect(url_for("owner_billing"))
        cursor.execute(
            "UPDATE room_bookings SET payment_status = %s WHERE booking_id = %s",
            (payment_status, booking_id),
        )
        conn.commit()
        flash(
            "रूम बिल Paid म्हणून अपडेट केले." if payment_status == "paid"
            else "रूम बिल Unpaid म्हणून अपडेट केले.",
            "success",
        )
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        current_app.logger.exception("Unable to update room bill payment status")
        flash("रूम बिलची स्थिती अपडेट करता आली नाही.", "error")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    return redirect(url_for("owner_billing"))


def update_bill_payment_status(bill_id):
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    payment_status = str(
        request.form.get("payment_status") or ""
    ).strip().lower()
    if payment_status not in ("paid", "unpaid"):
        flash("बिलसाठी Paid किंवा Unpaid स्थिती निवडा.", "error")
        return redirect(url_for("owner_billing"))

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            """
            SELECT o.hotel_id
            FROM orders o
            JOIN hotels h ON h.hotel_id = o.hotel_id
            WHERE o.orderid = %s
              AND o.bill_id = o.orderid
              AND h.userid = %s
            """,
            (bill_id, userid),
        )
        bill = cursor.fetchone()
        if not bill:
            flash("बिल सापडले नाही किंवा ते तुमच्या हॉटेलचे नाही.", "error")
            return redirect(url_for("owner_billing"))

        bill_status = "closed" if payment_status == "paid" else "open"
        cursor.execute(
            """
            UPDATE orders
            SET payment_status = %s, bill_status = %s
            WHERE bill_id = %s AND hotel_id = %s
            """,
            (payment_status, bill_status, bill_id, bill["hotel_id"]),
        )
        conn.commit()
        flash(
            "बिल Paid म्हणून अपडेट केले." if payment_status == "paid"
            else "बिल Unpaid म्हणून अपडेट केले.",
            "success",
        )
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        current_app.logger.exception("Unable to update bill payment status")
        flash("बिलची स्थिती अपडेट करता आली नाही.", "error")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    if request.form.get("return_to") == "orders":
        search_query = str(request.form.get("order_search") or "").strip()
        target = (
            url_for("food_management", order_search=search_query)
            if search_query else url_for("food_management")
        )
        return redirect(target + "#orders")
    if request.form.get("return_to") == "billing":
        args = {}
        hotel_id = request.form.get("hotel_id", type=int)
        search_query = str(request.form.get("search") or "").strip()
        if hotel_id:
            args["hotel_id"] = hotel_id
        if search_query:
            args["search"] = search_query
        return redirect(url_for("owner_billing", **args))
    return redirect(url_for("owner_billing"))


def manual_table_order():
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    hotel_id = request.form.get("hotel_id", type=int)
    return_url = url_for("owner_billing", hotel_id=hotel_id) if hotel_id else url_for("owner_billing")
    try:
        table_number = int(request.form.get("table_number") or "")
        if not hotel_id or not 1 <= table_number <= 30:
            raise ValueError
    except (TypeError, ValueError):
        flash("कृपया हॉटेल आणि 1 ते 30 मधील टेबल निवडा.", "error")
        return redirect(return_url)

    quantities = {}
    try:
        for field, raw_quantity in request.form.items():
            if not field.startswith("qty_"):
                continue
            product_id_text = field[4:]
            if not product_id_text.isdigit():
                raise ValueError
            quantity_text = str(raw_quantity or "").strip()
            if not quantity_text or quantity_text == "0":
                continue
            if not quantity_text.isdigit():
                raise ValueError
            product_id = int(product_id_text)
            quantity = int(quantity_text)
            if product_id < 1 or not 1 <= quantity <= 50:
                raise ValueError
            quantities[product_id] = quantity
        if not quantities or len(quantities) > 50:
            raise ValueError
    except ValueError:
        flash("कृपया पदार्थांचे वैध प्रमाण निवडा (कमाल 50).", "error")
        return redirect(return_url)

    customer_name = str(request.form.get("customer_name") or "").strip()
    raw_phone = str(request.form.get("customer_phone") or "").strip()
    phone_digits = re.sub(r"\D", "", raw_phone)
    if len(customer_name) > 255 or (
        raw_phone and not 10 <= len(phone_digits) <= 15
    ):
        flash("ग्राहकाचे नाव किंवा फोन नंबर अवैध आहे.", "error")
        return redirect(return_url)
    customer_phone = phone_digits[-10:] if phone_digits else None

    raw_bill_id = str(request.form.get("open_bill_id") or "").strip()
    try:
        open_bill_id = int(raw_bill_id) if raw_bill_id else None
        if open_bill_id is not None and open_bill_id < 1:
            raise ValueError
    except ValueError:
        flash("निवडलेले बिल अवैध आहे.", "error")
        return redirect(return_url)

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            "SELECT hotel_id, gst_rate FROM hotels WHERE hotel_id = %s AND userid = %s",
            (hotel_id, userid),
        )
        hotel = cursor.fetchone()
        if not hotel:
            flash("हॉटेल सापडले नाही किंवा ते तुमच्या खात्यात नाही.", "error")
            return redirect(return_url)

        bill_id = None
        device_id = None
        order_userid = None
        gst_rate = Decimal(str(hotel["gst_rate"] or 0))
        if open_bill_id is not None:
            cursor.execute(
                """
                SELECT
                    o.orderid, o.hotel_id, o.table_number, o.bill_status,
                    o.payment_status, o.gst_rate, o.device_id,
                    o.customer_name, o.customer_phone, o.userid
                FROM orders o
                JOIN hotels h ON h.hotel_id = o.hotel_id
                WHERE o.orderid = %s
                  AND o.bill_id = o.orderid
                  AND h.userid = %s
                """,
                (open_bill_id, userid),
            )
            existing_bill = cursor.fetchone()
            if (
                not existing_bill
                or existing_bill["hotel_id"] != hotel_id
                or existing_bill["table_number"] is None
                or existing_bill["bill_status"] != "open"
                or existing_bill["payment_status"] == "paid"
            ):
                flash("निवडलेले बिल उघडे नाही किंवा या हॉटेलचे नाही.", "error")
                return redirect(return_url)
            table_number = existing_bill["table_number"]
            bill_id = existing_bill["orderid"]
            device_id = existing_bill["device_id"]
            order_userid = existing_bill["userid"]
            customer_name = existing_bill["customer_name"] or customer_name or f"टेबल {table_number}"
            customer_phone = existing_bill["customer_phone"] or customer_phone
            gst_rate = Decimal(str(existing_bill["gst_rate"] or 0))
        else:
            customer_name = customer_name or f"टेबल {table_number}"

        placeholders = ", ".join(["%s"] * len(quantities))
        cursor.execute(
            "SELECT product_id, price FROM products "
            f"WHERE hotel_id = %s AND product_id IN ({placeholders})",
            (hotel_id, *quantities.keys()),
        )
        product_prices = {
            row["product_id"]: Decimal(str(row["price"]))
            for row in cursor.fetchall()
        }
        if product_prices.keys() != quantities.keys():
            flash("निवडलेले पदार्थ या हॉटेलमध्ये उपलब्ध नाहीत.", "error")
            return redirect(return_url)

        order = insert_order_ticket(
            cursor=cursor,
            hotel_id=hotel_id,
            userid=order_userid,
            table_number=table_number,
            customer_name=customer_name,
            customer_phone=customer_phone,
            delivery_charge=Decimal("0.00"),
            device_id=device_id,
            bill_id=bill_id,
            gst_rate=gst_rate,
            quantities=quantities,
            product_prices=product_prices,
        )
        conn.commit()
        flash(
            f"टेबल {table_number} ची ऑर्डर बिल #{order['bill_id']} मध्ये जोडली.",
            "success",
        )
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        current_app.logger.exception("Unable to add manual table order")
        flash("मॅन्युअल टेबल ऑर्डर जोडता आली नाही.", "error")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    return redirect(return_url)
