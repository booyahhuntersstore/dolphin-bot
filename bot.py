import logging
import os
import re
import sqlite3
import threading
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
BRAND_NAME = "LOW PRICE DOLPHIN"
DB_NAME = "dolphin_sales.db"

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
        self.wfile.write(b"Dolphin Control Bot is alive!")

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
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                price REAL NOT NULL,
                description TEXT DEFAULT '',
                file_url TEXT DEFAULT '',
                stock_count INTEGER DEFAULT 999
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS keys_stock (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER,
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
                sector TEXT DEFAULT 'সাধারণ',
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
            "price_1d": "100",
            "price_3d": "250",
            "price_7d": "500",
            "price_15d": "900",
            "price_30d": "1500",
            "ref_enabled": "1",
            "ref_bonus": "10",
            "auto_approve": "0",
            "custom_key_enabled": "1",
            "key_prefix": "DOLPHIN",
            "bkash": "017XXXXXXXX",
            "nagad": "018XXXXXXXX",
            "support_link": "https://t.me/itzabdullah_82",
            "welcome_note": "ইনস্ট্যান্ট কি, লেটেস্ট ফাইল ও দ্রুত ব্যালেন্স টপ-আপ।",
        }
        for k, v in defaults.items():
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v)
            )
        cur.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES ('auto_approve', '0')"
        )

        if cur.execute("SELECT COUNT(*) AS c FROM latest_files").fetchone()["c"] == 0:
            sample_files = [
                (
                    "Internal-5.2xx.apk",
                    "অ্যান্ড্রয়েড",
                    "v5.2xx • ৫.৪ MB APK",
                    "https://example.com/Internal-5.2xx.apk",
                    "৫.৪ MB APK",
                ),
                (
                    "Free Fire MAX 2.133.1.apks",
                    "ফ্রি ফায়ার ম্যাক্স",
                    "v2.133.1 • ৩৯৬.৩ MB APKS",
                    "https://example.com/Free-Fire-MAX-2.133.1.apks",
                    "৩৯৬.৩ MB APKS",
                ),
            ]
            cur.executemany(
                "INSERT INTO latest_files (title, sector, version_info, file_url, file_size_label) VALUES (?, ?, ?, ?, ?)",
                sample_files,
            )

        if cur.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"] == 0:
            sample_prods = [
                (
                    "ডলফিন ভিআইপি প্যাক",
                    299.0,
                    "লেটেস্ট বিল্ড ও সেটআপ গাইডসহ সম্পূর্ণ প্যাক।",
                    "https://example.com/dolphin-vip-pack",
                    50,
                ),
                (
                    "ডলফিন কনফিগ বান্ডেল",
                    150.0,
                    "অপ্টিমাইজড কনফিগ প্যাক।",
                    "https://example.com/dolphin-config-bundle",
                    100,
                ),
            ]
            cur.executemany(
                "INSERT INTO products (name, price, description, file_url, stock_count) VALUES (?, ?, ?, ?, ?)",
                sample_prods,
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


def build_final_custom_key(custom_word: str, tier: str) -> str:
    prefix = sanitize_custom_text(get_setting("key_prefix", "DOLPHIN")) or "DOLPHIN"
    return f"{prefix}-{custom_word}-{tier.upper()}"


def tier_bangla(tier: str) -> str:
    mapping = {
        "1d": "১ দিন",
        "3d": "৩ দিন",
        "7d": "৭ দিন",
        "15d": "১৫ দিন",
        "30d": "৩০ দিন",
    }
    return mapping.get(tier.lower(), tier.upper())


def build_welcome_text(user_id: int, first_name: str) -> str:
    note = get_setting(
        "welcome_note",
        "ইনস্ট্যান্ট কি, লেটেস্ট ফাইল ও দ্রুত ব্যালেন্স টপ-আপ।",
    )
    return (
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🐬 *{BRAND_NAME}* 🐬\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👋 স্বাগতম, *{first_name or 'ইউজার'}*!\n"
        f"🆔 আইডি: `{user_id}`\n"
        f"_{note}_\n\n"
        "👇 নিচ থেকে অপশন বেছে নিন:"
    )


async def register_user(user, context: ContextTypes.DEFAULT_TYPE, ref_id=None):
    valid_ref = None
    bonus_added = 0.0
    is_new = False

    with get_conn() as conn:
        cur = conn.cursor()
        existing = cur.execute(
            "SELECT user_id FROM users WHERE user_id = ?", (user.id,)
        ).fetchone()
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
                text=(
                    f"🎉 *রেফারেল বোনাস!*\n"
                    f"ইউজার: `{user.id}`\n"
                    f"💰 +{bonus_added:.0f} টাকা"
                ),
                parse_mode="Markdown",
            )
        except Exception:
            pass

    if is_new:
        try:
            total_users = get_conn().execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"✨ *নতুন ইউজার*\n"
                    f"• আইডি: `{user.id}`\n"
                    f"• মোট ইউজার: *{total_users}*"
                ),
                parse_mode="Markdown",
            )
        except Exception:
            pass


def get_key_stock_count(tier):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM keys_stock WHERE tier = ? AND is_sold = 0", (tier,)
        ).fetchone()
        return row["c"] if row else 0


