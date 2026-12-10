import json
import logging
import os
import re
import sqlite3
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "9167807615:AAGoRUi1E_oPTb7gEf5SKbqsogwuYn7bZfo")
ADMIN_ID = int(os.getenv("ADMIN_ID", "7267150215"))
BRAND_NAME = "PREMIUM PANEL HUB"
DB_NAME = "panel_sales_v5.db"

TIERS = ["1d", "3d", "7d", "15d", "30d"]

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Premium Panel Hub Bot is live!")

    def log_message(self, format, *args):
        return


def start_keep_alive_server():
    port = int(os.getenv("PORT", "10000"))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def get_conn():
    conn = sqlite3.connect(DB_NAME, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                balance REAL DEFAULT 0.0,
                ref_by INTEGER,
                ref_count INTEGER DEFAULT 0,
                joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS panels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                price_1d REAL DEFAULT 10.0,
                price_3d REAL DEFAULT 0.0,
                price_7d REAL DEFAULT 0.0,
                price_15d REAL DEFAULT 0.0,
                price_30d REAL DEFAULT 0.0,
                enabled_tiers TEXT DEFAULT '["1d"]',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cols = [r["name"] for r in cur.execute("PRAGMA table_info(panels)").fetchall()]
        if "enabled_tiers" not in cols:
            cur.execute("ALTER TABLE panels ADD COLUMN enabled_tiers TEXT DEFAULT '[\"1d\"]'")

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS keys_stock (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                panel_id INTEGER,
                tier TEXT NOT NULL,
                key_value TEXT UNIQUE NOT NULL,
                is_sold INTEGER DEFAULT 0,
                buyer_id INTEGER,
                sold_at TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS latest_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                sector TEXT DEFAULT 'General',
                version_info TEXT DEFAULT '',
                file_url TEXT NOT NULL,
                file_size_label TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                item_type TEXT NOT NULL,
                item_name TEXT NOT NULL,
                amount REAL NOT NULL,
                delivered_data TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                method TEXT NOT NULL,
                amount REAL NOT NULL,
                trx_id TEXT UNIQUE NOT NULL,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        defaults = {
            "brand_name": BRAND_NAME,
            "maintenance_mode": "0",
            "ref_enabled": "1",
            "ref_bonus": "10",
            "custom_key_enabled": "1",
            "key_prefix": "VIP",
            "bkash": "017XXXXXXXX",
            "nagad": "018XXXXXXXX",
            "support_link": "https://t.me/itzabdullah_82",
            "welcome_note": "⚡ Instant direct bKash key delivery, fresh builds & custom durations.",
            "bkash_verify_url": "",
            "bkash_api_key": "",
        }
        for k, v in defaults.items():
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v)
            )

        if cur.execute("SELECT COUNT(*) AS c FROM panels").fetchone()["c"] == 0:
            sample_panels = [
                ("Booyah Hunters", "🛡️ Main-ID safe VIP build • Ultra smooth aim", 10.0, 0.0, 0.0, 0.0, 0.0, '["1d"]'),
                ("Dolphin Pro", "🐬 Precision touch & stability build", 15.0, 35.0, 0.0, 0.0, 0.0, '["1d", "3d"]'),
                ("Shadow Core", "⚡ Smooth performance panel", 12.0, 0.0, 60.0, 0.0, 0.0, '["1d", "7d"]'),
            ]
            cur.executemany(
                "INSERT INTO panels (name, description, price_1d, price_3d, price_7d, price_15d, price_30d, enabled_tiers) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                sample_panels,
            )

        if cur.execute("SELECT COUNT(*) AS c FROM latest_files").fetchone()["c"] == 0:
            sample_files = [
                ("Internal-v5.2.apk", "Android", "v5.2 • 5.4 MB APK", "https://example.com/Internal-v5.2.apk", "5.4 MB APK"),
                ("Free-Fire-MAX-2.133.1.apks", "Free Fire MAX", "v2.133.1 • 396.3 MB APKS", "https://example.com/Free-Fire-MAX-2.133.1.apks", "396.3 MB APKS"),
            ]
            cur.executemany(
                "INSERT INTO latest_files (title, sector, version_info, file_url, file_size_label) VALUES (?, ?, ?, ?, ?)",
                sample_files,
            )
        conn.commit()


def get_setting(key, default=""):
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key, value):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )
        conn.commit()


def is_maintenance() -> bool:
    return get_setting("maintenance_mode", "0") == "1"


def validate_trx_id(trx: str) -> bool:
    cleaned = trx.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{8,15}", cleaned):
        return False
    if not re.search(r"[A-Z]", cleaned) or not re.search(r"[0-9]", cleaned):
        return False
    if re.fullmatch(r"(.)\1+", cleaned):
        return False
    return True


