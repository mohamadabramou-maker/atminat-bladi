import os
import random
import sqlite3
import time
import urllib.parse
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

try:
    from gmail_service import send_otp_email  # type: ignore
except Exception:
    send_otp_email = None

try:
    import setup_fruits  # type: ignore
except Exception:
    setup_fruits = None

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"
LOGS_DIR = BASE_DIR / "logs"
DB_PATH = Path(os.environ.get("ATMINA_DB_PATH", str(BASE_DIR / "atmina_bladi.db")))

LOGS_DIR.mkdir(parents=True, exist_ok=True)
(STATIC_DIR / "images" / "cards").mkdir(parents=True, exist_ok=True)

app = Flask(
    __name__,
    static_folder=str(STATIC_DIR),
    template_folder=str(TEMPLATES_DIR),
)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "atmina-bladi-secret-key-change-me")

OTP_TTL_SECONDS = 600
FALLBACK_CITIES = [
    "أكادير",
    "الدار البيضاء",
    "الرباط",
    "مراكش",
    "فاس",
    "طنجة",
    "وجدة",
    "مكناس",
    "تطوان",
    "إنزكان",
]


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {row["name"] for row in rows}


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    if column not in _table_columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def ensure_database() -> None:
    if not DB_PATH.exists() and setup_fruits is not None:
        for fn_name in ("init_db", "setup", "main"):
            fn = getattr(setup_fruits, fn_name, None)
            if callable(fn):
                try:
                    fn()
                    break
                except Exception:
                    pass

    conn = get_db()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                full_name TEXT DEFAULT '',
                city TEXT DEFAULT 'أكادير',
                role TEXT DEFAULT 'مواطن',
                created_at INTEGER DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS otp_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                code TEXT NOT NULL,
                expires_at INTEGER NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS prices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                city TEXT NOT NULL,
                category TEXT NOT NULL,
                item_name TEXT NOT NULL,
                price_dh REAL NOT NULL,
                image_url TEXT DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS suggestions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                city TEXT DEFAULT 'أكادير',
                suggestion TEXT NOT NULL,
                created_at INTEGER DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS price_comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                city TEXT NOT NULL,
                item_name TEXT NOT NULL,
                rating TEXT DEFAULT 'متوسط',
                comment TEXT NOT NULL,
                created_at INTEGER DEFAULT 0
            )
            """
        )

        _ensure_column(conn, "users", "full_name", "TEXT DEFAULT ''")
        _ensure_column(conn, "users", "city", "TEXT DEFAULT 'أكادير'")
        _ensure_column(conn, "users", "role", "TEXT DEFAULT 'مواطن'")
        _ensure_column(conn, "users", "created_at", "INTEGER DEFAULT 0")
        _ensure_column(conn, "prices", "image_url", "TEXT DEFAULT ''")

        count = conn.execute("SELECT COUNT(*) AS c FROM prices").fetchone()["c"]
        if count == 0:
            seed_items = [
                ("فواكه", "تفاح", 12.5, "/static/images/fruits/apple.jpg"),
                ("فواكه", "برتقال", 8.6, "/static/images/fruits/orange.jpg"),
                ("فواكه", "موز", 11.0, "/static/images/fruits/banana.jpg"),
                ("فواكه", "أناناس", 21.8, "/static/images/fruits/pineapple.jpg"),
                ("فواكه", "أفوكادو", 24.7, "/static/images/fruits/avocado.jpg"),
                ("خضار", "طماطم", 6.05, "/static/images/fruits/tomato.jpg"),
                ("خضار", "بطاطس", 4.54, "/static/images/fruits/potato.jpg"),
                ("خضار", "بصل", 4.1, "/static/images/fruits/onion.jpg"),
                ("خضار", "جزر", 6.92, "/static/images/fruits/carrot.jpg"),
                ("خضار", "ليمون حامض", 10.3, "/static/images/fruits/lemon.jpg"),
            ]
            for idx, city in enumerate(FALLBACK_CITIES):
                factor = 0.92 + (idx % 5) * 0.04
                for cat, name, base_price, img in seed_items:
                    conn.execute(
                        """
                        INSERT INTO prices (city, category, item_name, price_dh, image_url)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (city, cat, name, round(base_price * factor, 2), img),
                    )
        conn.commit()
    finally:
        conn.close()


