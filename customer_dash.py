from flask import Flask, render_template, session
from connection import get_db
from orders import ensure_device_id

app = Flask(__name__)

USER_PROFILE = {
    "name": "Guest",
    "initial": "G",
    "email": "guest@example.com",
    "phone": "+91 0000000000",
    "address": "xxxxx xxxxx xxxxx xxxx xxxxx",
    "memberSince": "xxxx xxxx",
    "totalOrders": 'xx',
    "isGuest": True,
}

def customer_dashboard(token=None, table_number=None):
    if table_number is not None and not 1 <= table_number <= 30:
        return render_template(
            "error.html",
            error_message="टेबल क्रमांक 1 ते 30 दरम्यान असावा.",
        ), 404

    device_id = ensure_device_id()
    try:
        conn, cursor = get_db()
        if 'userid' not in session:
            session['userid'] = 'Guest'
        if conn:
            print("Database connection established successfully.")
        else:
            print("Failed to establish database connection.")
    except Exception:
        return render_template("error.html", error_message=str("Something went Wrong! Please try again later."))
    
    if token:
        cursor.execute(
            "SELECT hotel_id, city, hotel_name, token FROM hotels WHERE token = %s",
            (token,),
        )
        hotel = cursor.fetchone()
        if not hotel:
            cursor.close()
            conn.close()
            return render_template(
                "error.html",
                error_message="हॉटेल लिंक अवैध आहे किंवा हॉटेल उपलब्ध नाही.",
            ), 404
        hotel_details = [hotel]
    else:
        cursor.execute(
            "SELECT hotel_id, city, hotel_name, token FROM hotels WHERE userid = %s",
            (session['userid'],),
        )
        hotel_details = cursor.fetchall()
    hotel_id = hotel_details[0]["hotel_id"] if hotel_details else None
    hotel_token = hotel_details[0]["token"] if hotel_details else None
    if table_number is not None and hotel_id is not None:
        table_context = session.get("table_order_context") or {}
        if (
            table_context.get("hotel_id") != hotel_id
            or table_context.get("table_number") != table_number
        ):
            session["table_order_context"] = {
                "hotel_id": hotel_id,
                "table_number": table_number,
            }
    else:
        session.pop("table_order_context", None)

    cursor.execute("select category_name as filter,marathi_name as name,icon as icon from categories")
    categories = cursor.fetchall()
    cursor.execute(
        """
        SELECT
            u.firstname AS name,
            LEFT(u.firstname, 1) AS initial,
            u.mobile AS phone,
            u.address AS address,
            u.created_at AS memberSince,
            COUNT(DISTINCT o.orderid) AS totalOrders
        FROM users u
        LEFT JOIN orders o
            ON o.userid = u.userid
        WHERE u.userid = %s
        GROUP BY u.userid, u.firstname, u.mobile, u.address, u.created_at
        """,
        (session['userid'],),
    )
    user_details = cursor.fetchall()
    cursor.execute(
        """
        SELECT
            p.product_id AS id,
            p.product_name AS name,
            c.category_name AS type,
            c.marathi_name AS typeLabel,
            p.calories,
            p.price,
            COALESCE(ROUND(AVG(r.rating), 1), 0) AS rating,
            COALESCE(p.product_desc, '') AS `desc`
        FROM products p
        JOIN categories c ON p.category_id = c.category_id
        JOIN hotels h ON p.hotel_id = h.hotel_id
        LEFT JOIN ratings r
            ON r.product_id = p.product_id
            AND r.hotel_id = p.hotel_id
        WHERE p.hotel_id = %s
        GROUP BY
            p.product_id, p.product_name, c.category_name,
            c.marathi_name, p.calories, p.price, p.product_desc
        """,
        (hotel_id,),
    )
    products = cursor.fetchall()
    orders = []
    if hotel_id:
        cursor.execute(
            """
            SELECT
                CONCAT('ORD-', LPAD(o.orderid, 6, '0')) AS id,
                o.bill_id AS billId,
                o.bill_status AS billStatus,
                o.payment_status AS paymentStatus,
                o.gst_rate AS gstRate,
                o.cgst AS cgst,
                o.sgst AS sgst,
                o.igst AS igst,
                GROUP_CONCAT(
                    CONCAT(p.product_name, ' × ', oi.quantity)
                    ORDER BY oi.order_item_id
                    SEPARATOR ', '
                ) AS items,
                SUM(oi.quantity * oi.price) + COALESCE(o.delivery_charge, 0) AS total,
                o.order_status AS status,
                o.order_date AS orderDate,
                o.table_number,
                o.delivery_charge AS deliveryCharge,
                h.hotel_name AS hotelName,
                h.gstno AS hotelGstin,
                h.address AS hotelAddress,
                h.city AS hotelCity,
                h.state AS hotelState,
                COALESCE(hotel_ratings.rating, 0) AS hotelRating,
                COALESCE(product_ratings.rating, 0) AS productRating
            FROM orders o
            LEFT JOIN users u ON o.userid = u.userid
            JOIN hotels h ON o.hotel_id = h.hotel_id
            JOIN order_items oi ON oi.orderid = o.orderid
            JOIN products p ON oi.product_id = p.product_id
            JOIN categories c ON p.category_id = c.category_id
            LEFT JOIN (
                SELECT hotel_id, userid, ROUND(AVG(rating), 1) AS rating
                FROM hotel_ratings
                GROUP BY hotel_id, userid
            ) AS hotel_ratings
                ON hotel_ratings.hotel_id = o.hotel_id
                AND hotel_ratings.userid = o.userid
            LEFT JOIN (
                SELECT userid, ROUND(AVG(rating), 1) AS rating
                FROM ratings
                GROUP BY userid
            ) AS product_ratings
                ON product_ratings.userid = o.userid
            WHERE o.hotel_id = %s
              AND o.device_id = %s
              AND o.customer_phone = %s
            GROUP BY
                o.orderid, o.bill_id, o.bill_status,
                o.payment_status,
                o.gst_rate, o.cgst, o.sgst, o.igst,
                o.order_status, o.order_date,
                o.table_number, o.delivery_charge,
                h.hotel_name, h.gstno, h.address, h.city, h.state,
                hotel_ratings.rating, product_ratings.rating
            ORDER BY o.order_date DESC
            """,
            (
                hotel_id,
                device_id,
                session.get("device_customer_phone", ""),
            ),
        )
        order_rows = cursor.fetchall()

        status_labels = {
            "delivered": "डिलिव्हर झाले",
            "preparing": "तयार होत आहे",
            "out": "डिलिव्हरीसाठी निघाले",
            "cancelled": "रद्द केले",
            "pending": "प्रलंबित",
        }
        bill_orders = {}
        status_priority = {
            "pending": 0,
            "preparing": 1,
            "out": 2,
            "delivered": 3,
            "cancelled": 4,
        }
        for order in order_rows:
            order_date = order["orderDate"]
            date_label = (
                order_date.strftime("%d %B %Y")
                if hasattr(order_date, "strftime")
                else str(order_date)
            )
            status = str(order["status"] or "pending").lower()
            bill_id = order["billId"] or order["id"]
            gross_total = float(order["total"] or 0)
            cgst = float(order["cgst"] or 0)
            sgst = float(order["sgst"] or 0)
            igst = float(order["igst"] or 0)
            if bill_id not in bill_orders:
                try:
                    bill_label = f"BILL-{int(bill_id):06d}"
                except (TypeError, ValueError):
                    bill_label = str(bill_id)
                bill_orders[bill_id] = {
                    "id": bill_label,
                    "items": order["items"] or "",
                    "total": float(order["total"] or 0),
                    "taxable": round(gross_total - cgst - sgst - igst, 2),
                    "cgst": cgst,
                    "sgst": sgst,
                    "igst": igst,
                    "gstRate": float(order["gstRate"] or 0),
                    "deliveryCharge": float(order["deliveryCharge"] or 0),
                    "hotelName": order["hotelName"],
                    "hotelGstin": order["hotelGstin"],
                    "hotelAddress": ", ".join(
                        part for part in (
                            order["hotelAddress"],
                            order["hotelCity"],
                            order["hotelState"],
                        ) if part
                    ),
                    "tableNumber": order["table_number"],
                    "billStatus": order["billStatus"],
                    "paymentStatus": order["paymentStatus"] or "unpaid",
                    "status": status,
                    "statusLabel": status_labels.get(status, status),
                    "date": date_label,
                }
            else:
                bill = bill_orders[bill_id]
                if order["items"]:
                    bill["items"] = ", ".join(filter(None, (bill["items"], order["items"])))
                bill["total"] += float(order["total"] or 0)
                bill["taxable"] += round(gross_total - cgst - sgst - igst, 2)
                bill["cgst"] += cgst
                bill["sgst"] += sgst
                bill["igst"] += igst
                bill["deliveryCharge"] += float(order["deliveryCharge"] or 0)
                bill["paymentStatus"] = order["paymentStatus"] or bill["paymentStatus"]
                if status_priority.get(status, 0) < status_priority.get(bill["status"], 0):
                    bill["status"] = status
                    bill["statusLabel"] = status_labels.get(status, status)
        orders = list(bill_orders.values())

    user_profile = dict(USER_PROFILE)
    user_profile["isGuest"] = session['userid'] == 'Guest'
    if user_details:
        user_profile.update({
            "name": user_details[0]["name"] or USER_PROFILE["name"],
            "initial": user_details[0]["initial"] or USER_PROFILE["initial"],
            "phone": user_details[0]["phone"] or USER_PROFILE["phone"],
            "address": user_details[0]["address"] or USER_PROFILE["address"],
            "memberSince": (
                user_details[0]["memberSince"].strftime("%d %B %Y")
                if hasattr(user_details[0]["memberSince"], "strftime")
                else str(user_details[0]["memberSince"] or USER_PROFILE["memberSince"])
            ),
            "totalOrders": user_details[0]["totalOrders"],
        })

    cursor.close()
    conn.close()
    return render_template(
        "customer_dash.html",
        site_name=hotel_details[0]["hotel_name"] if hotel_details else "हॉटेल व्यवस्थापन प्रणाली",
        location=hotel_details[0]["city"] if hotel_details else "Unknown",
        categories=categories,
        user_profile=user_profile,
        menu_items=products,
        order_history=orders,
        hotel_token=hotel_token,
        table_number=table_number,
        device_customer_name=session.get("device_customer_name", ""),
        device_customer_phone=session.get("device_customer_phone", ""))