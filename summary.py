from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

import mysql.connector
from flask import current_app, redirect, render_template, request, session, url_for

from connection import get_db


_STATUSES = {
    "pending": "प्रलंबित",
    "preparing": "तयार होत आहे",
    "out": "डिलिव्हरीसाठी निघाले",
    "delivered": "डिलिव्हर झाले",
    "cancelled": "रद्द",
}
_CHART_COLORS = ("#e67e22", "#4dabf7", "#f1c40f", "#a78bfa")


def _owner_userid():
    if str(session.get("role") or "").lower() not in ("owner", "admin"):
        return None
    userid = session.get("userid")
    return str(userid) if userid else None


def _decimal(value):
    return Decimal(str(value or 0))


def _percent_change(current, previous):
    if previous == 0:
        return Decimal("100.0") if current else Decimal("0.0")
    return (
        (current - previous) * Decimal("100") / previous
    ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def _empty_dashboard():
    statuses = [
        {"label": label, "count": 0, "percent": 0}
        for label in _STATUSES.values()
    ]
    points = []
    for index in range(7):
        x = round(10 + index * (380 / 6), 1)
        points.append({"x": x, "y": 125, "label": "", "revenue": 0})

    return {
        "stats": {
            "today_revenue": Decimal("0.00"),
            "revenue_delta": Decimal("0.0"),
            "today_orders": 0,
            "orders_delta": Decimal("0.0"),
            "avg_order": Decimal("0.00"),
            "avg_delta": Decimal("0.0"),
            "active_orders": 0,
            "pending_orders": 0,
            "preparing_orders": 0,
        },
        "trend": {
            "max": 0,
            "points": points,
            "line_path": "M " + " L ".join(f"{p['x']},{p['y']}" for p in points),
            "area_path": (
                "M " + " L ".join(f"{p['x']},{p['y']}" for p in points)
                + " L 390,140 L 10,140 Z"
            ),
        },
        "donut": {"total": 0, "seg1": 0, "seg2": 0, "seg3": 0, "items": []},
        "top_items": [],
        "status_breakdown": statuses,
        "recent_orders": [],
    }


def owner_summary():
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
        requested_hotel_id = request.args.get("hotel_id", type=int)
        selected_hotel = next(
            (
                hotel for hotel in hotels
                if hotel["hotel_id"] == requested_hotel_id
            ),
            hotels[0] if hotels else None,
        )
        data = _empty_dashboard()

        if selected_hotel:
            hotel_id = selected_hotel["hotel_id"]
            cursor.execute("SELECT CURDATE() AS today")
            today_value = cursor.fetchone()["today"]
            if isinstance(today_value, datetime):
                today = today_value.date()
            elif isinstance(today_value, date):
                today = today_value
            else:
                today = date.fromisoformat(str(today_value))
            yesterday = today - timedelta(days=1)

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
                    LEFT JOIN order_items oi ON oi.orderid = o.orderid
                    WHERE o.hotel_id = %s
                      AND o.order_date >= CURDATE() - INTERVAL 6 DAY
                      AND o.order_date < CURDATE() + INTERVAL 1 DAY
                    GROUP BY o.orderid, DATE(o.order_date), o.delivery_charge
                ) AS daily
                GROUP BY daily.order_day
                """,
                (hotel_id,),
            )
            daily_rows = cursor.fetchall()
            daily_totals = {
                str(row["order_day"])[:10]: {
                    "orders": int(row["order_count"] or 0),
                    "revenue": _decimal(row["revenue"]),
                }
                for row in daily_rows
            }
            today_data = daily_totals.get(today.isoformat(), {"orders": 0, "revenue": Decimal("0.00")})
            yesterday_data = daily_totals.get(
                yesterday.isoformat(),
                {"orders": 0, "revenue": Decimal("0.00")},
            )
            today_revenue = today_data["revenue"]
            yesterday_revenue = yesterday_data["revenue"]
            today_orders = today_data["orders"]
            yesterday_orders = yesterday_data["orders"]
            today_average = (
                today_revenue / today_orders if today_orders else Decimal("0.00")
            )
            yesterday_average = (
                yesterday_revenue / yesterday_orders
                if yesterday_orders else Decimal("0.00")
            )
            data["stats"].update({
                "today_revenue": today_revenue.quantize(Decimal("0.01")),
                "revenue_delta": _percent_change(today_revenue, yesterday_revenue),
                "today_orders": today_orders,
                "orders_delta": _percent_change(
                    Decimal(today_orders), Decimal(yesterday_orders)
                ),
                "avg_order": today_average.quantize(Decimal("0.01")),
                "avg_delta": _percent_change(today_average, yesterday_average),
            })

            trend_days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
            trend_values = [
                daily_totals.get(day.isoformat(), {"revenue": Decimal("0.00")})["revenue"]
                for day in trend_days
            ]
            trend_max = max(trend_values, default=Decimal("0.00"))
            points = []
            for index, (day, revenue) in enumerate(zip(trend_days, trend_values)):
                x = round(10 + index * (380 / 6), 1)
                y = (
                    round(125 - float(revenue / trend_max) * 105, 1)
                    if trend_max else 125
                )
                points.append({
                    "x": x,
                    "y": y,
                    "label": day.strftime("%d"),
                    "revenue": revenue.quantize(Decimal("0.01")),
                })
            data["trend"] = {
                "max": float(trend_max),
                "points": points,
                "line_path": "M " + " L ".join(
                    f"{point['x']},{point['y']}" for point in points
                ),
                "area_path": (
                    "M " + " L ".join(
                        f"{point['x']},{point['y']}" for point in points
                    ) + " L 390,140 L 10,140 Z"
                ),
            }

            cursor.execute(
                """
                SELECT LOWER(COALESCE(order_status, 'pending')) AS status,
                       COUNT(*) AS total
                FROM orders
                WHERE hotel_id = %s
                  AND order_date >= CURDATE()
                  AND order_date < CURDATE() + INTERVAL 1 DAY
                GROUP BY LOWER(COALESCE(order_status, 'pending'))
                """,
                (hotel_id,),
            )
            status_counts = {
                row["status"]: int(row["total"] or 0)
                for row in cursor.fetchall()
            }
            status_total = sum(status_counts.values())
            data["stats"].update({
                "pending_orders": status_counts.get("pending", 0),
                "preparing_orders": status_counts.get("preparing", 0),
                "active_orders": sum(
                    status_counts.get(status, 0)
                    for status in ("pending", "preparing", "out")
                ),
            })
            data["status_breakdown"] = [
                {
                    "label": label,
                    "count": status_counts.get(status, 0),
                    "percent": max(
                        3,
                        round(status_counts.get(status, 0) * 100 / status_total),
                    ) if status_counts.get(status, 0) and status_total else 0,
                }
                for status, label in _STATUSES.items()
            ]

            cursor.execute(
                """
                SELECT
                    COALESCE(NULLIF(c.marathi_name, ''), c.category_name) AS label,
                    SUM(oi.quantity) AS value
                FROM orders o
                JOIN order_items oi ON oi.orderid = o.orderid
                JOIN products p ON p.product_id = oi.product_id
                JOIN categories c ON c.category_id = p.category_id
                WHERE o.hotel_id = %s
                  AND o.order_date >= CURDATE()
                  AND o.order_date < CURDATE() + INTERVAL 1 DAY
                GROUP BY c.category_id, c.marathi_name, c.category_name
                ORDER BY value DESC, label
                """,
                (hotel_id,),
            )
            category_rows = cursor.fetchall()
            category_values = [
                {"label": row["label"], "value": int(row["value"] or 0)}
                for row in category_rows
            ]
            if len(category_values) > 3:
                category_values = category_values[:3] + [{
                    "label": "इतर",
                    "value": sum(item["value"] for item in category_values[3:]),
                }]
            donut_total = sum(item["value"] for item in category_values)
            donut_items = []
            for index, item in enumerate(category_values):
                donut_items.append({
                    **item,
                    "color": _CHART_COLORS[index],
                })
            cumulative = 0
            angles = []
            for item in category_values[:3]:
                cumulative += item["value"]
                angles.append(round(cumulative * 360 / donut_total, 1) if donut_total else 0)
            angles.extend([360] * (3 - len(angles)) if donut_total else [0] * (3 - len(angles)))
            data["donut"] = {
                "total": donut_total,
                "seg1": angles[0],
                "seg2": angles[1],
                "seg3": angles[2],
                "items": donut_items,
            }

            cursor.execute(
                """
                SELECT
                    COALESCE(NULLIF(p.marathi_name, ''), p.product_name) AS name,
                    SUM(oi.quantity) AS qty
                FROM orders o
                JOIN order_items oi ON oi.orderid = o.orderid
                JOIN products p ON p.product_id = oi.product_id
                WHERE o.hotel_id = %s
                  AND o.order_date >= CURDATE()
                  AND o.order_date < CURDATE() + INTERVAL 1 DAY
                GROUP BY p.product_id, p.marathi_name, p.product_name
                ORDER BY qty DESC, name
                LIMIT 5
                """,
                (hotel_id,),
            )
            top_rows = cursor.fetchall()
            max_quantity = max(
                (int(row["qty"] or 0) for row in top_rows),
                default=0,
            )
            data["top_items"] = [
                {
                    "name": row["name"],
                    "qty": int(row["qty"] or 0),
                    "percent": max(
                        8,
                        round(int(row["qty"] or 0) * 100 / max_quantity),
                    ) if max_quantity and int(row["qty"] or 0) else 0,
                }
                for row in top_rows
            ]

            cursor.execute(
                """
                SELECT
                    o.orderid AS order_id,
                    COALESCE(
                        NULLIF(o.customer_name, ''),
                        NULLIF(CONCAT_WS(' ', u.firstname, u.lastname), ''),
                        'ग्राहक'
                    ) AS customer_name,
                    LOWER(COALESCE(o.order_status, 'pending')) AS status,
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
                        '—'
                    ) AS items_summary
                FROM orders o
                LEFT JOIN users u ON u.userid = o.userid
                LEFT JOIN order_items oi ON oi.orderid = o.orderid
                LEFT JOIN products p ON p.product_id = oi.product_id
                WHERE o.hotel_id = %s
                GROUP BY
                    o.orderid, o.customer_name, u.firstname, u.lastname,
                    o.order_status, o.delivery_charge, o.order_date
                ORDER BY o.order_date DESC, o.orderid DESC
                LIMIT 10
                """,
                (hotel_id,),
            )
            data["recent_orders"] = []
            for row in cursor.fetchall():
                status = row["status"]
                customer_name = row["customer_name"] or "ग्राहक"
                data["recent_orders"].append({
                    "initial": customer_name[:1],
                    "customer_name": customer_name,
                    "order_id": row["order_id"],
                    "items_summary": row["items_summary"] or "—",
                    "status": status,
                    "status_label": _STATUSES.get(status, status),
                    "total": _decimal(row["total"]).quantize(Decimal("0.01")),
                })

        return render_template(
            "summary.html",
            hotels=hotels,
            selected_hotel_id=selected_hotel["hotel_id"] if selected_hotel else None,
            **data,
        )
    except mysql.connector.Error:
        current_app.logger.exception("Unable to load owner summary dashboard")
        return render_template(
            "error.html",
            error_message="डॅशबोर्ड माहिती लोड करता आली नाही. कृपया पुन्हा प्रयत्न करा.",
        ), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()