def sanitize_custom_text(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", raw.strip().upper())
    return cleaned[:16]


def build_final_custom_key(panel_name: str, custom_word: str, tier: str) -> str:
    prefix = sanitize_custom_text(get_setting("key_prefix", "VIP")) or "VIP"
    p_tag = sanitize_custom_text(panel_name)[:6] or "PNL"
    return f"{prefix}-{p_tag}-{custom_word}-{tier.upper()}"


def tier_en(tier: str) -> str:
    return {
        "1d": "1 Day",
        "3d": "3 Days",
        "7d": "7 Days",
        "15d": "15 Days",
        "30d": "30 Days",
    }.get(tier.lower(), tier.upper())


def tier_bn(tier: str) -> str:
    return {
        "1d": "১ দিন",
        "3d": "৩ দিন",
        "7d": "৭ দিন",
        "15d": "১৫ দিন",
        "30d": "৩০ দিন",
    }.get(tier.lower(), tier.upper())


def get_panel_price(panel_row, tier: str) -> float:
    col = f"price_{tier}"
    return float(panel_row[col]) if col in panel_row.keys() else 0.0


def get_enabled_tiers(panel_row) -> list[str]:
    raw = panel_row["enabled_tiers"] if "enabled_tiers" in panel_row.keys() and panel_row["enabled_tiers"] else '["1d"]'
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            ordered = [t for t in TIERS if t in parsed and get_panel_price(panel_row, t) > 0]
            if ordered:
                return ordered
    except Exception:
        pass
    fallback = [t for t in TIERS if get_panel_price(panel_row, t) > 0]
    return fallback if fallback else ["1d"]


def verify_bkash_auto(trx_id: str, expected_amount: float) -> tuple[bool, str]:
    """
    Optional external bKash gateway / webhook verifier.
    If bkash_verify_url is configured in Admin Settings -> Auto bKash API,
    sends POST {"trx_id": trx_id, "amount": expected_amount, "api_key": api_key}.
    Expected JSON response: {"verified": true} or {"success": true}.
    """
    url = (get_setting("bkash_verify_url", "") or "").strip()
    if not url:
        return False, "API endpoint not configured"
    api_key = (get_setting("bkash_api_key", "") or "").strip()
    try:
        payload = json.dumps({
            "trx_id": trx_id,
            "amount": expected_amount,
            "api_key": api_key,
        }).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if bool(data.get("verified") or data.get("success")):
                return True, "Verified via bKash API"
            return False, data.get("message", "Verification failed")
    except Exception as e:
        return False, f"Gateway error: {e}"


def deliver_key_to_user(conn, user_id: int, panel_row, tier: str, custom_word: str = "") -> tuple[bool, str]:
    price = get_panel_price(panel_row, tier)
    custom_on = get_setting("custom_key_enabled", "1") == "1"
    if custom_on:
        word = sanitize_custom_text(custom_word) or f"U{user_id}"
        final_key = build_final_custom_key(panel_row["name"], word, tier)
        existing = conn.execute("SELECT id FROM keys_stock WHERE key_value = ?", (final_key,)).fetchone()
        if existing:
            suffix = re.sub(r"[^A-Z0-9]", "", os.urandom(2).hex().upper())
            final_key = f"{final_key}-{suffix}"
        conn.execute(
            "INSERT INTO keys_stock (panel_id, tier, key_value, is_sold, buyer_id, sold_at) VALUES (?, ?, ?, 1, ?, CURRENT_TIMESTAMP)",
            (panel_row["id"], tier, final_key, user_id),
        )
        conn.execute(
            "INSERT INTO orders (user_id, item_type, item_name, amount, delivered_data) VALUES (?, 'direct_bkash_custom', ?, ?, ?)",
            (user_id, f"{panel_row['name']} ({tier_en(tier)})", price, final_key),
        )
        return True, final_key

    key_row = conn.execute(
        "SELECT id, key_value FROM keys_stock WHERE panel_id = ? AND tier = ? AND is_sold = 0 ORDER BY id ASC LIMIT 1",
        (panel_row["id"], tier),
    ).fetchone()
    if not key_row:
        return False, ""
    conn.execute(
        "UPDATE keys_stock SET is_sold = 1, buyer_id = ?, sold_at = CURRENT_TIMESTAMP WHERE id = ?",
        (user_id, key_row["id"]),
    )
    conn.execute(
        "INSERT INTO orders (user_id, item_type, item_name, amount, delivered_data) VALUES (?, 'direct_bkash_stock', ?, ?, ?)",
        (user_id, f"{panel_row['name']} ({tier_en(tier)})", price, key_row["key_value"]),
    )
    return True, key_row["key_value"]


def build_welcome_text(user_id: int, first_name: str) -> str:
    brand = get_setting("brand_name", BRAND_NAME)
    note = get_setting("welcome_note", "⚡ Instant direct bKash key delivery, fresh builds & custom durations.")
    maint_txt = "\n🚧 *Maintenance Active:* Direct key orders are temporarily paused.\n" if is_maintenance() else ""
    return (
        "💎━━━━━━━━━━━━━━━━━━━━💎\n"
        f"⚡ *{brand}* ⚡\n"
        "💎━━━━━━━━━━━━━━━━━━━━💎\n\n"
        f"👋 Welcome, *{first_name or 'Member'}*!\n"
        f"🆔 User ID: `{user_id}`\n"
        f"_{note}_\n"
        f"{maint_txt}\n"
        "👇 Select an option below:"
    )


async def register_user(user, context: ContextTypes.DEFAULT_TYPE, ref_id=None):
    valid_ref = None
    bonus_added = 0.0
    is_new = False

    with get_conn() as conn:
        cur = conn.cursor()
        existing = cur.execute("SELECT user_id FROM users WHERE user_id = ?", (user.id,)).fetchone()
        if existing:
            cur.execute(
                "UPDATE users SET username = ?, first_name = ? WHERE user_id = ?",
                (user.username or "", user.first_name or "", user.id),
            )
            conn.commit()
            return

        is_new = True
        if ref_id and ref_id != user.id:
            if cur.execute("SELECT user_id FROM users WHERE user_id = ?", (ref_id,)).fetchone():
                valid_ref = ref_id

        cur.execute(
            "INSERT INTO users (user_id, username, first_name, ref_by) VALUES (?, ?, ?, ?)",
            (user.id, user.username or "", user.first_name or "", valid_ref),
        )
        bonus_val = float(get_setting("ref_bonus", "10") or "0")
        if valid_ref and get_setting("ref_enabled", "1") == "1" and bonus_val > 0:
            bonus_added = bonus_val
            cur.execute(
                "UPDATE users SET ref_count = ref_count + 1, balance = balance + ? WHERE user_id = ?",
                (bonus_added, valid_ref),
            )
        conn.commit()

    if valid_ref and bonus_added > 0:
        try:
            await context.bot.send_message(
                chat_id=valid_ref,
                text=f"🎁 *Referral Bonus Earned!*\n👤 Referred User: `{user.id}`\n💰 Bonus: *+{bonus_added:.0f} BDT*",
                parse_mode="Markdown",
            )
        except Exception:
            pass

    if is_new:
        try:
            total_users = get_conn().execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🌟 *নতুন ইউজার যুক্ত হয়েছে*\n• আইডি: `{user.id}`\n• মোট ইউজার: *{total_users}*",
                parse_mode="Markdown",
            )
        except Exception:
            pass


def main_menu_keyboard(is_admin=False):
    rows = [
        [
            InlineKeyboardButton("🛍 Panels & Direct bKash", callback_data="u_panels"),
            InlineKeyboardButton("📂 Latest Files", callback_data="u_latest_files"),
        ],
        [
            InlineKeyboardButton("🧾 My Keys & Orders", callback_data="u_acc"),
            InlineKeyboardButton("🎁 Refer & Support", callback_data="u_ref_sup"),
        ],
    ]
    if is_admin:
        rows.append([InlineKeyboardButton("⚙️ অ্যাডমিন কন্ট্রোল প্যানেল", callback_data="adm_panel")])
    return InlineKeyboardMarkup(rows)


def admin_panel_menu():
    ref_st = "🟢 চালু" if get_setting("ref_enabled", "1") == "1" else "🔴 বন্ধ"
    cust_st = "✍️ কাস্টম কি" if get_setting("custom_key_enabled", "1") == "1" else "📦 স্টক কি"
    maint_st = "🔴 চালু" if is_maintenance() else "🟢 বন্ধ"
    api_st = "🟢 অটো API" if (get_setting("bkash_verify_url", "") or "").strip() else "⚡ ইনস্ট্যান্ট TrxID"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🧩 প্যানেল তৈরি / ডিলিট", callback_data="adm_panels"),
                InlineKeyboardButton("🎛️ ডিউরেশন বাটন ও প্রাইস", callback_data="adm_prices"),
            ],
            [
                InlineKeyboardButton("➕ স্টক কি যোগ", callback_data="adm_addkeys"),
                InlineKeyboardButton("📊 কি স্টক লিস্ট", callback_data="adm_stock_sum"),
            ],
            [
                InlineKeyboardButton("📤 ফাইল যোগ", callback_data="adm_add_file"),
                InlineKeyboardButton("🗑 ফাইল ডিলিট", callback_data="adm_del_file"),
            ],
            [
                InlineKeyboardButton("⏳ পেন্ডিং TrxID", callback_data="adm_pending"),
                InlineKeyboardButton("🧾 বিক্রি ও অর্ডার লগ", callback_data="adm_orders"),
            ],
            [
                InlineKeyboardButton("📲 বিকাশ ও অটো API", callback_data="adm_bkash_cfg"),
                InlineKeyboardButton("👥 ইউজার লিস্ট", callback_data="adm_users"),
            ],
            [
                InlineKeyboardButton(f"🔑 কি মোড: {cust_st}", callback_data="adm_tog_ckey"),
                InlineKeyboardButton(f"🎁 রেফার: {ref_st}", callback_data="adm_tog_ref"),
            ],
            [
                InlineKeyboardButton(f"🚧 মেইনটেনেন্স: {maint_st}", callback_data="adm_tog_maint"),
                InlineKeyboardButton("⚙️ বট সেটিংস", callback_data="adm_settings"),
            ],
            [
                InlineKeyboardButton(f"🤖 পেমেন্ট: {api_st}", callback_data="adm_bkash_cfg"),
                InlineKeyboardButton("📣 ব্রডকাস্ট", callback_data="adm_bcast"),
            ],
            [InlineKeyboardButton("🏠 কাস্টমার মেনু", callback_data="u_home")],
        ]
    )