def resolve_logo_url() -> str:
    for name in ("logo-atmina.jpeg", "logo-atmina.jpg", "logo-atmina.png", "logo-atmina.webp"):
        if (STATIC_DIR / "images" / name).exists():
            return f"/static/images/{name}"
    return "/static/images/logo-atmina.svg"


def resolve_agadir_fruit_card() -> str | None:
    rel_paths = [
        Path("static/images/cards/agadir.png"),
        Path("static/images/cards/agadir.jpg"),
        Path("static/images/cards/agadir.jpeg"),
        Path("static/images/cards/agadir.webp"),
        Path("static/images/agadir.png"),
    ]
    for rel in rel_paths:
        if (BASE_DIR / rel).exists():
            return "/" + rel.as_posix()
    return None


def _is_fruit_category(cat: str, item_name: str) -> bool:
    c = (cat or "").strip().lower()
    n = (item_name or "").strip()
    if any(k in c for k in ("فواكه", "فاكهة", "ديسير", "fruit")):
        return True
    fruit_names = (
        "تفاح",
        "برتقال",
        "موز",
        "عنب",
        "فراولة",
        "أناناس",
        "أفوكادو",
        "بطيخ",
        "دلاح",
        "خوخ",
        "إجاص",
        "رمان",
        "مانغو",
    )
    return any(k in n for k in fruit_names)


def get_cities() -> list[str]:
    ensure_database()
    conn = get_db()
    try:
        rows = conn.execute("SELECT DISTINCT city FROM prices ORDER BY city ASC").fetchall()
        cities = [r["city"] for r in rows if r["city"]]
        return cities or FALLBACK_CITIES
    finally:
        conn.close()


def get_current_user() -> dict | None:
    email = session.get("user_email")
    if not email:
        return None
    ensure_database()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


@app.context_processor
def inject_template_defaults():
    user = get_current_user()
    city = (request.args.get("city") or session.get("city") or (user or {}).get("city") or "أكادير").strip()
    category = (request.args.get("category") or "الكل").strip()
    query = (request.args.get("q") or "").strip()
    return {
        "user": user,
        "logo_url": resolve_logo_url(),
        "selected_city": city,
        "selected_category": category,
        "query": query,
    }


def login_required(view_fn):
    @wraps(view_fn)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user:
            return redirect(url_for("auth_page"))
        if not (user.get("full_name") or "").strip():
            return redirect(url_for("onboarding_page"))
        return view_fn(*args, **kwargs)

    return wrapped


def resolve_fruit_image(item_name: str, db_image_url: str) -> str:
    if db_image_url:
        rel = db_image_url.lstrip("/")
        if (BASE_DIR / rel).exists():
            return "/" + rel
    slug_map = {
        "تفاح": "apple",
        "برتقال": "orange",
        "موز": "banana",
        "أناناس": "pineapple",
        "أفوكادو": "avocado",
        "طماطم": "tomato",
        "بطاطس": "potato",
        "بصل": "onion",
        "جزر": "carrot",
        "ليمون حامض": "lemon",
    }
    slug = slug_map.get(item_name)
    if slug:
        for ext in ("jpg", "jpeg", "png", "webp", "svg"):
            candidate = STATIC_DIR / "images" / "fruits" / f"{slug}.{ext}"
            if candidate.exists():
                return f"/static/images/fruits/{slug}.{ext}"
    return "/static/images/fruits/default-fruit.svg"


