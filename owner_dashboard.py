from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

import mysql.connector
from flask import current_app, redirect, render_template, session, url_for

from connection import get_db


_ORDER_LABELS = {
    "pending": "प्रलंबित",
    "preparing": "तयार होत आहे",
    "out": "डिलिव्हरीसाठी निघाले",
    "delivered": "डिलिव्हर झाले",
    "cancelled": "रद्द",
}
_ORDER_CLASSES = {
    "pending": "new",
    "preparing": "preparing",
    "out": "served",
    "delivered": "ready",
    "cancelled": "cancelled",
}


def _owner_userid():
    if str(session.get("role") or "").lower() not in ("owner", "admin"):
        return None
    userid = session.get("userid")
    return str(userid) if userid else None


def _trend(current, previous):
    if previous == 0:
        if current == 0:
            return "0%", "warn"
        return "नवीन", "warn"

    percent = (
        (current - previous) * Decimal("100") / previous
    ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    if percent > 0:
        return f"↑ {percent:.1f}%", ""
    if percent < 0:
        return f"↓ {abs(percent):.1f}%", "down"
    return "0%", "warn"


def owner_dashboard_page():
    userid = _owner_userid()
    if not userid:
        return redirect(url_for("signin"))

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            """
            SELECT firstname, lastname
            FROM users
            WHERE userid = %s
            """,
            (userid,),
        )
        owner_row = cursor.fetchone()
        if not owner_row:
            return redirect(url_for("signin"))

        first_name = str(owner_row["firstname"] or "").strip()
        last_name = str(owner_row["lastname"] or "").strip()
        owner_name = " ".join(part for part in (first_name, last_name) if part)
        initials = "".join(
            part[0] for part in (first_name, last_name) if part
        ).upper() or "HM"

        cursor.execute(
            """
            SELECT hotel_id, hotel_name, city, token
            FROM hotels
            WHERE userid = %s
            ORDER BY created_at DESC, hotel_id DESC
            """,
            (userid,),
        )
        hotels = cursor.fetchall()

        cursor.execute(
            """
            SELECT daily.order_day, COUNT(*) AS order_count,
                   SUM(daily.order_total) AS revenue
            FROM (
                SELECT
                    o.orderid,
                    DATE(o.order_date) AS order_day,
                    COALESCE(SUM(oi.quantity * oi.price), 0)
                        + COALESCE(o.delivery_charge, 0) AS order_total
                FROM orders o
                JOIN hotels h ON h.hotel_id = o.hotel_id
                LEFT JOIN order_items oi ON oi.orderid = o.orderid
                WHERE h.userid = %s
                  AND o.order_date >= CURDATE() - INTERVAL 1 DAY
                  AND o.order_date < CURDATE() + INTERVAL 1 DAY
                GROUP BY o.orderid, DATE(o.order_date), o.delivery_charge
            ) AS daily
            GROUP BY daily.order_day
            """,
            (userid,),
        )
        daily_rows = cursor.fetchall()
        daily = {
            str(row["order_day"])[:10]: {
                "orders": int(row["order_count"] or 0),
                "revenue": Decimal(str(row["revenue"] or 0)),
            }
            for row in daily_rows
        }
        cursor.execute("SELECT CURDATE() AS today")
        today_value = cursor.fetchone()["today"]
        if isinstance(today_value, datetime):
            today = today_value.date()
        elif isinstance(today_value, date):
            today = today_value
        else:
            today = date.fromisoformat(str(today_value))
        today_data = daily.get(today.isoformat(), {"orders": 0, "revenue": Decimal("0.00")})
        yesterday_data = daily.get(
            (today - date.resolution).isoformat(),
            {"orders": 0, "revenue": Decimal("0.00")},
        )

        cursor.execute(
            """
            SELECT COUNT(*) AS total_orders,
                   COALESCE(SUM(ticket.order_total), 0) AS total_sales
            FROM (
                SELECT
                    o.orderid,
                    COALESCE(SUM(oi.quantity * oi.price), 0)
                        + COALESCE(o.delivery_charge, 0) AS order_total
                FROM orders o
                JOIN hotels h ON h.hotel_id = o.hotel_id
                LEFT JOIN order_items oi ON oi.orderid = o.orderid
                WHERE h.userid = %s
                GROUP BY o.orderid, o.delivery_charge
            ) AS ticket
            """,
            (userid,),
        )
        lifetime = cursor.fetchone() or {}

        cursor.execute(
            """
            SELECT COUNT(*) AS unpaid_bills,
                   COALESCE(SUM(open_bill.bill_total), 0) AS unpaid_total
            FROM (
                SELECT
                    ticket.bill_id,
                    SUM(ticket.order_total) AS bill_total
                FROM (
                    SELECT
                        o.orderid,
                        COALESCE(o.bill_id, o.orderid) AS bill_id,
                        o.hotel_id,
                        COALESCE(SUM(oi.quantity * oi.price), 0)
                            + COALESCE(o.delivery_charge, 0) AS order_total
                    FROM orders o
                    JOIN hotels h ON h.hotel_id = o.hotel_id
                    LEFT JOIN order_items oi ON oi.orderid = o.orderid
                    WHERE h.userid = %s
                    GROUP BY
                        o.orderid, COALESCE(o.bill_id, o.orderid),
                        o.hotel_id, o.delivery_charge
                ) AS ticket
                JOIN orders root ON root.orderid = ticket.bill_id
                WHERE root.payment_status = 'unpaid'
                  AND root.bill_status = 'open'
                GROUP BY ticket.bill_id
            ) AS open_bill
            """,
            (userid,),
        )
        unpaid = cursor.fetchone() or {}

        cursor.execute(
            """
            SELECT
                o.orderid AS order_id,
                o.table_number,
                LOWER(COALESCE(o.order_status, 'pending')) AS status,
                o.payment_status,
                COALESCE(
                    NULLIF(o.customer_name, ''),
                    NULLIF(CONCAT_WS(' ', u.firstname, u.lastname), ''),
                    'ग्राहक'
                ) AS customer_name,
                COALESCE(SUM(oi.quantity * oi.price), 0)
                    + COALESCE(o.delivery_charge, 0) AS total,
                COALESCE(
                    GROUP_CONCAT(
                        CONCAT(
                            COALESCE(NULLIF(p.marathi_name, ''), p.product_name),
                            ' × ',
                            oi.quantity
                        )
                        ORDER BY oi.order_item_id
                        SEPARATOR ', '
                    ),
                    'पदार्थ तपशील नाही'
                ) AS items_summary
            FROM orders o
            JOIN hotels h ON h.hotel_id = o.hotel_id
            LEFT JOIN users u ON u.userid = o.userid
            LEFT JOIN order_items oi ON oi.orderid = o.orderid
            LEFT JOIN products p ON p.product_id = oi.product_id
            WHERE h.userid = %s
              AND LOWER(COALESCE(o.order_status, 'pending'))
                  IN ('pending', 'preparing', 'out')
            GROUP BY
                o.orderid, o.table_number, o.order_status,
                o.payment_status, o.customer_name,
                u.firstname, u.lastname, o.delivery_charge, o.order_date
            ORDER BY o.order_date DESC, o.orderid DESC
            LIMIT 5
            """,
            (userid,),
        )
        recent_rows = cursor.fetchall()
        food_orders = []
        for row in recent_rows:
            status = str(row["status"] or "pending").lower()
            food_orders.append({
                "id": f"#{row['order_id']}",
                "item": row["items_summary"] or "पदार्थ तपशील नाही",
                "table": (
                    f"टेबल {row['table_number']}"
                    if row["table_number"] else "डिलिव्हरी"
                ),
                "status": _ORDER_CLASSES.get(status, "new"),
                "status_label": _ORDER_LABELS.get(status, status),
                "customer_name": row["customer_name"] or "ग्राहक",
                "payment_status": row["payment_status"] or "unpaid",
                "total": Decimal(str(row["total"] or 0)).quantize(Decimal("0.01")),
            })

        orders_trend, orders_trend_class = _trend(
            Decimal(today_data["orders"]),
            Decimal(yesterday_data["orders"]),
        )
        stats = {
            "total_hotels": len(hotels),
            "today_orders": today_data["orders"],
            "orders_revenue": today_data["revenue"].quantize(Decimal("0.01")),
            "orders_trend": orders_trend,
            "orders_trend_class": orders_trend_class,
            "unpaid_bills": int(unpaid.get("unpaid_bills") or 0),
            "unpaid_total": Decimal(str(unpaid.get("unpaid_total") or 0)).quantize(
                Decimal("0.01")
            ),
            "total_orders": int(lifetime.get("total_orders") or 0),
            "total_revenue": Decimal(str(lifetime.get("total_sales") or 0)).quantize(
                Decimal("0.01")
            ),
        }
        return render_template(
            "owner_dash.html",
            site_name="स्वाद हॉटेल",
            today_date=today.strftime("%d %b %Y"),
            owner={"name": owner_name or "हॉटेल मालक", "initials": initials},
            stats=stats,
            hotels=hotels,
            food_orders=food_orders,
        )
    except mysql.connector.Error:
        current_app.logger.exception("Unable to load owner dashboard")
        return render_template(
            "error.html",
            error_message="डॅशबोर्ड माहिती लोड करता आली नाही. कृपया पुन्हा प्रयत्न करा.",
        ), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()
