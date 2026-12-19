import json
import os
import random
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

from gmail_service import GmailService

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "atmina_bladi.db"
FRUITS_DIR = BASE_DIR / "static" / "images" / "fruits"

CITIES = [
    "الدار البيضاء", "الرباط", "فاس", "مراكش", "طنجة",
    "أكادير", "مكناس", "وجدة", "القنيطرة", "تطوان",
    "آسفي", "خريبكة", "بني ملال", "الجديدة", "الناظور",
    "سطات", "القصر الكبير", "سيدي قاسم", "الخميسات", "تازة",
    "العرائش", "برشيد", "وادي زم", "الفقيه بن صالح", "تاوريرت",
    "بركان", "سيدي سليمان", "الرشيدية", "سيدي يحيى الغرب", "تيفلت",
    "قلعة السراغنة", "الصويرة", "تارودانت", "الحسيمة", "ورزازات",
    "المضيق", "الفنيدق", "سوق الأربعاء الغرب", "اليوسفية", "صفرو",
    "بن جرير", "تنغير", "السمارة", "تزنيت", "جرادة",
    "الحاجب", "شفشاون", "ميدلت", "زايو", "إفران",
    "أزيلال", "مرتيل", "بيوكرى", "إنزكان", "أيت ملول",
    "سلا", "تمارة", "المحمدية", "العيون", "الداخلة",
    "كلميم", "طانطان", "طاطا", "فكيك", "بولمان",
    "ميسور", "خنيفرة", "المرس", "بوجدور", "أرفود",
    "الريصاني", "تالسينت", "بني أنصار", "أكليم", "أحفير",
    "سيدي إفني", "أصيلة", "الوزان", "تاونات", "كرسيف",
    "دمنات", "إمزورن", "بني بوعياش", "تارجيست", "العيون سيدي ملوك",
    "العروي", "سلوان", "تازغين", "بنسليمان", "بوزنيقة",
    "الدروة", "النواصر", "مديونة", "سيدي بنور", "الزمامرة",
    "أزمور", "أولاد تايمة", "أولاد برحيل", "إغرم", "تافراوت",
]

CATALOG = [
    ("تفاح أحمر", "فواكه", "red-apple", 14.0),
    ("تفاح أخضر", "فواكه", "green-apple", 15.0),
    ("برتقال", "فواكه", "orange", 7.5),
    ("مندارين", "فواكه", "mandarin", 8.0),
    ("موز", "فواكه", "banana", 12.5),
    ("عنب أحمر", "فواكه", "red-grapes", 16.0),
    ("عنب أبيض", "فواكه", "green-grapes", 15.5),
    ("رمان", "فواكه", "pomegranate", 11.0),
    ("تمر", "فواكه", "dates", 35.0),
    ("تين", "فواكه", "fig", 18.0),
    ("هندية", "فواكه", "prickly-pear", 6.0),
    ("أفوكادو", "فواكه", "avocado", 24.0),
    ("فراولة", "فواكه", "strawberry", 17.0),
    ("كيوي", "فواكه", "kiwi", 26.0),
    ("أناناس", "فواكه", "pineapple", 22.0),
    ("طماطم", "خضار", "tomato", 6.0),
    ("بطاطس", "خضار", "potato", 5.5),
    ("بصل", "خضار", "onion", 5.0),
    ("جزر", "خضار", "carrot", 6.5),
    ("ليمون حامض", "خضار", "lemon", 8.5),
]

gmail = GmailService()


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            full_name TEXT DEFAULT '',
            city TEXT DEFAULT '',
            role TEXT DEFAULT '',
            onboarding_done INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS otp_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            code TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            used INTEGER DEFAULT 0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS prices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            city TEXT NOT NULL,
            item_name TEXT NOT NULL,
            category TEXT NOT NULL,
            slug TEXT NOT NULL,
            price_dh REAL NOT NULL
        )
        """
    )

    cur.execute("SELECT COUNT(*) FROM prices")
    if cur.fetchone()[0] == 0:
        rng = random.Random(2026)
        rows = [
            (city, name, category, slug, round(base * rng.uniform(0.82, 1.24), 2))
            for city in CITIES
            for name, category, slug, base in CATALOG
        ]
        cur.executemany(
            "INSERT INTO prices (city, item_name, category, slug, price_dh) VALUES (?, ?, ?, ?, ?)",
            rows,
        )

    conn.commit()
    conn.close()


def get_conn() -> sqlite3.Connection:
    if not DB_PATH.exists():
        init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def resolve_image_url(slug: str) -> str:
    for ext in ("webp", "jpg", "jpeg", "png"):
        if (FRUITS_DIR / f"{slug}.{ext}").exists():
            return f"/static/images/fruits/{slug}.{ext}"
    return "/static/images/fruits/default-fruit.svg"


def get_or_create_user(email: str) -> dict:
    clean = email.strip().lower()
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE email = ?", (clean,))
    row = cur.fetchone()
    if not row:
        cur.execute("INSERT INTO users (email) VALUES (?)", (clean,))
        conn.commit()
        cur.execute("SELECT * FROM users WHERE email = ?", (clean,))
        row = cur.fetchone()
    conn.close()
    return dict(row)


def complete_onboarding(email: str, full_name: str, city: str) -> dict:
    clean_email = email.strip().lower()
    clean_name = full_name.strip()
    clean_city = city.strip() if city.strip() in CITIES else CITIES[0]

    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        UPDATE users
        SET full_name = ?, city = ?, role = 'مواطن', onboarding_done = 1
        WHERE email = ?
        """,
        (clean_name, clean_city, clean_email),
    )
    conn.commit()
    cur.execute("SELECT * FROM users WHERE email = ?", (clean_email,))
    row = cur.fetchone()
    conn.close()
    gmail.send_welcome_email(clean_email, clean_name, clean_city)
    return dict(row)


