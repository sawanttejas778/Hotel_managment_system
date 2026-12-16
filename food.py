from io import BytesIO
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import mysql.connector
from flask import current_app, flash, redirect, render_template, request, send_file, session, url_for
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from connection import get_db


ORDER_STATUSES = {
    "pending": "प्रलंबित",
    "preparing": "तयार होत आहे",
    "out": "डिलिव्हरीसाठी निघाले",
    "delivered": "डिलिव्हर झाले",
    "cancelled": "रद्द",
}


def _owner_userid():
    if str(session.get("role") or "").lower() not in ("owner", "admin"):
        return None
    userid = session.get("userid")
    return str(userid) if userid else None


def _food_page_url():
    return url_for("food_management")


def _food_orders_url():
    search_query = str(request.form.get("order_search") or "").strip()
    if search_query:
        return url_for("food_management", order_search=search_query) + "#orders"
    return _food_page_url() + "#orders"


def _matches_order_search(order, search_query):
    term = search_query.casefold()
    if term in ("paid", "unpaid"):
        return order.get("payment_status") == term

    order_id = str(order.get("order_id") or "")
    bill_id = str(order.get("bill_id") or order_id)
    fields = [
        order_id,
        bill_id,
        f"order {order_id}",
        f"bill {bill_id}",
        f"ord-{order_id.zfill(6)}",
        f"bill-{bill_id.zfill(6)}",
        order.get("table_number"),
        f"table {order.get('table_number') or ''}",
        order.get("customer_name"),
        order.get("customer_phone"),
        order.get("customer_address"),
        order.get("hotel_name"),
        order.get("status"),
        order.get("status_label"),
        order.get("created_at"),
    ]
    for key in ("items", "bill_items"):
        fields.extend(
            item.get("marathi_name")
            for item in order.get(key, [])
        )
    searchable_text = " ".join(str(value or "") for value in fields).casefold()
    if term in searchable_text:
        return True

    phone_digits = "".join(
        character for character in str(order.get("customer_phone") or "")
        if character.isdigit()
    )
    query_digits = "".join(character for character in search_query if character.isdigit())
    return bool(query_digits and query_digits in phone_digits)


def download_table_qr_pdf(hotel_id):
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            "SELECT token FROM hotels WHERE hotel_id = %s AND userid = %s",
            (hotel_id, userid),
        )
        hotel = cursor.fetchone()
        if not hotel:
            flash("हॉटेल सापडले नाही किंवा ते तुमच्या खात्यात नाही.", "error")
            return redirect(url_for("owner_profile"))
        if not hotel["token"]:
            flash("या हॉटेलसाठी लिंक टोकन उपलब्ध नाही.", "error")
            return redirect(url_for("owner_profile"))
        token = hotel["token"]
    except mysql.connector.Error:
        current_app.logger.exception("Unable to load hotel token for QR PDF")
        return render_template(
            "error.html",
            error_message="टेबल QR कोड तयार करता आले नाहीत. कृपया पुन्हा प्रयत्न करा.",
        ), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    page_width, page_height = letter
    margin = 24
    gap = 12
    columns = 3
    rows = 5
    card_width = (page_width - 2 * margin - (columns - 1) * gap) / columns
    card_height = (page_height - 2 * margin - 32 - (rows - 1) * gap) / rows

    for table_number in range(1, 31):
        index = table_number - 1
        if index % (columns * rows) == 0:
            if index:
                pdf.showPage()
            pdf.setFont("Helvetica-Bold", 16)
            pdf.drawCentredString(page_width / 2, page_height - 24, "Hotel Table Ordering QR Codes")

        slot = index % (columns * rows)
        column = slot % columns
        row = slot // columns
        x = margin + column * (card_width + gap)
        y = page_height - margin - 32 - (row + 1) * card_height - row * gap
        pdf.roundRect(x, y, card_width, card_height, 8)

        table_url = url_for(
            "table_menu",
            token=token,
            table_number=table_number,
            _external=True,
        )
        qr = QrCodeWidget(table_url, barWidth=82, barHeight=82)
        drawing = Drawing(82, 82)
        drawing.add(qr)
        renderPDF.draw(drawing, pdf, x + (card_width - 82) / 2, y + 34)

        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawCentredString(x + card_width / 2, y + 18, f"TABLE {table_number}")

    pdf.save()
    buffer.seek(0)
    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"hotel-{hotel_id}-table-qr-codes.pdf",
    )


