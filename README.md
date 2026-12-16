# 🍽️ Swaad Hotel Management System — Owner Dashboard

A Flask-ready, fully responsive hotel management dashboard built for restaurant/hotel owners. Features a glassmorphic dark theme, Marathi UI, multi-hotel management, and complete CRUD flows.

![Python](https://img.shields.io/badge/Python-3.9+-3776AB?style=flat&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.0+-000000?style=flat&logo=flask&logoColor=white)
![MySQL](https://img.shields.io/badge/MySQL-8.0+-4479A1?style=flat&logo=mysql&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green.svg)
![Responsive](https://img.shields.io/badge/Responsive-Yes-brightgreen)

---

## 📋 Table of Contents

- [Overview](#-overview)
- [Features](#-features)
- [Screenshots](#-screenshots)
- [Tech Stack](#-tech-stack)
- [Project Structure](#-project-structure)
- [Database Schema](#-database-schema)
- [Installation](#-installation)
- [Configuration](#-configuration)
- [Routes Reference](#-routes-reference)
- [Template Variables](#-template-variables)
- [Theme & Design System](#-theme--design-system)
- [Responsive Behavior](#-responsive-behavior)
- [Error Handling](#-error-handling)
- [Security Notes](#-security-notes)
- [Contributing](#-contributing)
- [License](#-license)
- [Acknowledgements](#-acknowledgements)

---

## 🎯 Overview

**Swaad Hotel Management System** is a complete owner-facing dashboard for hotels and restaurants. It supports:

- ✅ **Single owner → multiple hotels** relationship
- ✅ **Room management** (available, occupied, cleaning, maintenance)
- ✅ **Food serving system** (new, preparing, ready, served)
- ✅ **Hotel CRUD** (add, view, remove, get shareable link)
- ✅ **Owner profile** page
- ✅ **OTP verification** overlay
- ✅ **Privacy-safe error handler**

All UI text is in **Marathi** (`lang="mr"`) with **Baloo 2** display font and a warm **orange** accent.

---

## ✨ Features

### 🏨 Multi-Hotel Management
- Add unlimited hotels linked to one owner account
- Each hotel has a **Get Link** button that opens a copy-link overlay
- Remove hotels with confirmation
- Status pill per hotel (`active` / `inactive`)
- Room count and location display per hotel

### 🛏️ Room Management
- Four statuses: `available`, `occupied`, `cleaning`, `maintenance`
- Colour-coded status pills
- Room type and name display

### 🍽️ Food Serving System
- Live order list with statuses: `new`, `preparing`, `ready`, `served`
- Order ID, table number, item summary
- Colour-coded status badges

### 👤 Owner Profile
- Hero card with avatar, name, role pill, and quick stats
- Contact info card (email, phone, address, membership)
- Multi-hotel card with **Add Hotel** + per-hotel **Get Link**
- Overview stats card (rooms, orders, rating, guests)
- Action buttons: Settings, Notifications, Sign Out

### ➕ Add Hotel Form
- Maps 1-to-1 to the `hotels` database table
- Client-side + server-side validation
- GST auto-uppercase (15-char)
- Pincode digits-only
- Google Maps URL validation
- AJAX submission with spinner and inline errors

### 🔐 OTP Overlay
- 6-digit auto-advancing inputs
- Paste support, arrow navigation, backspace handling
- 2-minute countdown timer
- 30-second resend cooldown
- Success animation with auto-close

### ⚠️ Error Handler
- **Privacy-safe** — never exposes error codes, stack traces, or technical details
- Friendly Marathi message: *"काहीतरी चूक झाली"*
- Apology line: *"जर ही चूक आमच्याकडून झाली असेल तर आम्ही दिलगीर आहोत"*
- Retry button + Home button

---

## 📸 Screenshots

> Add your screenshots to a `docs/` folder and reference them here.

| Screen | Preview |
|---|---|
| Dashboard | `docs/dashboard.png` |
| Profile | `docs/profile.png` |
| Add Hotel | `docs/add-hotel.png` |
| Get Link Overlay | `docs/get-link.png` |
| OTP Overlay | `docs/otp.png` |
| Error Page | `docs/error.png` |

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.9+, Flask 3.0+ |
| Database | MySQL 8+ (InnoDB) |
| Templating | Jinja2 |
| Frontend | HTML5, CSS3, Vanilla JavaScript (ES2017+) |
| Fonts | Baloo 2 (Google Fonts), Poppins (fallback) |
| Icons | Font Awesome 6 (CDN) |
| Background | Unsplash (slideshow) |

**No build step. No bundler. No npm.** Drop the templates into your Flask `templates/` folder and go.

---

## 📁 Project Structure

```
swaad-hotel-management/
├── app.py                       # Flask app + routes
├── config.py                    # DB config, secret key
├── schema.sql                   # Database schema
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── templates/
│   ├── owner_dashboard.html     # Main owner dashboard
│   ├── owner_profile.html       # Profile page (multi-hotel + Get Link)
│   ├── add_hotel.html           # Add hotel form
│   ├── error.html               # Privacy-safe error page
│   └── partials/
│       ├── otp_overlay.html     # Reusable OTP overlay
│       └── profile_overlay.html # Optional profile overlay
├── static/
│   ├── css/
│   │   └── style.css
│   └── js/
│       └── main.js
└── docs/
    └── screenshots/
```

---

## 🗄️ Database Schema

### `hotels` table

```sql
CREATE TABLE hotels (
  hotel_id   BIGINT       NOT NULL AUTO_INCREMENT,
  hotel_name VARCHAR(255) NOT NULL,
  gstno      VARCHAR(20)  NOT NULL,
  address    VARCHAR(255) NOT NULL,
  street     VARCHAR(255) NOT NULL,
  landmark   VARCHAR(255) NOT NULL,
  city       VARCHAR(255) NOT NULL,
  state      VARCHAR(255) NOT NULL,
  pincode    INT          NOT NULL,
  gmaplink   VARCHAR(255) NOT NULL,
  userid     VARCHAR(255) NOT NULL,
  created_at TIMESTAMP    NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP    NULL DEFAULT CURRENT_TIMESTAMP
                            ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (hotel_id),
  KEY idx_userid (userid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Notes:**
- `userid` is the foreign key to your `users` table (owner). It is **always set server-side** from the session — never sent from the client.
- `created_at` and `updated_at` are auto-managed by MySQL.
- `pincode` is `INT` — the form casts the value to int before submitting.

### Supporting tables (assumed)

The dashboard also expects these tables (add as needed):

- `users` — owner accounts (`userid`, `name`, `email`, `phone`, `password_hash`, …)
- `rooms` — hotel rooms (`room_id`, `hotel_id`, `name`, `type`, `status`, …)
- `food_orders` — orders (`order_id`, `hotel_id`, `item`, `table_no`, `status`, …)

---

## 🚀 Installation

### 1. Clone and enter the project

```bash
git clone https://github.com/your-username/swaad-hotel-management.git
cd swaad-hotel-management
```

### 2. Create a virtual environment

```bash
python -m venv venv
source venv/bin/activate        # Linux / macOS
# venv\Scripts\activate         # Windows
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

**`requirements.txt`:**

```txt
Flask==3.0.0
Flask-WTF==1.2.1
mysql-connector-python==8.2.0
python-dotenv==1.0.0
```

### 4. Configure environment

```bash
cp .env.example .env
```

Then edit `.env` with your values:

```env
FLASK_APP=app.py
FLASK_ENV=development
SECRET_KEY=change-me-to-a-random-string
DB_HOST=localhost
DB_USER=root
DB_PASSWORD=your_password
DB_NAME=swaad_hotels
```

### 5. Initialise the database

```bash
mysql -u root -p swaad_hotels < schema.sql
```

### 6. Run the app

```bash
flask run
```

Open **http://localhost:5000/owner/dashboard** in your browser.

---

## ⚙️ Configuration

### `config.py`

```python
import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    SECRET_KEY = os.getenv('SECRET_KEY', 'dev-only-secret')
    DB_HOST = os.getenv('DB_HOST', 'localhost')
    DB_USER = os.getenv('DB_USER', 'root')
    DB_PASSWORD = os.getenv('DB_PASSWORD', '')
    DB_NAME = os.getenv('DB_NAME', 'swaad_hotels')
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
```

### CSRF protection

If you use **Flask-WTF**, enable CSRF globally:

```python
from flask_wtf.csrf import CSRFProtect
csrf = CSRFProtect(app)
```

The Add Hotel form submits `'X-CSRFToken': '{{ csrf_token() }}'` in the request header. If you don't use Flask-WTF, remove that line from `add_hotel.html`.

---

## 🛣️ Routes Reference

| Method | Route | Purpose | Response |
|---|---|---|---|
| GET | `/owner/dashboard` | Main dashboard | `owner_dashboard.html` |
| GET | `/owner/profile` | Owner profile page | `owner_profile.html` |
| GET | `/owner/hotels/new` | Add hotel form | `add_hotel.html` |
| POST | `/owner/hotels` | Create hotel (JSON) | `{ "success": true, "hotel_id": 12 }` |
| GET | `/owner/hotels/<id>/delete` | Remove hotel | Redirect to `/owner/profile` |
| GET | `/owner/rooms` | Rooms list | *(build as needed)* |
| GET | `/owner/food-orders` | Food orders list | *(build as needed)* |
| GET | `/owner/bookings` | Bookings list | *(build as needed)* |
| GET | `/owner/settings` | Settings page | *(build as needed)* |
| GET | `/owner/logout` | Sign out | Redirect to login |
| GET | `/hotel/<slug>/dashboard` | Customer-facing menu | *(customer template)* |

### Error handlers

```python
from flask import render_template

def render_error_page(status_code=500):
    return render_template(
        'error.html',
        site_name='स्वाद हॉटेल',
        home_url='/owner/dashboard'
    ), status_code

@app.errorhandler(404)
def not_found(e):
    return render_error_page(404)

@app.errorhandler(403)
def forbidden(e):
    return render_error_page(403)

@app.errorhandler(400)
def bad_request(e):
    return render_error_page(400)

@app.errorhandler(500)
def server_error(e):
    app.logger.exception('Unhandled server error')
    return render_error_page(500)

@app.errorhandler(Exception)
def handle_all(e):
    app.logger.exception('Unhandled exception')
    return render_error_page(500)
```

> Errors are logged **server-side** via `app.logger.exception(...)`. Users only see a friendly apology — never a stack trace.

---

## 📝 Template Variables

All Jinja variables are **optional with sensible fallbacks**, so templates render even if you pass only a subset.

### `owner_dashboard.html`

| Variable | Type | Default | Description |
|---|---|---|---|
| `site_name` | str | — | Brand name (e.g. `स्वाद हॉटेल`) |
| `today_date` | str | — | Formatted date for the header badge |
| `owner.initials` | str | — | 1–2 char avatar initials |
| `owner.name` | str | — | Owner's display name |
| `stats.total_rooms` | int | `24` | Total rooms across hotels |
| `stats.occupied_rooms` | int | — | Occupied count |
| `stats.available_rooms` | int | — | Available count |
| `stats.rooms_trend` | str | — | e.g. `+2` |
| `stats.rooms_trend_class` | str | — | `""`, `down`, or `warn` |
| `stats.today_orders` | int | `47` | Orders today |
| `stats.orders_revenue` | str | — | e.g. `18,450` |
| `stats.orders_trend` | str | — | e.g. `+12%` |
| `stats.orders_trend_class` | str | — | `""`, `down`, or `warn` |
| `stats.guests_today` | int | `32` | Check-ins today |
| `stats.guests_trend` | str | — | e.g. `-5%` |
| `stats.guests_trend_class` | str | — | `""`, `down`, or `warn` |
| `stats.total_revenue` | str | `52,300` | Total revenue |
| `stats.revenue_forecast` | str | — | Tomorrow's forecast |
| `stats.revenue_trend` | str | — | e.g. `+8%` |
| `stats.revenue_trend_class` | str | — | `""`, `down`, or `warn` |
| `rooms` | list[dict] | — | Each: `{ name, type, status, status_label }` |
| `food_orders` | list[dict] | — | Each: `{ id, item, table, status, status_label }` |

### `owner_profile.html`

| Variable | Type | Default | Description |
|---|---|---|---|
| `site_name` | str | — | Brand name |
| `owner.name` | str | — | Owner's name |
| `owner.initials` | str | — | Avatar initials |
| `owner.email` | str | `owner@swaad.com` | Email |
| `owner.phone` | str | `+91 98765 43210` | Phone |
| `owner.address` | str | `पुणे, महाराष्ट्र` | Address |
| `owner.member_since` | str | `जानेवारी 2023` | Membership date |
| `owner.total_orders` | str | `1,284` | Lifetime orders |
| `owner.rating` | str | `4.8` | Average rating |
| `owner.total_guests` | str | `8,640` | Lifetime guests |
| `hotels` | list[dict] | `[]` | Each: `{ id, name, location, rooms_count, status, slug }` |
| `stats.total_rooms` | int | `24` | Total rooms |
| `stats.total_revenue` | str | `52,300` | Total revenue |

### `error.html`

| Variable | Type | Default | Description |
|---|---|---|---|
| `site_name` | str | `स्वाद हॉटेल` | Brand name |
| `home_url` | str | `/` | "Home" button target |

---

## 🎨 Theme & Design System

### CSS Custom Properties

All templates share these variables in `:root`:

```css
--accent:          #e67e22;   /* primary orange */
--accent-hover:    #d35400;
--accent-soft:     #fce9d8;
--accent-glow:     rgba(230, 126, 34, 0.5);
--glass-bg:        rgba(255, 255, 255, 0.08);
--glass-border:    rgba(255, 255, 255, 0.18);
--glass-hover:     rgba(255, 255, 255, 0.14);
--text-white:      #ffffff;
--text-soft:       rgba(255, 255, 255, 0.85);
--text-muted:      rgba(255, 255, 255, 0.6);
--success:         #51cf66;
--success-bg:      rgba(81, 207, 102, 0.18);
--warning:         #f1c40f;
--warning-bg:      rgba(241, 196, 15, 0.18);
--danger:          #ff6b6b;
--danger-bg:       rgba(255, 107, 107, 0.18);
--info:            #4dabf7;
--info-bg:         rgba(77, 171, 247, 0.18);
--shadow:          0 8px 32px rgba(0, 0, 0, 0.35);
--shadow-lg:       0 20px 60px rgba(0, 0, 0, 0.5);
--radius:          24px;
--radius-sm:       16px;
```

### Visual Language

- **Glassmorphism** — every card uses `backdrop-filter: blur(20px) saturate(180%)` with a semi-transparent white background and a 1px light border.
- **Orange gradient** — `linear-gradient(135deg, #e67e22, #f5b041)` on brand icons, primary buttons, and the avatar.
- **Shine sweep** — cards have a `::before` pseudo-element that sweeps a light gradient across on a 6–8s loop.
- **Hover lift** — cards translate `-4px` on hover with an orange border glow.
- **Typography** — Baloo 2 for headings and buttons (weights 600–800), Poppins for small labels.
- **Background** — 5-image Unsplash slideshow with Ken Burns zoom, darkened by a gradient overlay and a subtle grain texture.

### Status Colour Mapping

| Context | Class | Colour |
|---|---|---|
| Room: available | `.room-status.available` | green |
| Room: occupied | `.room-status.occupied` | red |
| Room: cleaning | `.room-status.cleaning` | yellow |
| Room: maintenance | `.room-status.maintenance` | blue |
| Order: new | `.order-status.new` | orange |
| Order: preparing | `.order-status.preparing` | yellow |
| Order: ready | `.order-status.ready` | green |
| Order: served | `.order-status.served` | blue |
| Hotel: active | `.status-pill.active` | green |
| Hotel: inactive | `.status-pill.inactive` | red |

---

## 📱 Responsive Behavior

All templates share the same breakpoints:

| Breakpoint | Changes |
|---|---|
| `≤ 1100px` | Stats grid drops 4 → 2 columns |
| `≤ 900px` | Main grid drops 2 → 1 column; quick actions 4 → 2 |
| `≤ 720px` | Add-hotel form grid drops 2 → 1 column |
| `≤ 600px` | Padding/spacing reduced; fonts shrink ~15% |
| `≤ 380px` | Stats stay 2-across; action rows stack vertically |
| `≥ 769px` | Bottom nav centred (`max-width: 560px`) |

The bottom navigation is **fixed** and respects `env(safe-area-inset-bottom)` for iPhone home-indicator spacing.

---

## ⚠️ Error Handling

### Server-side

Every unhandled exception is logged via `app.logger.exception(...)` and returns a **500** with the generic `error.html`. No stack trace, no error code, no request path is ever sent to the client.

### Client-side (Add Hotel form)

- **Field-level validation** on blur with inline messages
- **Form-level banner** for server errors
- **Toast** for network errors
- **Submit button** disables + shows spinner to prevent double submission
- **Scroll-to-first-error** on invalid submit

### Client-side (Get Link)

- Clipboard API with `document.execCommand('copy')` fallback
- Graceful toast if copy fails

---

## 🔒 Security Notes

### Implemented

- ✅ **CSRF token** in the Add Hotel `fetch()` header (Flask-WTF compatible)
- ✅ **`userid` set server-side** from the session — never trusted from the client
- ✅ **Server-side validation** for every field
- ✅ **Pincode cast to int** with range check `100000–999999`
- ✅ **GST regex** `^[A-Z0-9]{15}$` on both client and server
- ✅ **URL prefix check** `http(s)://` on `gmaplink`
- ✅ **String length caps** matching the DB column widths
- ✅ **`SESSION_COOKIE_HTTPONLY = True`** and **`SameSite=Lax`**
- ✅ **Error page** never leaks stack traces, error codes, or request paths
- ✅ **Auth guard** on `/owner/hotels` POST (returns 401 if session missing)

### Recommended for production

- 🔲 Replace `confirm()` on hotel removal with a proper themed modal
- 🔲 Add rate limiting on `/owner/hotels` POST (`Flask-Limiter`)
- 🔲 Add server-side uniqueness check on `gstno` per owner
- 🔲 Add `Strict-Transport-Security` header (HTTPS-only)
- 🔲 Use a production WSGI server (`gunicorn`, `uwsgi`)
- 🔲 Rotate `SECRET_KEY` and store it in a secrets manager
- 🔲 Add audit logging for hotel create/delete actions

---

## 🤝 Contributing

1. Fork the repo
2. Create a feature branch: `git checkout -b feature/my-feature`
3. Commit your changes: `git commit -m "Add my feature"`
4. Push: `git push origin feature/my-feature`
5. Open a Pull Request

Please keep UI text in **Marathi** to stay consistent, and reuse the existing CSS custom properties instead of hardcoding colours.

---

## 📄 License

This project is licensed under the **MIT License**.

```
MIT License

Copyright (c) 2025 Swaad Hotel Management

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

## 🙏 Acknowledgements

- **Fonts** — [Baloo 2](https://fonts.google.com/specimen/Baloo+2) and [Poppins](https://fonts.google.com/specimen/Poppins) via Google Fonts
- **Icons** — [Font Awesome 6](https://fontawesome.com/) (free tier, CDN)
- **Background photos** — [Unsplash](https://unsplash.com/) contributors
- **Glassmorphism inspiration** — [Glass UI](https://glassui.com/) community

---

<div align="center">

**Built with ❤️ for hotel owners**

⭐ Star this repo if it helped you!

</div>
