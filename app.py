from flask import Flask, render_template, session, redirect, url_for, request, jsonify
from connection import close_db
from auth import login,signup,forgot_password,logout
from customer_dash import customer_dashboard as cust
from add_hotel import add_hotel,delete_hotel
from food import (
    download_table_qr_pdf,
    food_add,
    food_delete,
    food_edit,
    update_order_status as update_food_order_status,
    view_food,
)
from owner_profile import get_owner_profile, update_owner_profile
from orders import place_customer_order
from billing import (
    manual_table_order,
    owner_billing_page,
    owner_settings as get_owner_settings,
    print_room_bill,
    save_owner_settings,
    update_bill_payment_status,
    update_room_bill_payment_status,
)
from summary import owner_summary
from owner_dashboard import owner_dashboard_page
from rooms import (
    add_room,
    book_room,
    checkout_room,
    delete_room,
    owner_rooms_page,
    update_room_status,
)
import mysql.connector
import logging
import json
from dotenv import load_dotenv
import os
import re
import uuid
from datetime import timedelta

load_dotenv()
app = Flask(__name__)
app.teardown_appcontext(close_db)
app.secret_key = os.getenv("SECRET_KEY", "hotel-management-development-key")
app.permanent_session_lifetime = timedelta(days=30)

@app.route("/login", methods=["GET", "POST"])
def signin():
    return login()

@app.route("/signup", methods=["GET", "POST"])
def create_account():
    return signup()

@app.route("/signup/verify-otp", methods=["POST"])
def verify_signup():
    from auth import verify_signup_otp
    return verify_signup_otp()

@app.route("/signup/resend-otp", methods=["POST"])
def resend_signup():
    from auth import resend_signup_otp
    return resend_signup_otp()

@app.route("/logout")
def signout():
    return logout()

@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password_page():
    return forgot_password()

@app.route("/reset-password", methods=["POST"])
def reset_password_page():
    from auth import reset_password
    return reset_password()

@app.route("/")
@app.route("/customer-dashboard")
def customer_dashboard():
    return cust()

@app.route("/<string:token>")
def token_in(token):
    return cust(token=token)

@app.route("/<string:token>/table/<int:table_number>")
def table_menu(token, table_number):
    return cust(token=token, table_number=table_number)

@app.route("/customer-orders", methods=["POST"])
def customer_orders():
    return place_customer_order()

@app.route("/owner/dashboard")
@app.route("/owner-dashboard")
def owner_dashboard():
    return owner_dashboard_page()

@app.route('/owner/profile', methods=['GET', 'POST'])
def owner_profile():
    if str(session.get("role") or "").lower() not in ("owner", "admin"):
        if request.method == "POST":
            return jsonify({"success": False, "message": "कृपया मालक म्हणून लॉगिन करा."}), 401
        return redirect(url_for('signin'))
    if request.method == "POST":
        return update_owner_profile()

    owner, hotels = get_owner_profile()
    if not owner:
        return redirect(url_for('signin'))
    return render_template(
        'Owner_profile.html',
        site_name='स्वाद हॉटेल',
        owner=owner,
        hotels=hotels,
    )

@app.route("/owner/hotels/new", methods=["GET", "POST"])
@app.route("/owner/hotels", methods=["POST"])
def add_hotels():
    return add_hotel()

@app.route('/owner/hotels/<int:hotel_id>/delete', methods=['POST'])
def delete_hotels(hotel_id):
    return delete_hotel(hotel_id)

@app.route("/owner/hotels/<int:hotel_id>/table-qr.pdf")
def hotel_table_qr_pdf(hotel_id):
    return download_table_qr_pdf(hotel_id)

@app.route("/owner/food-orders/new", methods=["GET"])
@app.route("/owner/food-orders", methods=["GET"])
def food_management():
    return view_food()

@app.route("/owner/orders")
def owner_orders():
    return redirect(url_for("food_management") + "#orders")

@app.route("/owner/summary")
@app.route("/owner/reports")
def hotel_dashboard():
    return owner_summary()

@app.route("/owner/rooms")
def owner_rooms():
    return owner_rooms_page()

@app.route("/owner/rooms/add", methods=["POST"], endpoint="add_room")
def add_owner_room():
    return add_room()

@app.route("/owner/rooms/book", methods=["POST"], endpoint="book_room")
def book_owner_room():
    return book_room()

@app.route("/owner/rooms/checkout", methods=["POST"], endpoint="checkout_room")
def checkout_owner_room():
    return checkout_room()

@app.route("/owner/rooms/delete", methods=["POST"], endpoint="delete_room")
def delete_owner_room():
    return delete_room()

@app.route("/owner/rooms/status", methods=["POST"], endpoint="update_room_status")
def update_owner_room_status():
    return update_room_status()

@app.route("/owner/settings")
def owner_settings():
    return get_owner_settings()

@app.route("/owner/settings", methods=["POST"])
def save_settings():
    return save_owner_settings()

@app.route("/owner/billing")
def owner_billing():
    return owner_billing_page()

@app.route("/owner/billing/manual-order", methods=["POST"])
def add_manual_table_order():
    return manual_table_order()

@app.route("/owner/billing/<int:bill_id>/payment", methods=["POST"])
def update_bill_payment(bill_id):
    return update_bill_payment_status(bill_id)

@app.route("/owner/billing/room/<int:booking_id>/print")
def print_room_billing(booking_id):
    return print_room_bill(booking_id)

@app.route("/owner/billing/room/<int:booking_id>/payment", methods=["POST"])
def update_room_bill_payment(booking_id):
    return update_room_bill_payment_status(booking_id)

@app.route("/owner/food-orders", methods=["POST"])
def add_product():
    data = request.get_json(silent=True) or request.form
    product_id = str(data.get("product_id") or "").strip()
    if product_id:
        return food_edit(product_id)
    return food_add()

@app.route("/owner/food/<int:product_id>/edit", methods=["POST"])
def edit_product(product_id):
    return food_edit(product_id)

@app.route("/owner/food/delete", methods=["POST"])
def delete_product():
    return food_delete()

@app.route("/owner/food-orders/<int:order_id>/status", methods=["POST"])
def update_order_status(order_id):
    return update_food_order_status(order_id)

if __name__ == "__main__":
    app.run(debug =True)