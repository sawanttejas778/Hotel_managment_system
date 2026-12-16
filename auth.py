import os
import re
import secrets
import smtplib
import random
from datetime import datetime, timedelta
from email.message import EmailMessage

import bcrypt
from flask import jsonify, redirect, render_template, request, session, url_for, current_app

from connection import get_db


EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
MOBILE_PATTERN = re.compile(r"^[0-9+\s\-]{10,15}$")


def _payload():
    return request.get_json(silent=True) or request.form


def _normalize_mobile(value):
    digits = re.sub(r"\D", "", str(value or "").strip())
    return digits[-10:] if len(digits) >= 10 else digits


def _is_ajax():
    return request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest"


def _json_or_redirect(success, message, redirect_url, status=200):
    if _is_ajax():
        return jsonify({"success": success, "message": message, "redirect": redirect_url}), status
    if not success:
        return redirect(redirect_url)
    return redirect(redirect_url)


def login():
    if request.method == "GET":
        session.clear()
        return render_template("login.html")

    data = _payload()
    userid = str(data.get("email") or data.get("userid") or "").strip()
    mobile = _normalize_mobile(userid)
    password = str(data.get("password") or "")
    remember = data.get("remember") in (True, "1", 1, "true", "on")

    if not userid or not password:
        return _json_or_redirect(False, "कृपया सर्व माहिती भरा.", url_for("signin"), 400)

    try:
        conn, cursor = get_db()
        cursor.execute(
            "SELECT userid, password, firstname, lastname, mobile, role "
            "FROM users WHERE userid = %s OR mobile = %s",
            (userid, mobile),
        )
        user = cursor.fetchone()
    except Exception:
        return _json_or_redirect(False, "डेटाबेसशी संपर्क होऊ शकला नाही.", url_for("signin"), 500)
    finally:
        try:
            if "cursor" in locals():
                cursor.close()
        finally:
            if "conn" in locals():
                conn.close()

    if not user:
        return _json_or_redirect(False, "अवैध वापरकर्ता आयडी किंवा पासवर्ड.", url_for("signin"), 401)

    stored_password = str(user["password"] or "")
    password_matches = False
    if stored_password.startswith("$2"):
        try:
            password_matches = bcrypt.checkpw(password.encode("utf-8"), stored_password.encode("utf-8"))
        except ValueError:
            password_matches = False
    else:
        password_matches = secrets.compare_digest(password, stored_password)

    if not password_matches:
        return _json_or_redirect(False, "अवैध वापरकर्ता आयडी किंवा पासवर्ड.", url_for("signin"), 401)

    session.clear()
    session["userid"] = user["userid"]
    session["firstname"] = user["firstname"]
    session["lastname"] = user["lastname"]
    session["role"] = user["role"]
    session.permanent = remember

    if str(user["role"]).lower() in ("owner", "admin"):
        redirect_url = url_for("owner_dashboard")
    else:
        redirect_url = url_for("customer_dashboard")
    return _json_or_redirect(True, "लॉगिन यशस्वी.", redirect_url)