def main_menu_keyboard(is_admin=False):
    rows = [
        [
            InlineKeyboardButton("📁 লেটেস্ট ফাইল", callback_data="u_latest_files"),
            InlineKeyboardButton("🛍 স্টোর", callback_data="u_store"),
        ],
        [
            InlineKeyboardButton("🔑 কি কিনুন", callback_data="u_buy_keys"),
            InlineKeyboardButton("💳 ব্যালেন্স যোগ", callback_data="u_addbal"),
        ],
        [
            InlineKeyboardButton("👤 একাউন্ট", callback_data="u_acc"),
            InlineKeyboardButton("🎁 রেফার ও সাপোর্ট", callback_data="u_ref_sup"),
        ],
    ]
    if is_admin:
        rows.append([InlineKeyboardButton("⚙️ অ্যাডমিন প্যানেল", callback_data="adm_panel")])
    return InlineKeyboardMarkup(rows)


def buy_tier_menu(is_admin=False):
    tiers = [
        ("1d", "⚡ ১ দিন"),
        ("3d", "🔥 ৩ দিন"),
        ("7d", "💎 ৭ দিন"),
        ("15d", "👑 ১৫ দিন"),
        ("30d", "🚀 ৩০ দিন"),
    ]
    custom_on = get_setting("custom_key_enabled", "1") == "1"
    rows = []
    for code, label in tiers:
        price = get_setting(f"price_{code}", "0")
        if custom_on:
            btn_text = f"✍️ {label} — {price} টাকা"
            cb = f"custom_key_tier:{code}"
        else:
            if is_admin:
                stock = get_key_stock_count(code)
                st = f"স্টক: {stock}" if stock > 0 else "স্টক শেষ"
                btn_text = f"{label} — {price} টাকা ({st})"
            else:
                btn_text = f"{label} — {price} টাকা"
            cb = f"buy_tier:{code}"
        rows.append([InlineKeyboardButton(btn_text, callback_data=cb)])
    rows.append([InlineKeyboardButton("🔙 মূল মেনু", callback_data="u_home")])
    return InlineKeyboardMarkup(rows)


def admin_panel_menu():
    ref_st = "🟢 চালু" if get_setting("ref_enabled", "1") == "1" else "🔴 বন্ধ"
    pay_st = "⚡ অটো" if get_setting("auto_approve", "0") == "1" else "🛡 ম্যানুয়াল"
    cust_st = "✍️ কাস্টম" if get_setting("custom_key_enabled", "1") == "1" else "📦 স্টক"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📁 ফাইল যোগ", callback_data="adm_add_file"),
                InlineKeyboardButton("🗑 ফাইল ডিলিট", callback_data="adm_del_file"),
            ],
            [
                InlineKeyboardButton("🛍 প্রোডাক্ট যোগ", callback_data="adm_add_prod"),
                InlineKeyboardButton("🗑 প্রোডাক্ট ডিলিট", callback_data="adm_del_prod"),
            ],
            [
                InlineKeyboardButton("➕ কি যোগ", callback_data="adm_addkeys"),
                InlineKeyboardButton("🔑 কি স্টক", callback_data="adm_stock_sum"),
            ],
            [
                InlineKeyboardButton("🧾 পেন্ডিং", callback_data="adm_pending"),
                InlineKeyboardButton("📦 অর্ডার", callback_data="adm_orders"),
            ],
            [
                InlineKeyboardButton("💵 ব্যালেন্স দিন", callback_data="adm_addbal"),
                InlineKeyboardButton("👥 ইউজার", callback_data="adm_users"),
            ],
            [
                InlineKeyboardButton(f"✍️ কি মোড: {cust_st}", callback_data="adm_tog_ckey"),
                InlineKeyboardButton(f"🎁 রেফার: {ref_st}", callback_data="adm_tog_ref"),
            ],
            [
                InlineKeyboardButton(f"💳 পেমেন্ট: {pay_st}", callback_data="adm_tog_pay"),
                InlineKeyboardButton("⚙️ সেটিংস", callback_data="adm_settings"),
            ],
            [
                InlineKeyboardButton("📣 ব্রডকাস্ট", callback_data="adm_bcast"),
                InlineKeyboardButton("🔙 মূল মেনু", callback_data="u_home"),
            ],
        ]
    )