def track_orders(cursor, userid):
    cursor.execute(
        """
        SELECT
            o.orderid AS order_id,
            o.bill_id,
            o.bill_status,
            o.payment_status,
            o.gst_rate,
            o.cgst,
            o.sgst,
            o.igst,
            o.order_status AS status,
            o.order_date AS created_at,
            o.table_number,
            o.hotel_id,
            o.delivery_charge,
            COALESCE(o.customer_name, CONCAT_WS(' ', u.firstname, u.lastname), 'ग्राहक') AS customer_name,
            COALESCE(o.customer_phone, u.mobile, '—') AS customer_phone,
            COALESCE(u.address, '—') AS customer_address,
            h.hotel_name,
            h.gstno AS hotel_gstin,
            h.address AS hotel_address,
            h.city AS hotel_city,
            h.state AS hotel_state,
            oi.order_item_id AS item_id,
            oi.quantity AS qty,
            oi.price AS item_price,
            p.marathi_name
        FROM orders o
        JOIN hotels h ON h.hotel_id = o.hotel_id
        LEFT JOIN users u ON u.userid = o.userid
        LEFT JOIN order_items oi ON oi.orderid = o.orderid
        LEFT JOIN products p ON p.product_id = oi.product_id
        WHERE h.userid = %s
        ORDER BY o.order_date DESC, o.orderid DESC, oi.order_item_id
        """,
        (userid,),
    )

    orders = {}
    for row in cursor.fetchall():
        order_id = row["order_id"]
        if order_id not in orders:
            status = str(row["status"] or "pending").lower()
            created_at = row["created_at"]
            orders[order_id] = {
                "order_id": order_id,
                "bill_id": row["bill_id"],
                "bill_status": row["bill_status"] or "open",
                "payment_status": row["payment_status"] or "unpaid",
                "hotel_id": row["hotel_id"],
                "gst_rate": Decimal(str(row["gst_rate"] or 0)),
                "cgst": Decimal(str(row["cgst"] or 0)),
                "sgst": Decimal(str(row["sgst"] or 0)),
                "igst": Decimal(str(row["igst"] or 0)),
                "hotel_name": row["hotel_name"],
                "hotel_gstin": row["hotel_gstin"],
                "hotel_address": ", ".join(
                    part for part in (
                        row["hotel_address"],
                        row["hotel_city"],
                        row["hotel_state"],
                    ) if part
                ),
                "status": status,
                "status_label": ORDER_STATUSES.get(status, status),
                "table_number": row["table_number"],
                "customer_name": row["customer_name"] or "ग्राहक",
                "customer_initial": str(row["customer_name"] or "G")[:1],
                "customer_phone": row["customer_phone"] or "—",
                "customer_address": row["customer_address"] or "—",
                "items": [],
                "total": Decimal(str(row["delivery_charge"] or 0)),
                "created_at": (
                    created_at.strftime("%d %b %Y, %I:%M %p")
                    if hasattr(created_at, "strftime")
                    else str(created_at or "")
                ),
            }

        if row["item_id"] is not None:
            quantity = int(row["qty"])
            price = Decimal(str(row["item_price"] or 0))
            orders[order_id]["items"].append({
                "marathi_name": row["marathi_name"] or "हटवलेला पदार्थ",
                "qty": quantity,
                "price": price,
            })
            orders[order_id]["total"] += price * quantity

    bill_totals = {}
    bill_taxable = {}
    bill_cgst = {}
    bill_sgst = {}
    bill_igst = {}
    bill_items = {}
    for order in orders.values():
        bill_id = order["bill_id"] or order["order_id"]
        bill_totals[bill_id] = bill_totals.get(bill_id, Decimal("0.00")) + order["total"]
        tax_total = order["cgst"] + order["sgst"] + order["igst"]
        bill_taxable[bill_id] = bill_taxable.get(bill_id, Decimal("0.00")) + order["total"] - tax_total
        bill_cgst[bill_id] = bill_cgst.get(bill_id, Decimal("0.00")) + order["cgst"]
        bill_sgst[bill_id] = bill_sgst.get(bill_id, Decimal("0.00")) + order["sgst"]
        bill_igst[bill_id] = bill_igst.get(bill_id, Decimal("0.00")) + order["igst"]
        lines = bill_items.setdefault(bill_id, {})
        for item in order["items"]:
            line_key = (item["marathi_name"], item["price"])
            if line_key not in lines:
                lines[line_key] = {
                    "marathi_name": item["marathi_name"],
                    "price": item["price"],
                    "qty": 0,
                }
            lines[line_key]["qty"] += item["qty"]
    for order in orders.values():
        bill_id = order["bill_id"] or order["order_id"]
        order["bill_total"] = bill_totals[bill_id]
        order["bill_taxable"] = bill_taxable[bill_id]
        order["bill_cgst"] = bill_cgst[bill_id]
        order["bill_sgst"] = bill_sgst[bill_id]
        order["bill_igst"] = bill_igst[bill_id]
        order["bill_items"] = list(bill_items[bill_id].values())

    return list(orders.values())


