import re

import mysql.connector
from flask import current_app, jsonify, request, session

from connection import get_db


OWNER_PROFILE_QUERY = """
    SELECT
        u.userid AS email,
        u.firstname AS firstname,
        u.lastname AS lastname,
        CONCAT(u.firstname, ' ', u.lastname) AS name,
        LEFT(u.firstname, 1) AS initials,
        u.mobile AS phone,
        u.address AS address,
        u.created_at AS member_since,
        COUNT(DISTINCT h.hotel_id) AS hotel_count,
        MIN(h.hotel_id) AS hotel_id,
        MIN(h.hotel_name) AS hotel_name,
        COALESCE(r.rating, 0) AS rating,
        COALESCE(o.total_orders, 0) AS total_orders
    FROM users u
    LEFT JOIN hotels h
        ON h.userid = u.userid
    LEFT JOIN (
        SELECT
            h.userid,
            ROUND(AVG(hr.rating), 1) AS rating
        FROM hotels h
        JOIN hotel_ratings hr
            ON hr.hotel_id = h.hotel_id
        GROUP BY h.userid
    ) r
        ON r.userid = u.userid
    LEFT JOIN (
        SELECT h.userid, COUNT(o.orderid) AS total_orders
        FROM hotels h
        LEFT JOIN orders o
            ON o.hotel_id = h.hotel_id
        GROUP BY h.userid
    ) o
        ON o.userid = u.userid
    WHERE u.userid = %s
    GROUP BY
        u.userid, u.firstname, u.lastname, u.mobile,
        u.address, u.created_at, r.rating, o.total_orders
"""


def get_owner_profile():
    userid = session.get("userid")
    if not userid:
        return None, []

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(OWNER_PROFILE_QUERY, (userid,))
        owner = cursor.fetchone()
        cursor.execute(
            """
            SELECT
                hotel_id AS id,
                hotel_name AS name,
                city AS location,
                token,
                'active' AS status
            FROM hotels
            WHERE userid = %s
            ORDER BY created_at DESC
            """,
            (userid,),
        )
        hotels = cursor.fetchall()
        return owner, hotels
    finally:
        try:
            if cursor:
                cursor.close()
        finally:
            if conn:
                conn.close()


def update_owner_profile():
    if str(session.get("role") or "").lower() not in ("owner", "admin"):
        return jsonify({"success": False, "message": "कृपया मालक म्हणून लॉगिन करा."}), 401

    userid = session.get("userid")
    data = request.get_json(silent=True)
    if data is None:
        data = request.form
    if not userid or not hasattr(data, "get"):
        return jsonify({"success": False, "message": "प्रोफाइल माहिती अवैध आहे."}), 400

    firstname = str(data.get("firstname") or "").strip()
    lastname = str(data.get("lastname") or "").strip()
    mobile = str(data.get("mobile") or "").strip()
    address = str(data.get("address") or "").strip()

    if not firstname or not lastname:
        return jsonify({"success": False, "message": "पहिले आणि आडनाव आवश्यक आहे."}), 400
    if len(firstname) > 255 or len(lastname) > 255 or len(address) > 255:
        return jsonify({"success": False, "message": "नाव किंवा पत्ता खूप मोठा आहे."}), 400
    if mobile and not re.fullmatch(r"[0-9]{10}", mobile):
        return jsonify({"success": False, "message": "मोबाइल नंबर 10 अंकी असावा."}), 400

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute("SELECT userid FROM users WHERE userid = %s", (userid,))
        if not cursor.fetchone():
            return jsonify({"success": False, "message": "वापरकर्ता सापडला नाही."}), 404

        if mobile:
            cursor.execute(
                "SELECT userid FROM users WHERE mobile = %s AND userid <> %s LIMIT 1",
                (mobile, userid),
            )
            if cursor.fetchone():
                return jsonify({"success": False, "message": "हा मोबाइल नंबर आधीच वापरात आहे."}), 409

        cursor.execute(
            """
            UPDATE users
            SET firstname = %s, lastname = %s, mobile = %s, address = %s
            WHERE userid = %s
            """,
            (firstname, lastname, mobile or None, address, userid),
        )
        conn.commit()
        session["firstname"] = firstname
        session["lastname"] = lastname
        return jsonify({
            "success": True,
            "message": "प्रोफाइल यशस्वीरित्या अपडेट झाले.",
            "owner": {
                "firstname": firstname,
                "lastname": lastname,
                "name": f"{firstname} {lastname}",
                "initials": f"{firstname[:1]}{lastname[:1]}".upper(),
                "email": userid,
                "phone": mobile,
                "address": address,
            },
        })
    except mysql.connector.Error:
        if conn:
            try:
                conn.rollback()
            except mysql.connector.Error:
                current_app.logger.exception("Unable to roll back profile update")
        current_app.logger.exception("Unable to update owner profile")
        return jsonify({"success": False, "message": "प्रोफाइल अपडेट करता आले नाही. पुन्हा प्रयत्न करा."}), 500
    finally:
        try:
            if cursor:
                cursor.close()
        finally:
            if conn:
                conn.close()