async def sync_bot_menu_commands(app: Application):
    try:
        await app.bot.set_my_commands([BotCommand("start", "শুরু করুন")])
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
        await target_message.reply_text(
            "🔄 মেনু প্রস্তুত",
            reply_markup=ReplyKeyboardRemove(),
        )
    await target_message.reply_text(
        build_welcome_text(user.id, user.first_name or "ইউজার"),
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
        back_rows.append([InlineKeyboardButton("➕ ফাইল যোগ", callback_data="adm_add_file")])
    back_rows.append([InlineKeyboardButton("🔙 মূল মেনু", callback_data="u_home")])

    header = "📁 *লেটেস্ট ফাইল*\nনিচে আপনার সেক্টর / ভার্সন বেছে নিন:"

    if not files:
        msg = f"{header}\n\nএই মুহূর্তে কোনো ফাইল নেই।"
        kb = InlineKeyboardMarkup(back_rows)
        if is_callback:
            await safe_edit(target_message_or_query, msg, kb)
        else:
            await target_message_or_query.reply_text(msg, reply_markup=kb, parse_mode="Markdown")
        return

    lines = [header, f"\n📊 মোট *{len(files)}*টি ফাইল:"]
    btn_rows = []
    for f in files:
        size_part = f" ({f['file_size_label']})" if f["file_size_label"] else ""
        ver_part = f" • {f['version_info']}" if f["version_info"] else ""
        lines.append(
            f"\n📄 *{f['title']}*{size_part}\n"
            f"   সেক্টর: `{f['sector']}`{ver_part}\n"
            f"   ⬇️ [ডাউনলোড করুন]({f['file_url']})"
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


async def send_store_products(target_message_or_query, user_id: int, is_callback=False):
    with get_conn() as conn:
        prods = conn.execute(
            "SELECT id, name, price, description, stock_count FROM products ORDER BY id ASC"
        ).fetchall()

    is_admin = user_id == ADMIN_ID
    rows = []
    for p in prods:
        if is_admin:
            st_txt = f"স্টক: {p['stock_count']}" if p["stock_count"] > 0 else "স্টক শেষ"
            btn_txt = f"🛍 {p['name'][:22]} — {float(p['price']):.0f} টাকা ({st_txt})"
        else:
            btn_txt = f"🛍 {p['name'][:26]} — {float(p['price']):.0f} টাকা"
        rows.append([InlineKeyboardButton(btn_txt, callback_data=f"buy_prod:{p['id']}")])
    if is_admin:
        rows.append([InlineKeyboardButton("➕ প্রোডাক্ট যোগ", callback_data="adm_add_prod")])
    rows.append([InlineKeyboardButton("🔙 মূল মেনু", callback_data="u_home")])

    txt = "🛍 *স্টোর প্রোডাক্ট*\nব্যালেন্স দিয়ে কিনতে একটি প্রোডাক্ট সিলেক্ট করুন:"
    if is_callback:
        await safe_edit(target_message_or_query, txt, InlineKeyboardMarkup(rows))
    else:
        await target_message_or_query.reply_text(txt, reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown")


async def send_admin_panel(target_message, user):
    if user.id != ADMIN_ID:
        await target_message.reply_text("🔒 শুধু অ্যাডমিন এই প্যানেল ব্যবহার করতে পারবেন।")
        return
    with get_conn() as conn:
        u_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        f_count = conn.execute("SELECT COUNT(*) AS c FROM latest_files").fetchone()["c"]
        p_count = conn.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"]
        avail_keys = conn.execute("SELECT COUNT(*) AS c FROM keys_stock WHERE is_sold = 0").fetchone()["c"]
        sold_keys = conn.execute("SELECT COUNT(*) AS c FROM keys_stock WHERE is_sold = 1").fetchone()["c"]
        pend_trx = conn.execute("SELECT COUNT(*) AS c FROM transactions WHERE status = 'pending'").fetchone()["c"]
    mode_lbl = "কাস্টম নামের কি" if get_setting("custom_key_enabled", "1") == "1" else "স্টক কি"
    txt = (
        "🛠 *অ্যাডমিন কন্ট্রোল প্যানেল*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• ইউজার: *{u_count}* | ফাইল: *{f_count}* | প্রোডাক্ট: *{p_count}*\n"
        f"• কি মোড: *{mode_lbl}* (প্রিফিক্স: `{get_setting('key_prefix', 'DOLPHIN')}`)\n"
        f"• কি: *{avail_keys}* বাকি / *{sold_keys}* বিক্রি | পেন্ডিং: *{pend_trx}*"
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
            build_welcome_text(user.id, user.first_name or "ইউজার"),
            main_menu_keyboard(is_admin),
        )
        return

    if data == "u_latest_files":
        await send_latest_files(query, user.id, is_callback=True)
        return

    if data == "u_store":
        await send_store_products(query, user.id, is_callback=True)
        return

    if data.startswith("buy_prod:"):
        pid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            prod = conn.execute(
                "SELECT id, name, price, description, file_url, stock_count FROM products WHERE id = ?", (pid,)
            ).fetchone()
            if not prod:
                await safe_edit(
                    query,
                    "⚠️ প্রোডাক্ট পাওয়া যায়নি।",
                    InlineKeyboardMarkup([[InlineKeyboardButton("🔙 স্টোর", callback_data="u_store")]]),
                )
                return
            if int(prod["stock_count"]) <= 0:
                await safe_edit(
                    query,
                    "❌ স্টক শেষ!",
                    InlineKeyboardMarkup([[InlineKeyboardButton("🔙 স্টোর", callback_data="u_store")]]),
                )
                return
            u_row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user.id,)).fetchone()
            bal = float(u_row["balance"]) if u_row else 0.0
            price = float(prod["price"])
            if bal < price:
                kb = InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("💳 ব্যালেন্স যোগ করুন", callback_data="u_addbal")],
                        [InlineKeyboardButton("🔙 স্টোর", callback_data="u_store")],
                    ]
                )
                await safe_edit(
                    query,
                    "❌ *ব্যালেন্স কম!*\n"
                    f"প্রয়োজন: *{price:.0f} টাকা* | আপনার আছে: *{bal:.0f} টাকা*।",
                    kb,
                )
                return

            conn.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (price, user.id))
            conn.execute("UPDATE products SET stock_count = stock_count - 1 WHERE id = ?", (pid,))
            conn.execute(
                "INSERT INTO orders (user_id, item_type, item_name, amount, delivered_data) VALUES (?, 'product', ?, ?, ?)",
                (user.id, prod["name"], price, prod["file_url"]),
            )
            conn.commit()

        await safe_edit(
            query,
            "✅ *অর্ডার সম্পন্ন হয়েছে!*\n"
            f"• আইটেম: *{prod['name']}*\n"
            f"• পরিশোধ: *{price:.0f} টাকা*\n"
            f"• লিংক: [এখানে ক্লিক করুন]({prod['file_url']})",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 মূল মেনু", callback_data="u_home")]]),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🛒 *প্রোডাক্ট বিক্রি হয়েছে*\n• ইউজার: `{user.id}`\n• আইটেম: *{prod['name']}* (*{price:.0f} টাকা*)",
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if data == "u_buy_keys":
        custom_on = get_setting("custom_key_enabled", "1") == "1"
        if custom_on:
            txt = (
                "🔑 *নিজের পছন্দের কি কিনুন*\n"
                "নিচে মেয়াদ সিলেক্ট করুন — এরপর নিজের নাম বা পছন্দের যেকোনো লেখা লিখে কি বানিয়ে নিন!"
            )
        else:
            txt = "🔑 *কি কিনুন*\nনিচে একটি কি প্যাকেজ সিলেক্ট করুন:"
        await safe_edit(query, txt, buy_tier_menu(is_admin))
        return

    if data.startswith("custom_key_tier:"):
        tier = data.split(":", 1)[1]
        price = float(get_setting(f"price_{tier}", "0"))
        with get_conn() as conn:
            u_row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user.id,)).fetchone()
            bal = float(u_row["balance"]) if u_row else 0.0
            if bal < price:
                kb = InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("💳 ব্যালেন্স যোগ করুন", callback_data="u_addbal")],
                        [InlineKeyboardButton("🔙 পেছনে", callback_data="u_buy_keys")],
                    ]
                )
                await safe_edit(
                    query,
                    "❌ *ব্যালেন্স কম!*\n"
                    f"প্রয়োজন: *{price:.0f} টাকা* | আপনার আছে: *{bal:.0f} টাকা*।",
                    kb,
                )
                return

        context.user_data["awaiting"] = f"custom_key_word:{tier}"
        prefix = sanitize_custom_text(get_setting("key_prefix", "DOLPHIN")) or "DOLPHIN"
        txt = (
            f"✍️ *কাস্টম কি ({tier_bangla(tier)}) — {price:.0f} টাকা*\n"
            f"আপনার নাম বা পছন্দের লেখা পাঠান (৩–১৬ অক্ষর/নম্বর, যেমন: `ABDULLAH` → `{prefix}-ABDULLAH-{tier.upper()}`):"
        )
        await safe_edit(
            query,
            txt,
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 বাতিল", callback_data="u_buy_keys")]]),
        )
        return

    if data.startswith("buy_tier:"):
        tier = data.split(":", 1)[1]
        price = float(get_setting(f"price_{tier}", "0"))
        with get_conn() as conn:
            u_row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user.id,)).fetchone()
            bal = float(u_row["balance"]) if u_row else 0.0
            if bal < price:
                kb = InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("💳 ব্যালেন্স যোগ করুন", callback_data="u_addbal")],
                        [InlineKeyboardButton("🔙 পেছনে", callback_data="u_buy_keys")],
                    ]
                )
                await safe_edit(
                    query,
                    "❌ *ব্যালেন্স কম!*\n"
                    f"প্রয়োজন: *{price:.0f} টাকা* | আপনার আছে: *{bal:.0f} টাকা*।",
                    kb,
                )
                return

            key_row = conn.execute(
                "SELECT id, key_value FROM keys_stock WHERE tier = ? AND is_sold = 0 ORDER BY id ASC LIMIT 1",
                (tier,),
            ).fetchone()
            if not key_row:
                await safe_edit(
                    query,
                    "⚠️ স্টক শেষ!",
                    InlineKeyboardMarkup([[InlineKeyboardButton("🔙 পেছনে", callback_data="u_buy_keys")]]),
                )
                return

            conn.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (price, user.id))
            conn.execute(
                "UPDATE keys_stock SET is_sold = 1, buyer_id = ?, sold_at = CURRENT_TIMESTAMP WHERE id = ?",
                (user.id, key_row["id"]),
            )
            conn.execute(
                "INSERT INTO orders (user_id, item_type, item_name, amount, delivered_data) VALUES (?, 'key', ?, ?, ?)",
                (user.id, f"কি ({tier_bangla(tier)})", price, key_row["key_value"]),
            )
            conn.commit()

        await safe_edit(
            query,
            "✅ *কি ডেলিভারি হয়েছে!*\n"
            f"• মেয়াদ: *{tier_bangla(tier)}*\n"
            f"• কি: `{key_row['key_value']}`",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 মূল মেনু", callback_data="u_home")]]),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🛒 *{tier_bangla(tier)}* কি বিক্রি হয়েছে `{user.id}` আইডিতে (`{key_row['key_value']}`)।",
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if data == "u_addbal":
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("📲 বিকাশ", callback_data="pay_method:bKash"),
                    InlineKeyboardButton("📲 নগদ", callback_data="pay_method:Nagad"),
                ],
                [InlineKeyboardButton("🔙 মূল মেনু", callback_data="u_home")],
            ]
        )
        txt = "💳 *ব্যালেন্স যোগ করুন*\nপেমেন্ট মেথড সিলেক্ট করুন:"
        await safe_edit(query, txt, kb)
        return

    if data.startswith("pay_method:"):
        method = data.split(":", 1)[1]
        method_bn = "বিকাশ" if method == "bKash" else "নগদ"
        num = get_setting("bkash", "N/A") if method == "bKash" else get_setting("nagad", "N/A")
        context.user_data["awaiting"] = "pay_trx"
        context.user_data["pay_method"] = method
        txt = (
            f"📲 *{method_bn} সেন্ড মানি*\n"
            f"নম্বর: `{num}`\n\n"
            "টাকা পাঠানোর পর শুধু *TrxID* পাঠান (৮–১৫টি অক্ষর ও নম্বর মিলিয়ে, যেমন: `8A7B9C2D1E`):"
        )
        await safe_edit(
            query,
            txt,
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 বাতিল", callback_data="u_addbal")]]),
        )
        return

    if data == "u_acc":
        with get_conn() as conn:
            row = conn.execute("SELECT balance, ref_count FROM users WHERE user_id = ?", (user.id,)).fetchone()
            keys = conn.execute("SELECT tier, key_value FROM keys_stock WHERE buyer_id = ? ORDER BY id DESC LIMIT 5", (user.id,)).fetchall()
            orders = conn.execute("SELECT item_name, amount, delivered_data FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 5", (user.id,)).fetchall()
        bal = float(row["balance"]) if row else 0.0
        refs = int(row["ref_count"]) if row else 0
        lines = [
            "👤 *আমার একাউন্ট*",
            f"• আইডি: `{user.id}`",
            f"• ব্যালেন্স: *{bal:.0f} টাকা*",
            f"• রেফারেল: *{refs}*",
        ]
        if keys:
            lines.append("\n🔑 *কেনা কি:*")
            for k in keys:
                lines.append(f"  • `{k['key_value']}` (*{tier_bangla(k['tier'])}*)")
        if orders:
            lines.append("\n🧾 *অর্ডার হিস্ট্রি:*")
            for o in orders:
                extra = f" → `{o['delivered_data']}`" if o["delivered_data"] and not str(o["delivered_data"]).startswith("http") else ""
                lines.append(f"  • {o['item_name']} — *{float(o['amount']):.0f} টাকা*{extra}")
        await safe_edit(
            query,
            "\n".join(lines),
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 মূল মেনু", callback_data="u_home")]]),
        )
        return

    if data == "u_ref_sup":
        bot_username = context.bot.username or "Bot"
        link = f"https://t.me/{bot_username}?start=ref_{user.id}"
        sup = get_setting("support_link", "https://t.me/itzabdullah_82")
        bonus = get_setting("ref_bonus", "10")
        st = "🟢 চালু" if get_setting("ref_enabled", "1") == "1" else "🔴 বন্ধ"
        txt = (
            "🎁 *রেফারেল ও সাপোর্ট*\n"
            f"• স্ট্যাটাস: *{st}*\n"
            f"• বোনাস: *১টি রেফারে {bonus} টাকা পাবে*\n"
            f"• ইনভাইট লিংক:\n`{link}`\n\n"
            "সাহায্য লাগলে নিচের সাপোর্ট বাটনে চাপুন:"
        )
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("💬 সাপোর্ট", url=sup)],
                [InlineKeyboardButton("🔙 মূল মেনু", callback_data="u_home")],
            ]
        )
        await safe_edit(query, txt, kb)
        return

    if not is_admin:
        await safe_edit(query, "🔒 শুধু অ্যাডমিন এই কন্ট্রোল ব্যবহার করতে পারবেন।")
        return

    if data == "adm_panel":
        context.user_data.clear()
        if query.message:
            await send_admin_panel(query.message, user)
        return

    if data == "adm_tog_ckey":
        cur_val = get_setting("custom_key_enabled", "1")
        set_setting("custom_key_enabled", "0" if cur_val == "1" else "1")
        if query.message:
            await send_admin_panel(query.message, user)
        return

    if data == "adm_stock_sum":
        tiers = ["1d", "3d", "7d", "15d", "30d"]
        lines = ["🔑 *কি স্টক সারাংশ (শুধু অ্যাডমিন)*"]
        for t in tiers:
            lines.append(f"• *{tier_bangla(t)}*: *{get_key_stock_count(t)}*টি (*{get_setting(f'price_{t}')} টাকা*)")
        await safe_edit(
            query,
            "\n".join(lines),
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")]]),
        )
        return

    if data == "adm_add_file":
        context.user_data["awaiting"] = "adm_add_file"
        txt = (
            "📁 *নতুন ফাইল যোগ করুন*\n"
            "`নাম | সেক্টর | ভার্সন/সাইজ | https://লিংক`\n\n"
            "`Internal-5.3xx.apk | অ্যান্ড্রয়েড | v5.3xx • ৫.৬ MB | https://example.com/file.apk`"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("🔙 বাতিল", callback_data="adm_panel")]]))
        return

    if data == "adm_del_file":
        with get_conn() as conn:
            files = conn.execute("SELECT id, title FROM latest_files ORDER BY id DESC LIMIT 15").fetchall()
        rows = [[InlineKeyboardButton(f"🗑 #{f['id']} {f['title'][:24]}", callback_data=f"del_lfile:{f['id']}")] for f in files]
        rows.append([InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")])
        await safe_edit(query, "🗑 *ফাইল ডিলিট করুন:*", InlineKeyboardMarkup(rows))
        return

    if data.startswith("del_lfile:"):
        fid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            conn.execute("DELETE FROM latest_files WHERE id = ?", (fid,))
            conn.commit()
        await safe_edit(query, f"✅ ফাইল `#{fid}` ডিলিট হয়েছে।", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")]]))
        return

    if data == "adm_add_prod":
        context.user_data["awaiting"] = "adm_add_prod"
        txt = (
            "🛍 *নতুন প্রোডাক্ট যোগ করুন*\n"
            "`নাম | দাম | স্টক | https://লিংক | বিবরণ`"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("🔙 বাতিল", callback_data="adm_panel")]]))
        return

    if data == "adm_del_prod":
        with get_conn() as conn:
            prods = conn.execute("SELECT id, name, price FROM products ORDER BY id DESC LIMIT 15").fetchall()
        rows = [[InlineKeyboardButton(f"🗑 #{p['id']} {p['name'][:20]} ({float(p['price']):.0f} টাকা)", callback_data=f"del_prod:{p['id']}")] for p in prods]
        rows.append([InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")])
        await safe_edit(query, "🗑 *প্রোডাক্ট ডিলিট করুন:*", InlineKeyboardMarkup(rows))
        return

    if data.startswith("del_prod:"):
        pid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            conn.execute("DELETE FROM products WHERE id = ?", (pid,))
            conn.commit()
        await safe_edit(query, f"✅ প্রোডাক্ট `#{pid}` ডিলিট হয়েছে।", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")]]))
        return

    if data == "adm_tog_ref":
        set_setting("ref_enabled", "0" if get_setting("ref_enabled", "1") == "1" else "1")
        if query.message:
            await send_admin_panel(query.message, user)
        return

    if data == "adm_tog_pay":
        set_setting("auto_approve", "1" if get_setting("auto_approve", "0") == "0" else "0")
        if query.message:
            await send_admin_panel(query.message, user)
        return

    if data == "adm_pending":
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT id, user_id, method, amount, trx_id FROM transactions WHERE status = 'pending' ORDER BY id ASC LIMIT 5"
            ).fetchall()
        if not rows:
            await safe_edit(
                query,
                "✅ কোনো পেন্ডিং রিকোয়েস্ট নেই।",
                InlineKeyboardMarkup([[InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")]]),
            )
            return
        for r in rows:
            method_bn = "বিকাশ" if r["method"] == "bKash" else "নগদ"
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
                    f"🧾 *রিকোয়েস্ট #{r['id']}*\n• ইউজার: `{r['user_id']}`\n• {method_bn} | *{float(r['amount']):.0f} টাকা*\n• TrxID: `{r['trx_id']}`",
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
                conn.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amt, t_uid))
                conn.commit()
                await safe_edit(query, f"✅ `{trx_code}` অনুমোদিত হয়েছে (+{amt:.0f} টাকা)।")
                try:
                    await context.bot.send_message(
                        chat_id=t_uid,
                        text=f"✅ *ব্যালেন্স যোগ হয়েছে!*\n+{amt:.0f} টাকা (`{trx_code}`)",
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
                        text=f"❌ *রিকোয়েস্ট বাতিল হয়েছে!*\nTrxID: `{trx_code}`",
                        parse_mode="Markdown",
                    )
                except Exception:
                    pass
        return

    if data == "adm_addkeys":
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("১ দিন", callback_data="set_key_tier:1d"),
                    InlineKeyboardButton("৩ দিন", callback_data="set_key_tier:3d"),
                    InlineKeyboardButton("৭ দিন", callback_data="set_key_tier:7d"),
                ],
                [
                    InlineKeyboardButton("১৫ দিন", callback_data="set_key_tier:15d"),
                    InlineKeyboardButton("৩০ দিন", callback_data="set_key_tier:30d"),
                ],
                [InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")],
            ]
        )
        await safe_edit(query, "➕ *কি যোগ করুন:*", kb)
        return

    if data.startswith("set_key_tier:"):
        tier = data.split(":", 1)[1]
        context.user_data["awaiting"] = f"add_keys:{tier}"
        await safe_edit(
            query,
            f"*{tier_bangla(tier)}*-এর কি পাঠান (প্রতি লাইনে একটি করে):",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 বাতিল", callback_data="adm_addkeys")]]),
        )
        return

    if data == "adm_orders":
        with get_conn() as conn:
            orders = conn.execute("SELECT user_id, item_name, amount, delivered_data FROM orders ORDER BY id DESC LIMIT 10").fetchall()
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")]])
        lines = ["📦 *অর্ডার ও কি হিস্ট্রি*"]
        for o in orders:
            key_info = f" (`{o['delivered_data']}`)" if o["delivered_data"] and not str(o["delivered_data"]).startswith("http") else ""
            lines.append(f"• `{o['user_id']}` → *{o['item_name']}* (*{float(o['amount']):.0f} টাকা*){key_info}")
        if len(lines) == 1:
            lines.append("এখনো কোনো বিক্রি হয়নি।")
        await safe_edit(query, "\n".join(lines), kb)
        return

    if data == "adm_users":
        with get_conn() as conn:
            rows = conn.execute("SELECT user_id, first_name, balance FROM users ORDER BY joined_at DESC LIMIT 12").fetchall()
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("💵 ব্যালেন্স দিন", callback_data="adm_addbal")],
                [InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")],
            ]
        )
        txt = "👥 *ইউজার লিস্ট*\n" + "\n".join(
            f"• `{r['user_id']}` — {r['first_name'] or 'ইউজার'} (*{float(r['balance']):.0f} টাকা*)" for r in rows
        )
        await safe_edit(query, txt, kb)
        return

    if data == "adm_addbal":
        context.user_data["awaiting"] = "add_balance"
        await safe_edit(
            query,
            "💵 `ইউজার_আইডি পরিমাণ` লিখে পাঠান (যেমন: `123456789 200` বা `-50`):",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 বাতিল", callback_data="adm_panel")]]),
        )
        return

    if data == "adm_settings":
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("১ দিন দাম", callback_data="set_cfg:price_1d"),
                    InlineKeyboardButton("৩ দিন দাম", callback_data="set_cfg:price_3d"),
                    InlineKeyboardButton("৭ দিন দাম", callback_data="set_cfg:price_7d"),
                ],
                [
                    InlineKeyboardButton("১৫ দিন দাম", callback_data="set_cfg:price_15d"),
                    InlineKeyboardButton("৩০ দিন দাম", callback_data="set_cfg:price_30d"),
                    InlineKeyboardButton("কি প্রিফিক্স", callback_data="set_cfg:key_prefix"),
                ],
                [
                    InlineKeyboardButton("রেফার বোনাস", callback_data="set_cfg:ref_bonus"),
                    InlineKeyboardButton("বিকাশ নম্বর", callback_data="set_cfg:bkash"),
                    InlineKeyboardButton("নগদ নম্বর", callback_data="set_cfg:nagad"),
                ],
                [
                    InlineKeyboardButton("সাপোর্ট লিংক", callback_data="set_cfg:support_link"),
                    InlineKeyboardButton("ব্যানার নোট", callback_data="set_cfg:welcome_note"),
                ],
                [InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")],
            ]
        )
        txt = (
            "⚙️ *সেটিংস*\n"
            f"• কি প্রিফিক্স: `{get_setting('key_prefix', 'DOLPHIN')}`\n"
            f"• দাম: *{get_setting('price_1d')}* / *{get_setting('price_3d')}* / *{get_setting('price_7d')}* / *{get_setting('price_15d')}* / *{get_setting('price_30d')}* টাকা\n"
            f"• রেফার বোনাস: *{get_setting('ref_bonus')} টাকা* | বিকাশ: `{get_setting('bkash')}`"
        )
        await safe_edit(query, txt, kb)
        return

    if data.startswith("set_cfg:"):
        k = data.split(":", 1)[1]
        context.user_data["awaiting"] = f"cfg:{k}"
        await safe_edit(
            query,
            f"নতুন মান পাঠান (`{get_setting(k)}`):",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 বাতিল", callback_data="adm_settings")]]),
        )
        return

    if data == "adm_bcast":
        context.user_data["awaiting"] = "broadcast"
        await safe_edit(
            query,
            "📣 সব ইউজারকে পাঠানোর মেসেজ লিখুন:",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 বাতিল", callback_data="adm_panel")]]),
        )
        return


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return

    text = (update.message.text or "").strip()
    awaiting = context.user_data.get("awaiting")

    if text in ("🔵 Start", "Start", "শুরু"):
        context.user_data.clear()
        await send_home(update.message, user, context, clear_reply_kb=True)
        return

    if not awaiting:
        return

    if awaiting.startswith("custom_key_word:"):
        tier = awaiting.split(":", 1)[1]
        custom_word = sanitize_custom_text(text)
        if len(custom_word) < 3:
            await update.message.reply_text(
                "⚠️ অন্তত ৩টি অক্ষর বা নম্বর লিখুন (যেমন: `ABDULLAH` বা `VIP2026`)।",
                parse_mode="Markdown",
            )
            return

        price = float(get_setting(f"price_{tier}", "0"))
        generated_key = build_final_custom_key(custom_word, tier)

        with get_conn() as conn:
            u_row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user.id,)).fetchone()
            bal = float(u_row["balance"]) if u_row else 0.0
            if bal < price:
                context.user_data.pop("awaiting", None)
                await update.message.reply_text(
                    "❌ *ব্যালেন্স কম!*\n"
                    f"প্রয়োজন: *{price:.0f} টাকা* | আপনার আছে: *{bal:.0f} টাকা*।",
                    parse_mode="Markdown",
                    reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
                )
                return

            dup_key = conn.execute(
                "SELECT id FROM keys_stock WHERE key_value = ?", (generated_key,)
            ).fetchone()
            if dup_key:
                await update.message.reply_text(
                    f"⚠️ `{generated_key}` কি-টি আগেই তৈরি হয়েছে! অন্য নাম বা শব্দ লিখুন।",
                    parse_mode="Markdown",
                )
                return

            conn.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (price, user.id))
            conn.execute(
                "INSERT INTO keys_stock (product_id, tier, key_value, is_sold, buyer_id, sold_at) "
                "VALUES (NULL, ?, ?, 1, ?, CURRENT_TIMESTAMP)",
                (tier, generated_key, user.id),
            )
            conn.execute(
                "INSERT INTO orders (user_id, item_type, item_name, amount, delivered_data) "
                "VALUES (?, 'custom_key', ?, ?, ?)",
                (user.id, f"কাস্টম কি ({tier_bangla(tier)})", price, generated_key),
            )
            conn.commit()

        context.user_data.pop("awaiting", None)
        await update.message.reply_text(
            "✅ *কাস্টম কি তৈরি ও ডেলিভারি সম্পন্ন!*\n"
            f"• মেয়াদ: *{tier_bangla(tier)}*\n"
            f"• পরিশোধ: *{price:.0f} টাকা*\n"
            f"• আপনার কি: `{generated_key}`",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"🔑 *কাস্টম কি বিক্রি হয়েছে*\n"
                    f"• ইউজার: `{user.id}`\n"
                    f"• মেয়াদ: *{tier_bangla(tier)}* (*{price:.0f} টাকা*)\n"
                    f"• কি: `{generated_key}`"
                ),
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if awaiting == "pay_trx":
        clean_trx = text.upper()
        if not validate_trx_id(clean_trx):
            await update.message.reply_text(
                "🚫 *ভুল TrxID!*\n"
                "৮ থেকে ১৫ অক্ষরের মধ্যে অক্ষর ও নম্বর মিলিয়ে সঠিক TrxID দিন (যেমন: `8A7B9C2D1E`)।",
                parse_mode="Markdown",
            )
            return

        with get_conn() as conn:
            dup = conn.execute("SELECT status FROM transactions WHERE trx_id = ?", (clean_trx,)).fetchone()
            if dup:
                await update.message.reply_text(
                    f"🚫 *ডুপ্লিকেট TrxID!*\n`{clean_trx}` (স্ট্যাটাস: `{dup['status']}`)",
                    parse_mode="Markdown",
                )
                return

            method = context.user_data.get("pay_method", "bKash")
            method_bn = "বিকাশ" if method == "bKash" else "নগদ"
            amt = 0.0
            auto_ok = get_setting("auto_approve", "0") == "1"
            status_val = "approved" if auto_ok else "pending"

            conn.execute(
                "INSERT INTO transactions (user_id, method, amount, trx_id, status) VALUES (?, ?, ?, ?, ?)",
                (user.id, method, amt, clean_trx, status_val),
            )
            conn.commit()

        for k in ("awaiting", "pay_amount", "pay_method"):
            context.user_data.pop(k, None)

        await update.message.reply_text(
            f"⏳ TrxID `{clean_trx}` অ্যাডমিন ভেরিফিকেশনের জন্য পাঠানো হয়েছে। অনুমোদনের পর ব্যালেন্স যোগ হবে।",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"🔔 *নতুন TrxID রিকোয়েস্ট*\n"
                    f"• ইউজার: `{user.id}`\n"
                    f"• মাধ্যম: *{method_bn}*\n"
                    f"• TrxID: `{clean_trx}`\n\n"
                    f"ব্যালেন্স দিতে: `💵 ব্যালেন্স দিন` চাপুন বা `{user.id} পরিমাণ` পাঠান।"
                ),
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if user.id != ADMIN_ID:
        return

    context.user_data.pop("awaiting", None)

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

    if awaiting == "adm_add_prod":
        parts = [p.strip() for p in text.split("|")]
        if len(parts) < 4 or not parts[0] or not parts[3]:
            await update.message.reply_text(
                "⚠️ ফরম্যাট: `নাম | দাম | স্টক | https://লিংক | বিবরণ`",
                reply_markup=admin_panel_menu(),
                parse_mode="Markdown",
            )
            return
        name = parts[0]
        try:
            price = float(parts[1])
            stock = int(parts[2])
        except ValueError:
            await update.message.reply_text("⚠️ দাম ও স্টক সংখ্যায় লিখুন।", reply_markup=admin_panel_menu())
            return
        url = parts[3]
        desc = parts[4] if len(parts) > 4 else ""
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO products (name, price, description, file_url, stock_count) VALUES (?, ?, ?, ?, ?)",
                (name, price, desc, url, stock),
            )
            conn.commit()
        await update.message.reply_text(f"✅ *{name}* (*{price:.0f} টাকা*) যোগ হয়েছে।", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        return

    if awaiting.startswith("add_keys:"):
        tier = awaiting.split(":", 1)[1]
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        added = 0
        with get_conn() as conn:
            for k in lines:
                cur = conn.execute("INSERT OR IGNORE INTO keys_stock (tier, key_value) VALUES (?, ?)", (tier, k))
                if cur.rowcount > 0:
                    added += 1
            conn.commit()
        await update.message.reply_text(f"✅ *{tier_bangla(tier)}*-তে *{added}*টি কি যোগ হয়েছে।", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        return

    if awaiting == "add_balance":
        parts = text.split()
        if len(parts) != 2:
            await update.message.reply_text("⚠️ লিখুন: `ইউজার_আইডি পরিমাণ`", reply_markup=admin_panel_menu(), parse_mode="Markdown")
            return
        try:
            uid, amt = int(parts[0]), float(parts[1])
        except ValueError:
            await update.message.reply_text("⚠️ সঠিক নম্বর লিখুন।", reply_markup=admin_panel_menu())
            return
        with get_conn() as conn:
            cur = conn.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amt, uid))
            conn.commit()
        if cur.rowcount == 0:
            await update.message.reply_text(f"⚠️ `{uid}` ইউজার পাওয়া যায়নি।", reply_markup=admin_panel_menu(), parse_mode="Markdown")
            return
        await update.message.reply_text(f"✅ `{uid}` আইডিতে *{amt:.0f} টাকা* আপডেট হয়েছে।", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        try:
            await context.bot.send_message(
                chat_id=uid,
                text=f"💳 আপনার একাউন্টে *{amt:.0f} টাকা* ব্যালেন্স যোগ হয়েছে!",
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if awaiting.startswith("cfg:"):
        cfg_key = awaiting.split(":", 1)[1]
        set_setting(cfg_key, text)
        await update.message.reply_text("✅ সেটিংস আপডেট হয়েছে।", reply_markup=admin_panel_menu(), parse_mode="Markdown")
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
    logger.info("Dolphin Control Bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