def fetch_items(city: str, category: str = "الكل", query: str = "") -> list[dict]:
    ensure_database()
    conn = get_db()
    try:
        all_rows = conn.execute("SELECT city, item_name, price_dh FROM prices").fetchall()
        min_by_item: dict[str, tuple[float, str]] = {}
        for r in all_rows:
            name = r["item_name"]
            val = float(r["price_dh"] or 0.0)
            c_name = r["city"]
            if name not in min_by_item or val < min_by_item[name][0]:
                min_by_item[name] = (val, c_name)

        comment_rows = conn.execute(
            """
            SELECT city, item_name, rating, comment
            FROM price_comments
            ORDER BY id DESC
            """
        ).fetchall()
        comments_map: dict[tuple[str, str], list[dict]] = {}
        for cr in comment_rows:
            key = (cr["city"], cr["item_name"])
            comments_map.setdefault(key, [])
            if len(comments_map[key]) < 3:
                comments_map[key].append({"rating": cr["rating"], "comment": cr["comment"]})

        sql = "SELECT item_name, category, price_dh, image_url FROM prices WHERE city = ?"
        params: list = [city]

        if category and category != "الكل":
            sql += " AND category = ?"
            params.append(category)

        if query:
            sql += " AND item_name LIKE ?"
            params.append(f"%{query.strip()}%")

        sql += " ORDER BY item_name ASC"
        rows = conn.execute(sql, params).fetchall()

        agadir_card = resolve_agadir_fruit_card()
        is_agadir = (city or "").strip() in ("أكادير", "اكادير", "Agadir")

        items = []
        for r in rows:
            item_name = r["item_name"]
            cat = r["category"]
            price_dh = round(float(r["price_dh"] or 0.0), 2)
            min_price, cheapest_city = min_by_item.get(item_name, (price_dh, city))
            diff_dh = round(price_dh - float(min_price), 2)

            base_img = resolve_fruit_image(item_name, r["image_url"] or "")
            use_agadir_card = is_agadir and _is_fruit_category(cat, item_name) and agadir_card is not None

            recent_comments = comments_map.get((city, item_name), [])
            latest_comment = recent_comments[0] if recent_comments else None

            items.append(
                {
                    "item_name": item_name,
                    "category": cat,
                    "price_dh": price_dh,
                    "min_price_dh": round(float(min_price), 2),
                    "cheapest_city": cheapest_city,
                    "diff_dh": diff_dh,
                    "image_url": agadir_card if use_agadir_card else base_img,
                    "is_agadir_fruit_card": use_agadir_card,
                    "is_cheapest_in_morocco": abs(price_dh - float(min_price)) < 1e-6,
                    "latest_comment": latest_comment,
                    "comments": recent_comments,
                }
            )
        return items
    finally:
        conn.close()


def dispatch_otp(email: str) -> tuple[bool, str]:
    code = f"{random.randint(100000, 999999)}"
    expires_at = int(time.time()) + OTP_TTL_SECONDS

    conn = get_db()
    try:
        conn.execute("DELETE FROM otp_codes WHERE email = ?", (email,))
        conn.execute(
            "INSERT INTO otp_codes (email, code, expires_at) VALUES (?, ?, ?)",
            (email, code, expires_at),
        )
        conn.commit()
    finally:
        conn.close()

    sent_via_smtp = False
    smtp_detail = ""
    if callable(send_otp_email):
        try:
            result = send_otp_email(email, code)
            if isinstance(result, tuple):
                sent_via_smtp = bool(result[0])
                smtp_detail = str(result[1]) if len(result) > 1 else ""
            else:
                sent_via_smtp = bool(result) if result is not None else False
        except Exception as exc:
            sent_via_smtp = False
            smtp_detail = str(exc)

    outbox_path = LOGS_DIR / "gmail_outbox.log"
    with outbox_path.open("a", encoding="utf-8") as f:
        f.write(f"{int(time.time())} | {email} | OTP={code} | smtp={sent_via_smtp} | {smtp_detail}\n")

    if sent_via_smtp:
        return True, f"تم إرسال رمز التحقق إلى {email}."
    return True, f"تم تسجيل الرمز في logs/gmail_outbox.log (وضع التطوير المحلي) لـ {email}."


def generate_ai_reply(city: str, prompt: str, quantities: dict) -> str:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    city_items = fetch_items(city)
    price_summary = ", ".join(
        f"{it['item_name']}: {it['price_dh']} درهم/كغ" for it in city_items[:12]
    )

    if api_key:
        try:
            from google import genai  # type: ignore

            client = genai.Client(api_key=api_key)
            model_name = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
            context_msg = (
                f"أنت مساعد منصة أثمنة بلادي المغربية. المدينة المختارة: {city}. "
                f"أسعار مختصرة: {price_summary}. الكميات المختارة: {quantities}. "
                f"أجب بالعربية بوضوح واختصار مفيد على السؤال التالي: {prompt}"
            )
            response = client.models.generate_content(model=model_name, contents=context_msg)
            text = (getattr(response, "text", "") or "").strip()
            if text:
                return text
        except Exception:
            pass

    if not city_items:
        return f"لا توجد بيانات أسعار كافية لمدينة {city} حالياً."

    sorted_items = sorted(city_items, key=lambda x: x["price_dh"])
    lines = [f"الأسعار المتوفرة في {city} (رد محلي):"]
    for it in sorted_items[:3]:
        lines.append(f"- {it['item_name']}: {it['price_dh']} درهم/كغ")
    if quantities:
        total = 0.0
        price_map = {it["item_name"]: it["price_dh"] for it in city_items}
        for name, qty in quantities.items():
            try:
                total += float(qty) * float(price_map.get(name, 0.0))
            except (TypeError, ValueError):
                pass
        lines.append(f"تقدير السلة الحالية: {round(total, 2)} درهم.")
    lines.append(f"بخصوص سؤالك «{prompt}»: قارن بين الأسواق المحلية واختر المنتجات الموسمية.")
    return "\n".join(lines)