def view_food():
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            """
            SELECT hotel_id, hotel_name
            FROM hotels
            WHERE userid = %s
            ORDER BY hotel_name
            """,
            (userid,),
        )
        hotels = cursor.fetchall()

        cursor.execute(
            """
            SELECT category_id, category_name, marathi_name
            FROM categories
            ORDER BY category_id
            """
        )
        categories = cursor.fetchall()

        cursor.execute(
            """
            SELECT
                p.product_id,
                p.hotel_id,
                h.hotel_name,
                p.category_id,
                c.category_name,
                p.product_name,
                p.marathi_name,
                p.calories,
                p.price,
                p.product_desc,
                p.image
            FROM products p
            JOIN hotels h ON h.hotel_id = p.hotel_id
            JOIN categories c ON c.category_id = p.category_id
            WHERE h.userid = %s
            ORDER BY p.created_at DESC, p.product_id DESC
            """,
            (userid,),
        )
        foods = cursor.fetchall()
        for food in foods:
            food["available"] = True

        all_orders = track_orders(cursor, userid)
        unpaid_order_count = sum(
            order["payment_status"] != "paid" for order in all_orders
        )
        order_search = request.args.get("order_search", "").strip()
        orders = (
            [order for order in all_orders if _matches_order_search(order, order_search)]
            if order_search else all_orders
        )
        return render_template(
            "food.html",
            hotels=hotels,
            categories=categories,
            foods=foods,
            orders=orders,
            order_search=order_search,
            unpaid_order_count=unpaid_order_count,
        )
    except mysql.connector.Error:
        current_app.logger.exception("Unable to load food management page")
        return render_template(
            "error.html",
            error_message="फूड व्यवस्थापन माहिती लोड करता आली नाही. कृपया पुन्हा प्रयत्न करा.",
        ), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def _product_values(data):
    product_name = str(data.get("product_name") or "").strip()
    marathi_name = str(data.get("marathi_name") or "").strip()
    calories = str(data.get("calories") or "").strip()
    product_desc = str(data.get("product_desc") or "").strip()
    image = str(data.get("image") or "").strip()

    if not product_name or not marathi_name:
        return None, "पदार्थाचे इंग्रजी आणि मराठी नाव आवश्यक आहे."
    if any(len(value) > 255 for value in (product_name, marathi_name, calories, product_desc, image)):
        return None, "प्रत्येक मजकूर 255 अक्षरांपेक्षा कमी असावा."

    try:
        category_id = int(data.get("category_id") or "")
        hotel_id = int(data.get("hotel_id") or "")
        price = Decimal(str(data.get("price") or ""))
    except (TypeError, ValueError, InvalidOperation):
        return None, "श्रेणी, हॉटेल आणि किंमत योग्यरित्या भरा."

    if category_id < 1 or hotel_id < 1 or not price.is_finite() or price <= 0 or price >= Decimal("100000000"):
        return None, "वैध श्रेणी, हॉटेल आणि किंमत निवडा."

    if image:
        try:
            parsed_image = urlsplit(image)
        except ValueError:
            return None, "इमेजसाठी वैध HTTP किंवा HTTPS URL द्या."
        if parsed_image.scheme not in ("http", "https") or not parsed_image.netloc:
            return None, "इमेजसाठी वैध HTTP किंवा HTTPS URL द्या."

    return {
        "product_name": product_name,
        "marathi_name": marathi_name,
        "category_id": category_id,
        "hotel_id": hotel_id,
        "price": price,
        "calories": calories or None,
        "product_desc": product_desc or None,
        "image": image or None,
    }, None