def signup():
    if request.method == "GET":
        return render_template("login.html")

    data = _payload()
    userid = str(data.get("email") or data.get("userid") or "").strip()
    password = str(data.get("password") or "")
    firstname = str(data.get("firstName") or data.get("firstname") or "").strip()
    lastname = str(data.get("lastName") or data.get("lastname") or "").strip()
    mobile = _normalize_mobile(data.get("phone") or data.get("mobile"))
    address = str(data.get("address") or "Not Given").strip()
    role = str(data.get("role") or "customer").strip().lower()

    if not userid or not EMAIL_PATTERN.match(userid):
        return _json_or_redirect(False, "कृपया वैध ईमेल प्रविष्ट करा.", url_for("create_account"), 400)
    if not firstname or not lastname:
        return _json_or_redirect(False, "कृपया नावाचे सर्व फील्ड भरा.", url_for("create_account"), 400)
    if not MOBILE_PATTERN.match(str(data.get("phone") or data.get("mobile") or "").strip()) or len(mobile) != 10:
        return _json_or_redirect(False, "कृपया वैध 10-अंकी मोबाइल नंबर प्रविष्ट करा.", url_for("create_account"), 400)
    if len(password) < 6:
        return _json_or_redirect(False, "पासवर्ड किमान 6 अक्षरांचा असावा.", url_for("create_account"), 400)
    if role not in ("customer", "owner", "admin"):
        role = "customer"

    try:
        conn, cursor = get_db()
        cursor.execute("SELECT userid FROM users WHERE userid = %s OR mobile = %s", (userid, mobile))
        if cursor.fetchone():
            return _json_or_redirect(False, "हे ईमेल किंवा मोबाइल आधीच नोंदणीकृत आहे.", url_for("create_account"), 409)
    except Exception as exc:
        if "conn" in locals():
            conn.rollback()
        current_app.logger.exception("Signup failed")
        return _json_or_redirect(False, "नोंदणी पूर्ण करता आली नाही.", url_for("create_account"), 500)
    finally:
        try:
            if "cursor" in locals():
                cursor.close()
        finally:
            if "conn" in locals():
                conn.close()

    otp = str(random.randint(100000, 999999))
    session["signup_pending"] = {
        "userid": userid,
        "password": password,
        "firstname": firstname,
        "lastname": lastname,
        "mobile": mobile,
        "address": address,
        "role": role,
        "otp": otp,
        "expires_at": (datetime.now() + timedelta(minutes=10)).isoformat(),
    }

    if not _send_signup_otp(userid, otp):
        session.pop("signup_pending", None)
        return _json_or_redirect(False, "OTP ईमेल पाठवता आला नाही. ईमेल सेवा तपासा.", url_for("create_account"), 503)

    if _is_ajax():
        return jsonify({
            "success": True,
            "otp_required": True,
            "message": "OTP तुमच्या ईमेलवर पाठवला.",
            "email": userid,
        }), 200
    return redirect(url_for("create_account"))


def _send_signup_otp(email, otp):
    email_address = os.getenv("EMAIL_ADDRESS")
    email_password = os.getenv("EMAIL_PASSWORD")
    smtp_server = os.getenv("SMTP_SERVER")
    smtp_port = os.getenv("SMTP_PORT")
    if not all((email_address, email_password, smtp_server, smtp_port)):
        return False

    message = EmailMessage()
    message["From"] = email_address
    message["To"] = email
    message["Subject"] = "Email Verification OTP"
    message.set_content(f"Your signup verification OTP is: {otp}\nThis OTP is valid for 10 minutes.")
    try:
        with smtplib.SMTP(smtp_server, int(smtp_port)) as server:
            server.starttls()
            server.login(email_address, email_password)
            server.send_message(message)
        return True
    except Exception:
        current_app.logger.exception("Signup OTP email failed")
        return False


def resend_signup_otp():
    pending = session.get("signup_pending")
    if not pending:
        return _json_or_redirect(False, "नवीन नोंदणी विनंती सुरू करा.", url_for("create_account"), 400)

    otp = str(random.randint(100000, 999999))
    pending["otp"] = otp
    pending["expires_at"] = (datetime.now() + timedelta(minutes=10)).isoformat()
    session["signup_pending"] = pending
    if not _send_signup_otp(pending["userid"], otp):
        return _json_or_redirect(False, "OTP पुन्हा पाठवता आला नाही.", url_for("create_account"), 503)
    return _json_or_redirect(True, "नवीन OTP पाठवला.", url_for("create_account"))


def verify_signup_otp():
    data = _payload()
    entered_otp = str(data.get("otp") or "").strip()
    pending = session.get("signup_pending")

    if not pending:
        return _json_or_redirect(False, "नोंदणी विनंती कालबाह्य झाली.", url_for("create_account"), 400)

    try:
        expired = datetime.fromisoformat(pending["expires_at"]) < datetime.now()
    except (KeyError, TypeError, ValueError):
        expired = True

    if expired or entered_otp != pending["otp"]:
        return _json_or_redirect(False, "अवैध किंवा कालबाह्य OTP.", url_for("create_account"), 400)

    password_hash = bcrypt.hashpw(pending["password"].encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    try:
        conn, cursor = get_db()
        cursor.execute(
            "INSERT INTO users "
            "(userid, password, firstname, lastname, mobile, role, address) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (
                pending["userid"],
                password_hash,
                pending["firstname"],
                pending["lastname"],
                pending["mobile"],
                pending["role"],
                pending["address"],
            ),
        )
        conn.commit()
    except Exception as exc:
        if "conn" in locals():
            conn.rollback()
        current_app.logger.exception("Verified signup database insert failed")
        return _json_or_redirect(False, "खाते तयार करता आले नाही.", url_for("create_account"), 500)
    finally:
        try:
            if "cursor" in locals():
                cursor.close()
        finally:
            if "conn" in locals():
                conn.close()

    session.pop("signup_pending", None)
    return _json_or_redirect(True, "ईमेल सत्यापित आणि खाते तयार झाले.", url_for("signin"))