def send_otp(email: str) -> bool:
    clean_email = email.strip().lower()
    code = f"{random.randint(100000, 999999)}"
    expires_at = int(time.time()) + 600

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE otp_codes SET used = 1 WHERE email = ?", (clean_email,))
    cur.execute(
        "INSERT INTO otp_codes (email, code, expires_at, used) VALUES (?, ?, ?, 0)",
        (clean_email, code, expires_at),
    )
    conn.commit()
    conn.close()
    return gmail.send_otp_email(clean_email, code)


def verify_otp(email: str, code: str) -> bool:
    clean_email = email.strip().lower()
    clean_code = code.strip()
    now = int(time.time())

    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id FROM otp_codes
        WHERE email = ? AND code = ? AND used = 0 AND expires_at >= ?
        ORDER BY id DESC LIMIT 1
        """,
        (clean_email, clean_code, now),
    )
    row = cur.fetchone()
    if not row:
        conn.close()
        return False

    cur.execute("UPDATE otp_codes SET used = 1 WHERE id = ?", (row["id"],))
    conn.commit()
    conn.close()
    return True


def get_catalog(selected_city: str, category: str = "الكل", query: str = "") -> list[dict]:
    city = selected_city if selected_city in CITIES else CITIES[0]
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT item_name, MIN(price_dh) AS min_price FROM prices GROUP BY item_name")
    cheapest_map = {r["item_name"]: r["min_price"] for r in cur.fetchall()}

    sql = "SELECT * FROM prices WHERE city = ?"
    params: list = [city]
    if category in ("فواكه", "خضار"):
        sql += " AND category = ?"
        params.append(category)
    if query.strip():
        sql += " AND item_name LIKE ?"
        params.append(f"%{query.strip()}%")
    sql += " ORDER BY category, item_name"
    cur.execute(sql, params)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    for row in rows:
        min_p = cheapest_map.get(row["item_name"], row["price_dh"])
        row["image_url"] = resolve_image_url(row["slug"])
        row["min_price_morocco"] = min_p
        row["is_cheapest_in_morocco"] = row["price_dh"] <= min_p
    return rows


def get_stats() -> dict:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT item_name, city, price_dh
        FROM prices p1
        WHERE price_dh = (
            SELECT MIN(price_dh) FROM prices p2 WHERE p2.item_name = p1.item_name
        )
        ORDER BY item_name
        """
    )
    cheapest_rows = [dict(r) for r in cur.fetchall()]

    cur.execute(
        """
        SELECT city, ROUND(AVG(price_dh), 2) AS avg_price
        FROM prices
        GROUP BY city
        ORDER BY avg_price ASC
        LIMIT 10
        """
    )
    cheapest_cities = [dict(r) for r in cur.fetchall()]
    conn.close()
    return {"cheapest_rows": cheapest_rows, "cheapest_cities": cheapest_cities}


def _build_price_context(city: str, prompt: str, quantities: dict) -> str:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT item_name, city, price_dh FROM prices")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    by_item: dict[str, list[dict]] = {}
    for r in rows:
        by_item.setdefault(r["item_name"], []).append(r)

    matched = [name for name in by_item if name in prompt]
    target_items = matched or list(quantities.keys()) or ["تفاح أحمر", "طماطم", "بطاطس"]

    lines = []
    for name in target_items[:5]:
        entries = by_item.get(name)
        if not entries:
            continue
        cheapest = min(entries, key=lambda x: x["price_dh"])
        local = next((e for e in entries if e["city"] == city), cheapest)
        lines.append(
            f"- {name}: في {city} = {local['price_dh']} درهم/كغ | الأرخص في المغرب: {cheapest['city']} ({cheapest['price_dh']} درهم/كغ)"
        )
    return "\n".join(lines)


def _call_gemini_api(system_prompt: str, user_prompt: str) -> str | None:
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return None

    model = (os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.65, "maxOutputTokens": 700},
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=18) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        return text or None
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError):
        return None


def get_ai_advice(selected_city: str, prompt: str = "", quantities: dict | None = None) -> dict:
    city = selected_city if selected_city in CITIES else CITIES[0]
    quantities = quantities or {}
    clean_prompt = (prompt or "").strip() or "عطيني ملخص ذكي لأسعار اليوم ونصيحة للتوفير"
    context = _build_price_context(city, clean_prompt, quantities)

    system_prompt = (
        "أنت مساعد ذكي داخل منصة «أثمنة بلادي» المغربية. "
        "جاوب على أي سؤال يطرحه المستخدم بوضوح وأناقة مع إيموجيات خفيفة ومناسبة، "
        "واستعمل بيانات الأسعار المرفقة فقط عندما يتعلق السؤال بالفواكه أو الخضار أو المدن."
    )
    user_prompt = f"المدينة المختارة: {city}\nالسؤال: {clean_prompt}\nبيانات مرجعية:\n{context}"

    ai_text = _call_gemini_api(system_prompt, user_prompt)
    if ai_text:
        return {"city": city, "reply": ai_text, "source": "gemini"}

    fallback = (
        f"✨ ملخص ذكي لمدينة {city}\n\n"
        f"• راجعت سؤالك: «{clean_prompt}».\n"
        f"• المعطيات المتوفرة من قاعدة السوق:\n{context}\n\n"
        f"💡 ملاحظة: باش يجاوب المساعد على أي سؤال عام مباشرة بـ Gemini، زيد GEMINI_API_KEY في run_web.bat."
    )
    return {"city": city, "reply": fallback, "source": "local_fallback"}