@app.route("/")
def home_page():
    cities = get_cities()
    user = get_current_user()
    return render_template(
        "index.html",
        stage="welcome",
        cities=cities,
        selected_city=(user or {}).get("city") or "أكادير",
        items=[],
        user=user,
    )


@app.route("/auth", methods=["GET", "POST"])
def auth_page():
    cities = get_cities()
    email = (request.form.get("email") or session.get("pending_email") or "").strip().lower()
    info = None
    error = None

    if request.method == "POST":
        action = request.form.get("action", "send_otp")
        if not email or "@" not in email:
            error = "أدخل بريد Gmail صحيحاً."
        elif action in ("send_otp", "resend_otp"):
            session["pending_email"] = email
            _, info = dispatch_otp(email)
        elif action == "verify":
            code = (request.form.get("code") or "").strip()
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT code, expires_at FROM otp_codes WHERE email = ? ORDER BY rowid DESC LIMIT 1",
                    (email,),
                ).fetchone()
            finally:
                conn.close()

            now = int(time.time())
            if not row or row["code"] != code or now > int(row["expires_at"]):
                error = "رمز التحقق غير صحيح أو منتهي الصلاحية."
            else:
                conn = get_db()
                try:
                    conn.execute(
                        """
                        INSERT INTO users (email, city, role, created_at)
                        VALUES (?, 'أكادير', 'مواطن', ?)
                        ON CONFLICT(email) DO NOTHING
                        """,
                        (email, now),
                    )
                    conn.execute("DELETE FROM otp_codes WHERE email = ?", (email,))
                    conn.commit()
                finally:
                    conn.close()

                session["user_email"] = email
                session.pop("pending_email", None)
                user = get_current_user()
                if user and (user.get("full_name") or "").strip():
                    return redirect(url_for("dashboard_page"))
                return redirect(url_for("onboarding_page"))

    return render_template(
        "index.html",
        stage="auth",
        email=email,
        info=info,
        error=error,
        cities=cities,
        selected_city="أكادير",
        items=[],
    )


@app.route("/onboarding", methods=["GET", "POST"])
def onboarding_page():
    user = get_current_user()
    if not user:
        return redirect(url_for("auth_page"))

    cities = get_cities()
    error = None

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        city = (request.form.get("city") or "أكادير").strip()
        if not full_name:
            error = "المرجو إدخال الاسم."
        else:
            conn = get_db()
            try:
                conn.execute(
                    "UPDATE users SET full_name = ?, city = ? WHERE email = ?",
                    (full_name, city, user["email"]),
                )
                conn.commit()
            finally:
                conn.close()
            session["city"] = city
            return redirect(url_for("dashboard_page", city=city))

    return render_template(
        "index.html",
        stage="onboarding",
        cities=cities,
        selected_city=user.get("city") or "أكادير",
        error=error,
        user=user,
        items=[],
    )


@app.route("/app")
@login_required
def dashboard_page():
    user = get_current_user()
    cities = get_cities()
    selected_city = (
        request.args.get("city")
        or session.get("city")
        or (user or {}).get("city")
        or "أكادير"
    )
    if selected_city not in cities:
        selected_city = cities[0]
    session["city"] = selected_city

    category = request.args.get("category") or "الكل"
    query = (request.args.get("q") or "").strip()
    items = fetch_items(selected_city, category=category, query=query)

    share_text = f"أثمنة بلادي في {selected_city} — قارن الفواكه والخضار عبر المدن المغربية."
    whatsapp_url = "https://wa.me/?text=" + urllib.parse.quote(share_text)

    return render_template(
        "index.html",
        stage="dashboard",
        user=user,
        cities=cities,
        selected_city=selected_city,
        selected_category=category,
        category=category,
        query=query,
        items=items,
        whatsapp_url=whatsapp_url,
    )


