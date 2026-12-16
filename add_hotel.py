from flask import Blueprint, flash, render_template, request, session, redirect, url_for, jsonify
import mysql.connector
import logging
import re
from connection import get_db

add_hotel_bp = Blueprint("add_hotel", __name__)

def add_hotel():
    if str(session.get("role") or "").lower() not in ("owner", "admin"):
        if request.is_json:
            return jsonify({"success": False, "message": "कृपया लॉगिन करा."}), 401
        return redirect(url_for("signin"))

    userid = session.get("userid")
    if not userid:
        if request.is_json:
            return jsonify({"success": False, "message": "वापरकर्ता सत्र सापडले नाही."}), 401
        return redirect(url_for("signin"))

    if request.method == "GET":
        firstname = str(session.get("firstname") or "हॉटेल मालक")
        lastname = str(session.get("lastname") or "")
        name = f"{firstname} {lastname}".strip()
        return render_template(
            "add_hotel.html",
            site_name="स्वाद हॉटेल",
            owner={"name": name, "initials": firstname[:1]},
        )

    data = request.get_json(silent=True) or request.form
    required_fields = (
        "hotel_name",
        "gstno",
        "address",
        "street",
        "landmark",
        "city",
        "state",
        "pincode",
        "gmaplink",
    )
    values = {field: str(data.get(field) or "").strip() for field in required_fields}
    missing = [field for field, value in values.items() if not value]

    if missing:
        return jsonify({"success": False, "message": "कृपया सर्व आवश्यक माहिती भरा."}), 400
    if len(values["gstno"]) != 15:
        return jsonify({"success": False, "message": "GST नंबर 15 अक्षरांचा असावा."}), 400
    if not re.fullmatch(r"[0-9]{6}", values["pincode"]):
        return jsonify({"success": False, "message": "कृपया वैध 6-अंकी पिनकोड भरा."}), 400
    if not re.match(r"https?://", values["gmaplink"], re.I):
        return jsonify({"success": False, "message": "कृपया वैध Google Maps लिंक भरा."}), 400

    conn = cursor = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            "SELECT hotel_id FROM hotels WHERE gstno = %s",
            (values["gstno"].upper(),),
        )
        if cursor.fetchone():
            return jsonify({"success": False, "message": "हा GST नंबर आधीच नोंदणीकृत आहे."}), 409

        cursor.execute(
            """
            INSERT INTO hotels (
                hotel_name, gstno, address, street, landmark,
                city, state, pincode, gmaplink, userid
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                values["hotel_name"],
                values["gstno"].upper(),
                values["address"],
                values["street"],
                values["landmark"],
                values["city"],
                values["state"],
                int(values["pincode"]),
                values["gmaplink"],
                userid,
            ),
        )
        hotel_id = cursor.lastrowid
        session["active_hotel_id"] = hotel_id
        token = (str(hotel_id) + str(userid)[:4]).encode("utf-8").hex()
        cursor.execute("update hotels set token=%s where hotel_id=%s", (token, hotel_id))
        conn.commit()
        return jsonify({
            "success": True,
            "message": "हॉटेल यशस्वीरित्या जोडले.",
            "hotel_id": hotel_id,
            "redirect": url_for("owner_profile"),
        }), 201
    except mysql.connector.Error:
        try:
            if conn:
                conn.rollback()
        except mysql.connector.Error:
            logging.getLogger(__name__).exception("Failed to roll back hotel creation")
        return jsonify({
            "success": False,
            "message": "हॉटेल जोडता आले नाही. कृपया पुन्हा प्रयत्न करा.",
        }), 500
    finally:
        try:
            if cursor:
                cursor.close()
        finally:
            if conn:
                conn.close()


def delete_hotel(hotel_id):
    wants_json = request.accept_mimetypes.best == "application/json"
    if str(session.get("role") or "").lower() not in ("owner", "admin"):
        if wants_json:
            return jsonify({"success": False, "message": "कृपया लॉगिन करा."}), 401
        return redirect(url_for("signin"))

    userid = session.get("userid")
    if not userid:
        if wants_json:
            return jsonify({"success": False, "message": "वापरकर्ता सत्र सापडले नाही."}), 401
        return redirect(url_for("signin"))

    conn = cursor = None
    deleted = False
    message = ""
    status_code = 200
    try:
        conn, cursor = get_db()
        cursor.execute(
            "DELETE FROM hotels WHERE hotel_id = %s AND userid = %s",
            (hotel_id, userid),
        )
        deleted = cursor.rowcount
        conn.commit()

        if deleted:
            if str(session.get("active_hotel_id")) == str(hotel_id):
                session.pop("active_hotel_id", None)
            message = "हॉटेल हटवले."
            if not wants_json:
                flash(message, "success")
        else:
            message = "हॉटेल सापडले नाही किंवा हटवण्याची परवानगी नाही."
            status_code = 404
            if not wants_json:
                flash(message, "error")
    except mysql.connector.Error:
        if conn:
            try:
                conn.rollback()
            except mysql.connector.Error:
                logging.getLogger(__name__).exception("Failed to roll back hotel deletion")
        message = "हॉटेल हटवता आले नाही. पुन्हा प्रयत्न करा."
        status_code = 500
        if not wants_json:
            flash(message, "error")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    if wants_json:
        return jsonify({"success": bool(deleted), "message": message}), status_code
    return redirect(url_for("owner_profile"))