async def sync_bot_menu_commands(app: Application):
    try:
        await app.bot.set_my_commands([BotCommand("start", "Open main menu")])
    except Exception:
        pass


async def safe_edit(query, text, markup=None):
    try:
        await query.edit_message_text(
            text=text, reply_markup=markup, parse_mode="Markdown", disable_web_page_preview=True
        )
    except Exception:
        try:
            if query.message:
                await query.message.reply_text(
                    text=text, reply_markup=markup, parse_mode="Markdown", disable_web_page_preview=True
                )
        except Exception:
            pass


async def send_home(target_message, user, context: ContextTypes.DEFAULT_TYPE, ref_id=None, clear_reply_kb=True):
    await register_user(user, context, ref_id)
    is_admin = user.id == ADMIN_ID
    if clear_reply_kb:
        await target_message.reply_text("✨ Ready", reply_markup=ReplyKeyboardRemove())
    await target_message.reply_text(
        build_welcome_text(user.id, user.first_name or "Member"),
        reply_markup=main_menu_keyboard(is_admin),
        parse_mode="Markdown",
    )


async def send_latest_files(target_message_or_query, user_id: int, is_callback=False):
    with get_conn() as conn:
        files = conn.execute(
            "SELECT id, title, sector, version_info, file_url, file_size_label FROM latest_files ORDER BY id DESC"
        ).fetchall()

    is_admin = user_id == ADMIN_ID
    back_rows = []
    if is_admin:
        back_rows.append([InlineKeyboardButton("➕ ফাইল যোগ করুন", callback_data="adm_add_file")])
    back_rows.append([InlineKeyboardButton("🏠 Main Menu", callback_data="u_home")])

    header = "📂 *Latest Files & Downloads*\nChoose a download link below:"
    if not files:
        msg = f"{header}\n\n📭 No files available right now."
        kb = InlineKeyboardMarkup(back_rows)
        if is_callback:
            await safe_edit(target_message_or_query, msg, kb)
        else:
            await target_message_or_query.reply_text(msg, reply_markup=kb, parse_mode="Markdown")
        return

    lines = [header, f"\n📦 Total Files: *{len(files)}*"]
    btn_rows = []
    for f in files:
        size_part = f" ({f['file_size_label']})" if f["file_size_label"] else ""
        ver_part = f" • {f['version_info']}" if f["version_info"] else ""
        lines.append(
            f"\n📄 *{f['title']}*{size_part}\n"
            f"   🏷 Sector: `{f['sector']}`{ver_part}\n"
            f"   ⬇️ [Download]({f['file_url']})"
        )
        btn_rows.append([InlineKeyboardButton(f"⬇️ {f['title'][:26]}", url=f["file_url"])])
    for r in back_rows:
        btn_rows.append(r)

    full_txt = "\n".join(lines)
    if is_callback:
        await safe_edit(target_message_or_query, full_txt, InlineKeyboardMarkup(btn_rows))
    else:
        await target_message_or_query.reply_text(
            full_txt,
            reply_markup=InlineKeyboardMarkup(btn_rows),
            parse_mode="Markdown",
            disable_web_page_preview=True,
        )


async def send_panels_list(query, is_admin=False):
    if is_maintenance() and not is_admin:
        await safe_edit(
            query,
            "🚧 *Under Maintenance!*\nDirect key purchases are temporarily paused. Please try again shortly.",
            InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="u_home")]]),
        )
        return

    with get_conn() as conn:
        panels = conn.execute("SELECT * FROM panels ORDER BY id ASC").fetchall()

    rows = []
    for p in panels:
        active = get_enabled_tiers(p)
        min_p = min(get_panel_price(p, t) for t in active)
        rows.append(
            [InlineKeyboardButton(f"🛡️ {p['name']} • From {min_p:.0f} BDT", callback_data=f"open_panel:{p['id']}")]
        )
    if is_admin:
        rows.append([InlineKeyboardButton("➕ নতুন প্যানেল তৈরি করুন", callback_data="adm_add_panel")])
    rows.append([InlineKeyboardButton("🏠 Main Menu", callback_data="u_home")])

    txt = (
        "🛍 *Select a Panel*\n"
        "Pay directly via *bKash* & get your key automatically.\n"
        "👇 Pick a panel:"
    )
    await safe_edit(query, txt, InlineKeyboardMarkup(rows))


async def send_panel_tiers(query, panel_id: int, is_admin=False):
    with get_conn() as conn:
        panel = conn.execute("SELECT * FROM panels WHERE id = ?", (panel_id,)).fetchone()
    if not panel:
        await safe_edit(
            query,
            "⚠️ Panel not found.",
            InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back to Panels", callback_data="u_panels")]]),
        )
        return

    active_tiers = get_enabled_tiers(panel)
    custom_on = get_setting("custom_key_enabled", "1") == "1"
    rows = []
    for t in active_tiers:
        price = get_panel_price(panel, t)
        if custom_on:
            btn_txt = f"✍️ {tier_en(t)} — {price:.0f} BDT (Direct bKash)"
        else:
            with get_conn() as conn:
                stk = conn.execute(
                    "SELECT COUNT(*) AS c FROM keys_stock WHERE panel_id = ? AND tier = ? AND is_sold = 0",
                    (panel_id, t),
                ).fetchone()["c"]
            st_lbl = f" [Stock: {stk}]" if is_admin else ""
            btn_txt = f"📲 {tier_en(t)} — {price:.0f} BDT{st_lbl}"
        rows.append([InlineKeyboardButton(btn_txt, callback_data=f"direct_bkash_start:{panel_id}:{t}")])

    rows.append([InlineKeyboardButton("⬅️ Back to Panels", callback_data="u_panels")])
    desc_txt = f"\n_{panel['description']}_" if panel["description"] else ""
    txt = f"🛡️ *{panel['name']}*{desc_txt}\n\n💎 Select duration to pay directly via *bKash*:"
    await safe_edit(query, txt, InlineKeyboardMarkup(rows))