@app.route("/stats")
def stats_page():
    ensure_database()
    conn = get_db()
    try:
        city_rows = conn.execute(
            """
            SELECT city, ROUND(AVG(price_dh), 2) AS avg_price
            FROM prices
            GROUP BY city
            ORDER BY avg_price ASC
            LIMIT 10
            """
        ).fetchall()

        cheapest_rows = conn.execute(
            """
            SELECT p.item_name, p.city, ROUND(p.price_dh, 2) AS price_dh
            FROM prices p
            INNER JOIN (
                SELECT item_name, MIN(price_dh) AS min_price
                FROM prices
                GROUP BY item_name
            ) m ON p.item_name = m.item_name AND p.price_dh = m.min_price
            GROUP BY p.item_name
            ORDER BY p.item_name ASC
            """
        ).fetchall()
    finally:
        conn.close()

    return render_template(
        "stats.html",
        cheapest_cities=[dict(r) for r in city_rows],
        cheapest_rows=[dict(r) for r in cheapest_rows],
    )


@app.route("/ai")
def ai_page():
    cities = get_cities()
    user = get_current_user()
    selected_city = (
        request.args.get("city")
        or session.get("city")
        or (user or {}).get("city")
        or "أكادير"
    )
    if selected_city not in cities:
        selected_city = cities[0]
    return render_template("ai.html", cities=cities, selected_city=selected_city)


@app.post("/api/basket")
def api_basket():
    payload = request.get_json(silent=True) or {}
    city = (payload.get("city") or session.get("city") or "أكادير").strip()
    quantities = payload.get("quantities") or {}

    items = fetch_items(city)
    price_map = {it["item_name"]: float(it["price_dh"]) for it in items}

    total = 0.0
    if isinstance(quantities, dict):
        for name, qty in quantities.items():
            try:
                q_val = max(0.0, float(qty))
                total += q_val * price_map.get(str(name), 0.0)
            except (TypeError, ValueError):
                continue

    return jsonify({"city": city, "total_dh": round(total, 2)})


@app.post("/api/comments")
def api_comments():
    payload = request.get_json(silent=True) or {}
    city = (payload.get("city") or session.get("city") or "أكادير").strip()
    item_name = (payload.get("item_name") or "").strip()
    rating = (payload.get("rating") or "متوسط").strip()
    comment = (payload.get("comment") or "").strip()

    if not item_name or not comment:
        return jsonify({"ok": False, "error": "اكتب تعليقك على الثمن أولاً."}), 400

    if rating not in ("زوين", "متوسط", "خايب"):
        rating = "متوسط"

    ensure_database()
    conn = get_db()
    try:
        conn.execute(
            """
            INSERT INTO price_comments (city, item_name, rating, comment, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (city, item_name, rating, comment, int(time.time())),
        )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"ok": True, "rating": rating, "comment": comment})


@app.post("/api/ai")
def api_ai():
    payload = request.get_json(silent=True) or {}
    city = (payload.get("city") or session.get("city") or "أكادير").strip()
    prompt = (payload.get("prompt") or "").strip()
    quantities = payload.get("quantities") if isinstance(payload.get("quantities"), dict) else {}

    if not prompt:
        return jsonify({"reply": "المرجو كتابة سؤال أولاً."})

    reply = generate_ai_reply(city, prompt, quantities)
    return jsonify({"reply": reply})


@app.post("/api/suggestions")
def api_suggestions():
    payload = request.get_json(silent=True) or {}
    suggestion = (payload.get("suggestion") or request.form.get("suggestion") or "").strip()
    city = (payload.get("city") or session.get("city") or "أكادير").strip()
    if not suggestion:
        return jsonify({"ok": False, "error": "المرجو كتابة اقتراحك أولاً."}), 400

    ensure_database()
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO suggestions (city, suggestion, created_at) VALUES (?, ?, ?)",
            (city, suggestion, int(time.time())),
        )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"ok": True, "message": "تم تسجيل اقتراحك بنجاح، شكراً!"})


@app.route("/favicon.ico")
def favicon():
    return redirect(resolve_logo_url())


@app.route("/logout")
def logout_page():
    session.clear()
    return redirect(url_for("home_page"))


if __name__ == "__main__":
    ensure_database()
    host = os.environ.get("FLASK_HOST", "127.0.0.1")
    port = int(os.environ.get("FLASK_PORT", "5000"))
    app.run(host=host, port=port, debug=True)