def logout():
    session.clear()
    return redirect(url_for("signin"))


def _send_reset_otp(email, otp):
    email_address = os.getenv("EMAIL_ADDRESS")
    email_password = os.getenv("EMAIL_PASSWORD")
    smtp_server = os.getenv("SMTP_SERVER")
    smtp_port = os.getenv("SMTP_PORT")
    if not all((email_address, email_password, smtp_server, smtp_port)):
        return False

    message = EmailMessage()
    message["From"] = email_address
    message["To"] = email
    message["Subject"] = "Password Reset OTP"
    message.set_content(f"Your password reset OTP is: {otp}\nThis OTP is valid for 10 minutes.")
    try:
        with smtplib.SMTP(smtp_server, int(smtp_port)) as server:
            server.starttls()
            server.login(email_address, email_password)
            server.send_message(message)
        return True
    except Exception:
        return False


def forgot_password():
    if request.method == "GET":
        return render_template("login.html")

    data = _payload()
    userid = str(data.get("email") or data.get("userid") or "").strip()
    if not userid:
        return _json_or_redirect(False, "कृपया ईमेल प्रविष्ट करा.", url_for("signin"), 400)

    try:
        conn, cursor = get_db()
        cursor.execute("SELECT userid FROM users WHERE userid = %s", (userid,))
        user = cursor.fetchone()
    except Exception:
        return _json_or_redirect(False, "डेटाबेसशी संपर्क होऊ शकला नाही.", url_for("signin"), 500)
    finally:
        try:
            if "cursor" in locals():
                cursor.close()
        finally:
            if "conn" in locals():
                conn.close()

    if not user:
        return _json_or_redirect(False, "हा ईमेल नोंदणीकृत नाही.", url_for("signin"), 404)

    otp = str(random.randint(100000, 999999))
    session["password_reset"] = {
        "userid": userid,
        "otp": otp,
        "expires_at": (datetime.now() + timedelta(minutes=10)).isoformat(),
    }
    if not _send_reset_otp(userid, otp):
        return _json_or_redirect(False, "ईमेल सेवा उपलब्ध नाही. प्रशासकाशी संपर्क साधा.", url_for("signin"), 503)
    return _json_or_redirect(True, "OTP पाठवले.", url_for("signin"))


def reset_password():
    data = _payload()
    otp = str(data.get("otp") or "").strip()
    password = str(data.get("new_password") or data.get("password") or "")
    confirm = str(data.get("confirm_password") or data.get("confirm") or "")
    reset = session.get("password_reset")

    if not reset:
        return _json_or_redirect(False, "पासवर्ड रीसेट विनंती सापडली नाही.", url_for("signin"), 400)

    try:
        expired = datetime.fromisoformat(reset["expires_at"]) < datetime.now()
    except (KeyError, TypeError, ValueError):
        expired = True

    if expired or otp != reset.get("otp"):
        return _json_or_redirect(False, "अवैध किंवा कालबाह्य OTP.", url_for("signin"), 400)
    if len(password) < 6:
        return _json_or_redirect(False, "पासवर्ड किमान 6 अक्षरांचा असावा.", url_for("signin"), 400)
    if password != confirm:
        return _json_or_redirect(False, "पासवर्ड जुळत नाहीत.", url_for("signin"), 400)

    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    try:
        conn, cursor = get_db()
        cursor.execute(
            "UPDATE users SET password = %s, reset_token = NULL, token_expiry = NULL WHERE userid = %s",
            (password_hash, reset["userid"]),
        )
        conn.commit()
    except Exception:
        if "conn" in locals():
            conn.rollback()
        return _json_or_redirect(False, "पासवर्ड रीसेट करता आला नाही.", url_for("signin"), 500)
    finally:
        try:
            if "cursor" in locals():
                cursor.close()
        finally:
            if "conn" in locals():
                conn.close()

    session.pop("password_reset", None)
    return _json_or_redirect(True, "पासवर्ड यशस्वीरित्या बदलला.", url_for("signin"))