def _save_product(product_id=None):
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    data = request.get_json(silent=True) or request.form
    if not hasattr(data, "get"):
        flash("पदार्थाची माहिती अवैध आहे.", "error")
        return redirect(_food_page_url())
    values, error = _product_values(data)
    if error:
        flash(error, "error")
        return redirect(_food_page_url())

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            "SELECT hotel_id FROM hotels WHERE hotel_id = %s AND userid = %s",
            (values["hotel_id"], userid),
        )
        if not cursor.fetchone():
            flash("हे हॉटेल तुमच्या खात्यात उपलब्ध नाही.", "error")
            return redirect(_food_page_url())

        cursor.execute(
            "SELECT category_id FROM categories WHERE category_id = %s",
            (values["category_id"],),
        )
        if not cursor.fetchone():
            flash("निवडलेली श्रेणी उपलब्ध नाही.", "error")
            return redirect(_food_page_url())

        if product_id is None:
            cursor.execute(
                """
                INSERT INTO products (
                    hotel_id, category_id, product_name, marathi_name,
                    calories, price, product_desc, image
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    values["hotel_id"], values["category_id"],
                    values["product_name"], values["marathi_name"],
                    values["calories"], values["price"],
                    values["product_desc"], values["image"],
                ),
            )
            message = "पदार्थ यशस्वीरित्या जोडला."
        else:
            cursor.execute(
                """
                SELECT p.product_id
                FROM products p
                JOIN hotels h ON h.hotel_id = p.hotel_id
                WHERE p.product_id = %s AND h.userid = %s
                """,
                (product_id, userid),
            )
            if not cursor.fetchone():
                flash("पदार्थ सापडला नाही किंवा तो तुमच्या हॉटेलचा नाही.", "error")
                return redirect(_food_page_url())

            cursor.execute(
                """
                UPDATE products
                SET hotel_id = %s,
                    category_id = %s,
                    product_name = %s,
                    marathi_name = %s,
                    calories = %s,
                    price = %s,
                    product_desc = %s,
                    image = %s
                WHERE product_id = %s
                """,
                (
                    values["hotel_id"], values["category_id"],
                    values["product_name"], values["marathi_name"],
                    values["calories"], values["price"],
                    values["product_desc"], values["image"],
                    product_id,
                ),
            )
            message = "पदार्थ यशस्वीरित्या अपडेट केला."

        conn.commit()
        flash(message, "success")
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        current_app.logger.exception("Unable to save food product")
        flash("पदार्थ जतन करता आला नाही. कृपया पुन्हा प्रयत्न करा.", "error")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    return redirect(_food_page_url())


def food_add():
    return _save_product()


def food_edit(product_id):
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))
    try:
        product_id = int(product_id)
    except (TypeError, ValueError):
        flash("पदार्थाची माहिती अवैध आहे.", "error")
        return redirect(_food_page_url())
    return _save_product(product_id)


def food_delete():
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    try:
        product_id = int(request.form.get("product_id") or "")
    except ValueError:
        flash("पदार्थाची माहिती अवैध आहे.", "error")
        return redirect(_food_page_url())

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            """
            SELECT p.product_id
            FROM products p
            JOIN hotels h ON h.hotel_id = p.hotel_id
            WHERE p.product_id = %s AND h.userid = %s
            """,
            (product_id, userid),
        )
        if not cursor.fetchone():
            flash("पदार्थ सापडला नाही किंवा तो तुमच्या हॉटेलचा नाही.", "error")
            return redirect(_food_page_url())

        cursor.execute(
            "SELECT order_item_id FROM order_items WHERE product_id = %s LIMIT 1",
            (product_id,),
        )
        if cursor.fetchone():
            flash("ऑर्डरमध्ये असलेला पदार्थ हटवता येत नाही. त्याऐवजी संपादन करा.", "error")
            return redirect(_food_page_url())

        cursor.execute(
            "SELECT rating_id FROM ratings WHERE product_id = %s LIMIT 1",
            (product_id,),
        )
        if cursor.fetchone():
            flash("रेटिंग असलेला पदार्थ हटवता येत नाही. त्याऐवजी संपादन करा.", "error")
            return redirect(_food_page_url())

        cursor.execute(
            """
            DELETE p
            FROM products p
            JOIN hotels h ON h.hotel_id = p.hotel_id
            WHERE p.product_id = %s AND h.userid = %s
            """,
            (product_id, userid),
        )
        conn.commit()
        flash("पदार्थ हटवला.", "success")
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        current_app.logger.exception("Unable to delete food product")
        flash("पदार्थ हटवता आला नाही. कृपया पुन्हा प्रयत्न करा.", "error")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    return redirect(_food_page_url())


def update_order_status(order_id):
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    status = str(request.form.get("status") or "").strip().lower()
    if status not in ORDER_STATUSES:
        flash("ऑर्डरची स्थिती अवैध आहे.", "error")
        return redirect(_food_orders_url())

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            """
            SELECT o.orderid, o.bill_status
            FROM orders o
            JOIN hotels h ON h.hotel_id = o.hotel_id
            WHERE o.orderid = %s AND h.userid = %s
            """,
            (order_id, userid),
        )
        existing_order = cursor.fetchone()
        if not existing_order:
            flash("ऑर्डर सापडली नाही किंवा ती तुमच्या हॉटेलची नाही.", "error")
            return redirect(_food_orders_url())
        if existing_order["bill_status"] == "closed":
            flash("बंद केलेल्या बिलातील ऑर्डर बदलता येत नाही.", "error")
            return redirect(_food_orders_url())

        cursor.execute(
            "UPDATE orders SET order_status = %s WHERE orderid = %s",
            (status, order_id),
        )
        conn.commit()
        flash("ऑर्डरची स्थिती अपडेट केली.", "success")
    except mysql.connector.Error:
        if conn:
            conn.rollback()
        current_app.logger.exception("Unable to update order status")
        flash("ऑर्डर अपडेट करता आली नाही. कृपया पुन्हा प्रयत्न करा.", "error")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    return redirect(_food_orders_url())