async def send_admin_panel(target_message, user):
    if user.id != ADMIN_ID:
        await target_message.reply_text("🔒 শুধু অ্যাডমিন এই প্যানেল ব্যবহার করতে পারবেন।")
        return
    with get_conn() as conn:
        u_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        pnl_count = conn.execute("SELECT COUNT(*) AS c FROM panels").fetchone()["c"]
        f_count = conn.execute("SELECT COUNT(*) AS c FROM latest_files").fetchone()["c"]
        avail_keys = conn.execute("SELECT COUNT(*) AS c FROM keys_stock WHERE is_sold = 0").fetchone()["c"]
        sold_keys = conn.execute("SELECT COUNT(*) AS c FROM keys_stock WHERE is_sold = 1").fetchone()["c"]
        pend_trx = conn.execute("SELECT COUNT(*) AS c FROM transactions WHERE status = 'pending'").fetchone()["c"]

    mode_lbl = "কাস্টম কি" if get_setting("custom_key_enabled", "1") == "1" else "স্টক কি"
    maint_lbl = "🔴 চালু" if is_maintenance() else "🟢 বন্ধ"
    api_lbl = "🟢 অটো API চালু" if (get_setting("bkash_verify_url", "") or "").strip() else "⚡ ইনস্ট্যান্ট TrxID অটো"
    txt = (
        "⚙️ *অ্যাডমিন কন্ট্রোল প্যানেল*\n"
        "✨━━━━━━━━━━━━━━━━━━━━✨\n"
        f"• প্যানেল: *{pnl_count}টি* | ইউজার: *{u_count}* | ফাইল: *{f_count}*\n"
        f"• কি মোড: *{mode_lbl}* (প্রিফিক্স: `{get_setting('key_prefix', 'VIP')}`)\n"
        f"• কি: *{avail_keys}* বাকি / *{sold_keys}* বিক্রি | পেন্ডিং: *{pend_trx}*\n"
        f"• বিকাশ নম্বর: `{get_setting('bkash', '017XXXXXXXX')}` ({api_lbl})\n"
        f"• মেইনটেনেন্স: *{maint_lbl}*"
    )
    await target_message.reply_text(txt, reply_markup=admin_panel_menu(), parse_mode="Markdown")


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    context.user_data.clear()
    ref_id = None
    if context.args and context.args[0].startswith("ref_"):
        try:
            ref_id = int(context.args[0].replace("ref_", ""))
        except ValueError:
            ref_id = None
    await send_home(update.message, user, context, ref_id, clear_reply_kb=True)


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    context.user_data.clear()
    await send_admin_panel(update.message, user)


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query:
        return
    await query.answer()
    user = query.from_user
    data = query.data or ""
    is_admin = user.id == ADMIN_ID

    if data == "u_home":
        context.user_data.clear()
        await safe_edit(
            query,
            build_welcome_text(user.id, user.first_name or "Member"),
            main_menu_keyboard(is_admin),
        )
        return

    if data == "u_latest_files":
        await send_latest_files(query, user.id, is_callback=True)
        return

    if data == "u_panels":
        await send_panels_list(query, is_admin=is_admin)
        return

    if data.startswith("open_panel:"):
        panel_id = int(data.split(":", 1)[1])
        await send_panel_tiers(query, panel_id, is_admin=is_admin)
        return

    if data.startswith("direct_bkash_start:"):
        if is_maintenance() and not is_admin:
            await safe_edit(query, "🚧 Bot is currently under maintenance.")
            return
        _, p_str, tier = data.split(":")
        panel_id = int(p_str)
        with get_conn() as conn:
            panel = conn.execute("SELECT * FROM panels WHERE id = ?", (panel_id,)).fetchone()
        if not panel:
            return
        price = get_panel_price(panel, tier)
        bkash_num = get_setting("bkash", "017XXXXXXXX")
        custom_on = get_setting("custom_key_enabled", "1") == "1"
        context.user_data["direct_order"] = {
            "panel_id": panel_id,
            "tier": tier,
            "price": price,
            "custom_word": "",
        }
        if custom_on:
            context.user_data["awaiting"] = "direct_custom_word"
            sample_key = build_final_custom_key(panel["name"], "ABDULLAH", tier)
            txt = (
                f"✍️ *Step 1/2: Custom Key Name*\n"
                f"• Panel: *{panel['name']}*\n"
                f"• Duration: *{tier_en(tier)}*\n"
                f"• Direct bKash Amount: *{price:.0f} BDT*\n\n"
                f"Enter your custom key tag (3–16 letters/numbers, e.g., `ABDULLAH` → `{sample_key}`):"
            )
        else:
            context.user_data["awaiting"] = "direct_bkash_trx"
            txt = (
                f"📲 *Direct bKash Auto Payment*\n"
                f"• Panel: *{panel['name']}*\n"
                f"• Duration: *{tier_en(tier)}*\n"
                f"• Send Money Amount: *{price:.0f} BDT*\n"
                f"• bKash Personal Number: `{bkash_num}`\n\n"
                "Send *{price:.0f} BDT* to the number above, then reply here with your *bKash TrxID* (e.g., `8A7B9C2D1E`) for instant key delivery:"
            )
        await safe_edit(
            query,
            txt,
            InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data=f"open_panel:{panel_id}")]]),
        )
        return

    if data == "u_acc":
        with get_conn() as conn:
            row = conn.execute("SELECT ref_count FROM users WHERE user_id = ?", (user.id,)).fetchone()
            orders = conn.execute("SELECT item_name, amount, delivered_data FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 8", (user.id,)).fetchall()
        refs = int(row["ref_count"]) if row else 0
        lines = [
            "🧾 *My Keys & Orders*",
            f"• User ID: `{user.id}`",
            f"• Referrals: *{refs}*",
        ]
        if orders:
            lines.append("\n🔑 *Delivered Keys:*")
            for o in orders:
                lines.append(f"  • {o['item_name']} — *{float(o['amount']):.0f} BDT*\n    `{o['delivered_data']}`")
        else:
            lines.append("\n📭 No keys purchased yet.")
        await safe_edit(
            query,
            "\n".join(lines),
            InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="u_home")]]),
        )
        return

    if data == "u_ref_sup":
        bot_username = context.bot.username or "Bot"
        link = f"https://t.me/{bot_username}?start=ref_{user.id}"
        sup = get_setting("support_link", "https://t.me/itzabdullah_82")
        bonus = get_setting("ref_bonus", "10")
        st = "🟢 Active" if get_setting("ref_enabled", "1") == "1" else "🔴 Disabled"
        txt = (
            "🎁 *Referral & Support*\n"
            f"• Status: *{st}*\n"
            f"• Referral Reward: *{bonus} BDT*\n"
            f"• Invite Link:\n`{link}`\n\n"
            "Need help? Tap Support below:"
        )
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("💬 Support", url=sup)],
                [InlineKeyboardButton("🏠 Main Menu", callback_data="u_home")],
            ]
        )
        await safe_edit(query, txt, kb)
        return

    if not is_admin:
        await safe_edit(query, "🔒 Admin access only.")
        return

    if data == "adm_panel":
        context.user_data.clear()
        if query.message:
            await send_admin_panel(query.message, user)
        return

    if data == "adm_tog_maint":
        set_setting("maintenance_mode", "0" if is_maintenance() else "1")
        if query.message:
            await send_admin_panel(query.message, user)
        return

    if data == "adm_tog_ckey":
        cur_val = get_setting("custom_key_enabled", "1")
        set_setting("custom_key_enabled", "0" if cur_val == "1" else "1")
        if query.message:
            await send_admin_panel(query.message, user)
        return

    if data == "adm_tog_ref":
        set_setting("ref_enabled", "0" if get_setting("ref_enabled", "1") == "1" else "1")
        if query.message:
            await send_admin_panel(query.message, user)
        return

    if data == "adm_panels":
        with get_conn() as conn:
            panels = conn.execute("SELECT * FROM panels ORDER BY id ASC").fetchall()
        rows = [[InlineKeyboardButton("➕ নতুন প্যানেল তৈরি করুন", callback_data="adm_add_panel")]]
        for p in panels:
            active_lbl = ", ".join(tier_bn(t) for t in get_enabled_tiers(p))
            rows.append([InlineKeyboardButton(f"🗑 ডিলিট: {p['name']} ({active_lbl})", callback_data=f"del_panel:{p['id']}")])
        rows.append([InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="adm_panel")])
        await safe_edit(query, "🧩 *প্যানেল ম্যানেজমেন্ট*\nনতুন প্যানেল তৈরি করুন অথবা ডিলিট করুন:", InlineKeyboardMarkup(rows))
        return

    if data == "adm_add_panel":
        context.user_data["awaiting"] = "adm_add_panel"
        txt = (
            "➕ *নতুন প্যানেল তৈরি করুন*\n"
            "ফরম্যাট: `প্যানেলের নাম | বিবরণ | ১দিনের প্রাইস`\n\n"
            "উদাহরণ:\n`Booyah Hunters | Main-ID safe VIP build | 10`\n\n"
            "তৈরির পর *🎛️ ডিউরেশন বাটন ও প্রাইস* থেকে যেকোনো দিন (১দিন, ৩দিন, ৭দিন, ১৫দিন, ৩০দিন) অন/অফ ও প্রাইস সেট করতে পারবেন।"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("❌ বাতিল", callback_data="adm_panels")]]))
        return

    if data.startswith("del_panel:"):
        pid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            conn.execute("DELETE FROM panels WHERE id = ?", (pid,))
            conn.execute("DELETE FROM keys_stock WHERE panel_id = ?", (pid,))
            conn.commit()
        await safe_edit(query, "✅ প্যানেল ডিলিট হয়েছে।", InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ প্যানেল ম্যানেজমেন্ট", callback_data="adm_panels")]]))
        return

    if data == "adm_prices":
        with get_conn() as conn:
            panels = conn.execute("SELECT * FROM panels ORDER BY id ASC").fetchall()
        rows = []
        for p in panels:
            active_str = ", ".join(f"{tier_bn(t)}:{get_panel_price(p, t):.0f}৳" for t in get_enabled_tiers(p))
            rows.append([InlineKeyboardButton(f"🎛️ {p['name']} ({active_str})", callback_data=f"cfg_panel_tiers:{p['id']}")])
        rows.append([InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="adm_panel")])
        await safe_edit(query, "🎛️ *ডিউরেশন বাটন ও প্রাইস সেটআপ*\nকোন প্যানেলের বাটন চালু/বন্ধ এবং প্রাইস সেট করতে চান?", InlineKeyboardMarkup(rows))
        return

    if data.startswith("cfg_panel_tiers:"):
        pid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            p = conn.execute("SELECT * FROM panels WHERE id = ?", (pid,)).fetchone()
        if not p:
            return
        active_set = set(get_enabled_tiers(p))
        rows = []
        for t in TIERS:
            is_on = t in active_set
            status_icon = "✅ চালু" if is_on else "⬜ বন্ধ"
            pr = get_panel_price(p, t)
            rows.append([
                InlineKeyboardButton(f"{status_icon} {tier_bn(t)} ({pr:.0f}৳)", callback_data=f"tog_ptier:{pid}:{t}"),
                InlineKeyboardButton(f"💲 {tier_bn(t)} প্রাইস", callback_data=f"edit_single_price:{pid}:{t}"),
            ])
        rows.append([InlineKeyboardButton("⬅️ প্যানেল লিস্ট", callback_data="adm_prices")])
        txt = (
            f"🎛️ *{p['name']} — বাটন ও প্রাইস কন্ট্রোল*\n"
            "• বাম পাশের বাটন চাপলে ওই মেয়াদের বাটন কাস্টমারের কাছে *চালু/বন্ধ* হবে (যেমন: শুধু ১ দিন রাখলে বাকিগুলো বন্ধ রাখতে পারবেন)।\n"
            "• ডান পাশের `💲 প্রাইস` চাপলে শুধু ওই মেয়াদের দাম বদলাতে পারবেন।"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup(rows))
        return

    if data.startswith("tog_ptier:"):
        _, p_str, tier = data.split(":")
        pid = int(p_str)
        with get_conn() as conn:
            p = conn.execute("SELECT * FROM panels WHERE id = ?", (pid,)).fetchone()
            if not p:
                return
            current = set(get_enabled_tiers(p))
            if tier in current:
                if len(current) > 1:
                    current.remove(tier)
                else:
                    await query.answer("অন্তত ১টি মেয়াদ চালু থাকতে হবে!", show_alert=True)
                    return
            else:
                current.add(tier)
                if get_panel_price(p, tier) <= 0:
                    conn.execute(f"UPDATE panels SET price_{tier} = ? WHERE id = ?", (10.0, pid))
            ordered = [t for t in TIERS if t in current]
            conn.execute("UPDATE panels SET enabled_tiers = ? WHERE id = ?", (json.dumps(ordered), pid))
            conn.commit()
        new_q = type("Q", (), {"message": query.message, "edit_message_text": query.edit_message_text})()
        # Re-render tier control screen cleanly
        with get_conn() as conn:
            p2 = conn.execute("SELECT * FROM panels WHERE id = ?", (pid,)).fetchone()
        active_set = set(get_enabled_tiers(p2))
        rows = []
        for t in TIERS:
            is_on = t in active_set
            status_icon = "✅ চালু" if is_on else "⬜ বন্ধ"
            pr = get_panel_price(p2, t)
            rows.append([
                InlineKeyboardButton(f"{status_icon} {tier_bn(t)} ({pr:.0f}৳)", callback_data=f"tog_ptier:{pid}:{t}"),
                InlineKeyboardButton(f"💲 {tier_bn(t)} প্রাইস", callback_data=f"edit_single_price:{pid}:{t}"),
            ])
        rows.append([InlineKeyboardButton("⬅️ প্যানেল লিস্ট", callback_data="adm_prices")])
        txt = (
            f"🎛️ *{p2['name']} — বাটন ও প্রাইস কন্ট্রোল*\n"
            "• বাম পাশের বাটন চাপলে ওই মেয়াদের বাটন কাস্টমারের কাছে *চালু/বন্ধ* হবে।\n"
            "• ডান পাশের `💲 প্রাইস` চাপলে শুধু ওই মেয়াদের দাম বদলাতে পারবেন।"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup(rows))
        return

    if data.startswith("edit_single_price:"):
        _, p_str, tier = data.split(":")
        pid = int(p_str)
        with get_conn() as conn:
            p = conn.execute("SELECT * FROM panels WHERE id = ?", (pid,)).fetchone()
        if not p:
            return
        context.user_data["awaiting"] = f"set_one_price:{pid}:{tier}"
        cur_p = get_panel_price(p, tier)
        txt = (
            f"💲 *{p['name']} — {tier_bn(tier)} প্রাইস সেট করুন*\n"
            f"বর্তমান দাম: *{cur_p:.0f} টাকা*\n\n"
            "শুধু নতুন দাম সংখ্যায় পাঠান (যেমন: `10` বা `25`):"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("❌ বাতিল", callback_data=f"cfg_panel_tiers:{pid}")]]))
        return

    if data == "adm_addkeys":
        with get_conn() as conn:
            panels = conn.execute("SELECT id, name FROM panels ORDER BY id ASC").fetchall()
        rows = [[InlineKeyboardButton(f"➕ {p['name']}", callback_data=f"pick_key_panel:{p['id']}")] for p in panels]
        rows.append([InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="adm_panel")])
        await safe_edit(query, "➕ *কোন প্যানেলে স্টক কি যোগ করবেন?*", InlineKeyboardMarkup(rows))
        return

    if data.startswith("pick_key_panel:"):
        pid = int(data.split(":", 1)[1])
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("১ দিন", callback_data=f"add_pkey:{pid}:1d"),
                    InlineKeyboardButton("৩ দিন", callback_data=f"add_pkey:{pid}:3d"),
                    InlineKeyboardButton("৭ দিন", callback_data=f"add_pkey:{pid}:7d"),
                ],
                [
                    InlineKeyboardButton("১৫ দিন", callback_data=f"add_pkey:{pid}:15d"),
                    InlineKeyboardButton("৩০ দিন", callback_data=f"add_pkey:{pid}:30d"),
                ],
                [InlineKeyboardButton("⬅️ পেছনে", callback_data="adm_addkeys")],
            ]
        )
        await safe_edit(query, "মেয়াদ সিলেক্ট করুন:", kb)
        return

    if data.startswith("add_pkey:"):
        _, p_str, tier = data.split(":")
        context.user_data["awaiting"] = f"add_pkey_vals:{p_str}:{tier}"
        await safe_edit(
            query,
            f"*{tier_bn(tier)}*-এর কি কোড পাঠান (প্রতি লাইনে একটি করে):",
            InlineKeyboardMarkup([[InlineKeyboardButton("❌ বাতিল", callback_data="adm_addkeys")]]),
        )
        return

    if data == "adm_stock_sum":
        with get_conn() as conn:
            panels = conn.execute("SELECT * FROM panels ORDER BY id ASC").fetchall()
            lines = ["📊 *কি স্টক সারাংশ*"]
            for p in panels:
                parts = []
                for t in get_enabled_tiers(p):
                    c = conn.execute(
                        "SELECT COUNT(*) AS c FROM keys_stock WHERE panel_id = ? AND tier = ? AND is_sold = 0",
                        (p["id"], t),
                    ).fetchone()["c"]
                    parts.append(f"{tier_bn(t)}:{c}")
                lines.append(f"\n🛡️ *{p['name']}*\n   " + " | ".join(parts))
        await safe_edit(
            query,
            "\n".join(lines),
            InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="adm_panel")]]),
        )
        return

    if data == "adm_add_file":
        context.user_data["awaiting"] = "adm_add_file"
        txt = (
            "📤 *নতুন ফাইল যোগ করুন*\n"
            "`নাম | সেক্টর | ভার্সন/সাইজ | https://লিংক`\n\n"
            "`Internal-v5.3.apk | Android | v5.3 • 5.6 MB | https://example.com/file.apk`"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("❌ বাতিল", callback_data="adm_panel")]]))
        return

    if data == "adm_del_file":
        with get_conn() as conn:
            files = conn.execute("SELECT id, title FROM latest_files ORDER BY id DESC LIMIT 15").fetchall()
        rows = [[InlineKeyboardButton(f"🗑 #{f['id']} {f['title'][:24]}", callback_data=f"del_lfile:{f['id']}")] for f in files]
        rows.append([InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="adm_panel")])
        await safe_edit(query, "🗑 *ফাইল ডিলিট করুন:*", InlineKeyboardMarkup(rows))
        return

    if data.startswith("del_lfile:"):
        fid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            conn.execute("DELETE FROM latest_files WHERE id = ?", (fid,))
            conn.commit()
        await safe_edit(query, f"✅ ফাইল `#{fid}` ডিলিট হয়েছে।", InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="adm_panel")]]))
        return

    if data == "adm_bkash_cfg":
        api_url = (get_setting("bkash_verify_url", "") or "").strip()
        mode_str = "🟢 অটো bKash API চালু" if api_url else "⚡ ডিরেক্ট TrxID অটো ডেলিভারি (API ছাড়া)"
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("📲 বিকাশ নম্বর সেট", callback_data="set_cfg:bkash"),
                    InlineKeyboardButton("🔗 অটো API URL সেট", callback_data="set_cfg:bkash_verify_url"),
                ],
                [
                    InlineKeyboardButton("🔑 API Key সেট", callback_data="set_cfg:bkash_api_key"),
                    InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="adm_panel"),
                ],
            ]
        )
        txt = (
            "📲 *ডিরেক্ট বিকাশ পেমেন্ট সেটিংস*\n"
            f"• বিকাশ নম্বর: `{get_setting('bkash', '017XXXXXXXX')}`\n"
            f"• বর্তমান মোড: *{mode_str}*\n"
            f"• API URL: `{api_url or 'সেট করা নেই'}`\n\n"
            "API URL খালি থাকলে ইউজার সঠিক ফরম্যাটে বিকাশ TrxID পাঠালেই সাথে সাথে কি পেয়ে যাবে (এবং অ্যাডমিনের কাছে নোটিফিকেশন যাবে)। API URL দিলে সার্ভার থেকে ভেরিফাই করে কি দেবে।"
        )
        await safe_edit(query, txt, kb)
        return

    if data == "adm_pending":
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT id, user_id, method, amount, trx_id FROM transactions WHERE status = 'pending' ORDER BY id ASC LIMIT 5"
            ).fetchall()
        if not rows:
            await safe_edit(
                query,
                "✅ কোনো পেন্ডিং TrxID নেই।",
                InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="adm_panel")]]),
            )
            return
        for r in rows:
            kb = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("✅ অনুমোদন", callback_data=f"trx_ok:{r['id']}"),
                        InlineKeyboardButton("❌ বাতিল", callback_data=f"trx_no:{r['id']}"),
                    ]
                ]
            )
            if query.message:
                await query.message.reply_text(
                    f"🧾 *TrxID #{r['id']}*\n• ইউজার: `{r['user_id']}`\n• {r['method']} | *{float(r['amount']):.0f} টাকা*\n• TrxID: `{r['trx_id']}`",
                    parse_mode="Markdown",
                    reply_markup=kb,
                )
        return

    if data.startswith("trx_ok:") or data.startswith("trx_no:"):
        approved = data.startswith("trx_ok:")
        row_id = int(data.split(":", 1)[1])
        with get_conn() as conn:
            r = conn.execute("SELECT user_id, amount, trx_id, status FROM transactions WHERE id = ?", (row_id,)).fetchone()
            if not r or r["status"] != "pending":
                await safe_edit(query, "⚠️ এটি আগেই প্রসেস করা হয়েছে।")
                return
            t_uid, amt, trx_code = r["user_id"], float(r["amount"]), r["trx_id"]
            if approved:
                conn.execute("UPDATE transactions SET status = 'approved' WHERE id = ?", (row_id,))
                conn.commit()
                await safe_edit(query, f"✅ `{trx_code}` অনুমোদিত হয়েছে।")
                try:
                    await context.bot.send_message(
                        chat_id=t_uid,
                        text=f"✅ *Payment Approved!*\nTrxID `{trx_code}` (*{amt:.0f} BDT*) has been verified.",
                        parse_mode="Markdown",
                    )
                except Exception:
                    pass
            else:
                conn.execute("UPDATE transactions SET status = 'rejected' WHERE id = ?", (row_id,))
                conn.commit()
                await safe_edit(query, f"❌ `{trx_code}` বাতিল করা হয়েছে।")
                try:
                    await context.bot.send_message(
                        chat_id=t_uid,
                        text=f"❌ *Payment Rejected!*\nTrxID: `{trx_code}`",
                        parse_mode="Markdown",
                    )
                except Exception:
                    pass
        return

    if data == "adm_orders":
        with get_conn() as conn:
            orders = conn.execute("SELECT user_id, item_name, amount, delivered_data FROM orders ORDER BY id DESC LIMIT 10").fetchall()
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="adm_panel")]])
        lines = ["🧾 *বিক্রিত কি ও অর্ডার হিস্ট্রি*"]
        for o in orders:
            lines.append(f"• `{o['user_id']}` → *{o['item_name']}* (*{float(o['amount']):.0f} BDT*) (`{o['delivered_data']}`)")
        if len(lines) == 1:
            lines.append("এখনো কোনো অর্ডার হয়নি।")
        await safe_edit(query, "\n".join(lines), kb)
        return

    if data == "adm_users":
        with get_conn() as conn:
            rows = conn.execute("SELECT user_id, first_name, ref_count FROM users ORDER BY joined_at DESC LIMIT 12").fetchall()
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="adm_panel")]])
        txt = "👥 *ইউজার লিস্ট*\n" + "\n".join(
            f"• `{r['user_id']}` — {r['first_name'] or 'Member'} (রেফার: *{int(r['ref_count'])}*)" for r in rows
        )
        await safe_edit(query, txt, kb)
        return

    if data == "adm_settings":
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("বট নাম", callback_data="set_cfg:brand_name"),
                    InlineKeyboardButton("কি প্রিফিক্স", callback_data="set_cfg:key_prefix"),
                ],
                [
                    InlineKeyboardButton("বিকাশ নম্বর", callback_data="set_cfg:bkash"),
                    InlineKeyboardButton("সাপোর্ট লিংক", callback_data="set_cfg:support_link"),
                ],
                [
                    InlineKeyboardButton("ওয়েলকাম নোট", callback_data="set_cfg:welcome_note"),
                    InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="adm_panel"),
                ],
            ]
        )
        txt = (
            "⚙️ *বট সেটিংস*\n"
            f"• নাম: *{get_setting('brand_name', BRAND_NAME)}*\n"
            f"• কি প্রিফিক্স: `{get_setting('key_prefix', 'VIP')}`\n"
            f"• বিকাশ নম্বর: `{get_setting('bkash')}`"
        )
        await safe_edit(query, txt, kb)
        return

    if data.startswith("set_cfg:"):
        k = data.split(":", 1)[1]
        context.user_data["awaiting"] = f"cfg:{k}"
        await safe_edit(
            query,
            f"`{k}`-এর নতুন মান পাঠান (বর্তমান: `{get_setting(k)}`):",
            InlineKeyboardMarkup([[InlineKeyboardButton("❌ বাতিল", callback_data="adm_panel")]]),
        )
        return

    if data == "adm_bcast":
        context.user_data["awaiting"] = "broadcast"
        await safe_edit(
            query,
            "📣 সব ইউজারকে পাঠানোর মেসেজ লিখুন:",
            InlineKeyboardMarkup([[InlineKeyboardButton("❌ বাতিল", callback_data="adm_panel")]]),
        )
        return


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return

    text = (update.message.text or "").strip()
    awaiting = context.user_data.get("awaiting")

    if text in ("🔵 Start", "Start", "/start"):
        context.user_data.clear()
        await send_home(update.message, user, context, clear_reply_kb=True)
        return

    if not awaiting:
        return

    if awaiting == "direct_custom_word":
        order = context.user_data.get("direct_order") or {}
        if not order:
            context.user_data.pop("awaiting", None)
            return
        word = sanitize_custom_text(text)
        if len(word) < 3:
            await update.message.reply_text(
                "⚠️ Enter at least 3 letters or numbers (e.g., `ABDULLAH` or `VIP2026`).",
                parse_mode="Markdown",
            )
            return
        order["custom_word"] = word
        context.user_data["direct_order"] = order
        context.user_data["awaiting"] = "direct_bkash_trx"
        with get_conn() as conn:
            panel = conn.execute("SELECT name FROM panels WHERE id = ?", (order["panel_id"],)).fetchone()
        p_name = panel["name"] if panel else "Panel"
        price = float(order["price"])
        bkash_num = get_setting("bkash", "017XXXXXXXX")
        final_preview = build_final_custom_key(p_name, word, order["tier"])
        await update.message.reply_text(
            f"📲 *Step 2/2: Direct bKash Payment*\n"
            f"• Panel: *{p_name}* ({tier_en(order['tier'])})\n"
            f"• Key Tag: `{word}` → `{final_preview}`\n"
            f"• Send Money: *{price:.0f} BDT*\n"
            f"• bKash Number: `{bkash_num}`\n\n"
            "Send *{price:.0f} BDT* to the bKash number above, then enter your *TrxID* (e.g., `8A7B9C2D1E`) to get your key automatically:",
            parse_mode="Markdown",
        )
        return

    if awaiting == "direct_bkash_trx":
        order = context.user_data.get("direct_order") or {}
        if not order:
            context.user_data.pop("awaiting", None)
            return
        clean_trx = text.upper()
        if not validate_trx_id(clean_trx):
            await update.message.reply_text(
                "🚫 *Invalid TrxID!*\nEnter an 8–15 character alphanumeric TrxID containing both letters and numbers (e.g., `8A7B9C2D1E`).",
                parse_mode="Markdown",
            )
            return

        with get_conn() as conn:
            dup = conn.execute("SELECT id FROM transactions WHERE trx_id = ?", (clean_trx,)).fetchone()
            if dup:
                await update.message.reply_text(
                    f"🚫 *This TrxID (`{clean_trx}`) has already been used!*",
                    parse_mode="Markdown",
                )
                return

            panel = conn.execute("SELECT * FROM panels WHERE id = ?", (order["panel_id"],)).fetchone()
            if not panel:
                context.user_data.pop("awaiting", None)
                context.user_data.pop("direct_order", None)
                return

            tier = order["tier"]
            price = get_panel_price(panel, tier)
            custom_word = order.get("custom_word", "")

            api_url = (get_setting("bkash_verify_url", "") or "").strip()
            if api_url:
                ok_api, api_msg = verify_bkash_auto(clean_trx, price)
                if not ok_api:
                    await update.message.reply_text(
                        f"⚠️ *bKash Payment Not Verified:* {api_msg}\nPlease check your TrxID or amount (*{price:.0f} BDT*) and try again.",
                        parse_mode="Markdown",
                    )
                    return

            ok_deliv, delivered_key = deliver_key_to_user(conn, user.id, panel, tier, custom_word)
            if not ok_deliv:
                await update.message.reply_text(
                    "⚠️ No stock keys available for this duration right now. Please contact support.",
                    parse_mode="Markdown",
                )
                return

            conn.execute(
                "INSERT INTO transactions (user_id, method, amount, trx_id, status) VALUES (?, 'bKash-Direct', ?, ?, 'auto_approved')",
                (user.id, price, clean_trx),
            )
            conn.commit()

        context.user_data.pop("awaiting", None)
        context.user_data.pop("direct_order", None)

        await update.message.reply_text(
            "🎉 *Direct bKash Payment Confirmed & Key Delivered!*\n"
            f"• Panel: *{panel['name']}*\n"
            f"• Duration: *{tier_en(tier)}*\n"
            f"• Amount: *{price:.0f} BDT*\n"
            f"• TrxID: `{clean_trx}`\n"
            f"• Your Key: `{delivered_key}`",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"⚡ *ডিরেক্ট বিকাশ অটো কি ডেলিভারি*\n"
                    f"• ইউজার: `{user.id}`\n"
                    f"• প্যানেল: *{panel['name']}* ({tier_en(tier)})\n"
                    f"• প্রাইস: *{price:.0f} BDT*\n"
                    f"• TrxID: `{clean_trx}`\n"
                    f"• কি: `{delivered_key}`"
                ),
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if user.id != ADMIN_ID:
        return

    context.user_data.pop("awaiting", None)

    if awaiting == "adm_add_panel":
        parts = [p.strip() for p in text.split("|")]
        if not parts[0]:
            await update.message.reply_text(
                "⚠️ ফরম্যাট: `প্যানেলের নাম | বিবরণ | ১দিনের প্রাইস`\nউদাহরণ: `Booyah Hunters | Main-ID safe VIP build | 10`",
                reply_markup=admin_panel_menu(),
                parse_mode="Markdown",
            )
            return
        name = parts[0]
        desc = parts[1] if len(parts) > 1 and parts[1] else "VIP Panel"
        p_1d = 10.0
        if len(parts) > 2 and parts[2]:
            try:
                p_1d = float(parts[2])
            except ValueError:
                p_1d = 10.0
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO panels (name, description, price_1d, price_3d, price_7d, price_15d, price_30d, enabled_tiers) VALUES (?, ?, ?, 0.0, 0.0, 0.0, 0.0, '[\"1d\"]')",
                (name, desc, p_1d),
            )
            conn.commit()
        await update.message.reply_text(
            f"✅ *{name}* প্যানেল তৈরি হয়েছে! শুধু *১ দিন ({p_1d:.0f} BDT)* চালু আছে। চাইলে *🎛️ ডিউরেশন বাটন ও প্রাইস* থেকে অন্য দিনও চালু করতে পারেন।",
            reply_markup=admin_panel_menu(),
            parse_mode="Markdown",
        )
        return

    if awaiting.startswith("set_one_price:"):
        _, p_str, tier = awaiting.split(":")
        pid = int(p_str)
        try:
            new_pr = float(text)
            if new_pr < 0:
                raise ValueError()
        except ValueError:
            await update.message.reply_text("⚠️ সঠিক প্রাইস সংখ্যায় লিখুন (যেমন: `10` বা `50`)।", reply_markup=admin_panel_menu(), parse_mode="Markdown")
            return
        with get_conn() as conn:
            conn.execute(f"UPDATE panels SET price_{tier} = ? WHERE id = ?", (new_pr, pid))
            conn.commit()
        await update.message.reply_text(f"✅ *{tier_bn(tier)}*-এর প্রাইস *{new_pr:.0f} টাকা* সেট করা হয়েছে!", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        return

    if awaiting.startswith("add_pkey_vals:"):
        _, p_str, tier = awaiting.split(":")
        pid = int(p_str)
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        added = 0
        with get_conn() as conn:
            for k in lines:
                cur = conn.execute("INSERT OR IGNORE INTO keys_stock (panel_id, tier, key_value) VALUES (?, ?, ?)", (pid, tier, k))
                if cur.rowcount > 0:
                    added += 1
            conn.commit()
        await update.message.reply_text(f"✅ *{tier_bn(tier)}*-তে *{added}*টি স্টক কি যোগ হয়েছে।", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        return

    if awaiting == "adm_add_file":
        parts = [p.strip() for p in text.split("|")]
        if len(parts) < 4 or not parts[0] or not parts[3]:
            await update.message.reply_text(
                "⚠️ ফরম্যাট: `নাম | সেক্টর | ভার্সন/সাইজ | https://লিংক`",
                reply_markup=admin_panel_menu(),
                parse_mode="Markdown",
            )
            return
        title, sector, ver_size, url = parts[0], parts[1], parts[2], parts[3]
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO latest_files (title, sector, version_info, file_url, file_size_label) VALUES (?, ?, ?, ?, ?)",
                (title, sector, ver_size, url, ver_size),
            )
            conn.commit()
        await update.message.reply_text(f"✅ *{title}* ফাইল যোগ হয়েছে।", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        return

    if awaiting.startswith("cfg:"):
        cfg_key = awaiting.split(":", 1)[1]
        set_setting(cfg_key, text)
        await update.message.reply_text(f"✅ `{cfg_key}` সেটিংস আপডেট হয়েছে।", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        return

    if awaiting == "broadcast":
        with get_conn() as conn:
            users = conn.execute("SELECT user_id FROM users").fetchall()
        sent = 0
        for row in users:
            try:
                await context.bot.send_message(chat_id=row["user_id"], text=text, parse_mode="Markdown")
                sent += 1
            except Exception:
                pass
        await update.message.reply_text(f"📣 *{sent}* / *{len(users)}* জন ইউজারকে মেসেজ পাঠানো হয়েছে।", reply_markup=admin_panel_menu(), parse_mode="Markdown")


def main():
    init_db()
    start_keep_alive_server()
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(sync_bot_menu_commands)
        .build()
    )
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    logger.info("Premium Panel Hub Bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
