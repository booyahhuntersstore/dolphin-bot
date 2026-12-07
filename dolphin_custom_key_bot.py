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
                sector TEXT DEFAULT 'Global / General',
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
            "welcome_note": "Instant keys, latest files & fast balance top-up.\nইনস্ট্যান্ট কি, লেটেস্ট ফাইল ও দ্রুত ব্যালেন্স টপ-আপ।",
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
                    "Internal / Android",
                    "v5.2xx • 5.4 MB APK",
                    "https://example.com/Internal-5.2xx.apk",
                    "5.4 MB APK",
                ),
                (
                    "Free Fire MAX 2.133.1.apks",
                    "Free Fire MAX",
                    "v2.133.1 • 396.3 MB APKS",
                    "https://example.com/Free-Fire-MAX-2.133.1.apks",
                    "396.3 MB APKS",
                ),
            ]
            cur.executemany(
                "INSERT INTO latest_files (title, sector, version_info, file_url, file_size_label) VALUES (?, ?, ?, ?, ?)",
                sample_files,
            )

        if cur.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"] == 0:
            sample_prods = [
                (
                    "Dolphin VIP Injector Pack",
                    299.0,
                    "Full VIP pack with latest build & setup guide.",
                    "https://example.com/dolphin-vip-pack",
                    50,
                ),
                (
                    "Dolphin Config Bundle",
                    150.0,
                    "Optimized config & performance pack.",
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


def bi(en: str, bn: str) -> str:
    return f"{en}\n{bn}"


def build_welcome_text(user_id: int, first_name: str) -> str:
    note = get_setting(
        "welcome_note",
        "Instant keys, latest files & fast balance top-up.\nইনস্ট্যান্ট কি, লেটেস্ট ফাইল ও দ্রুত ব্যালেন্স টপ-আপ।",
    )
    return (
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🐬 *{BRAND_NAME}* 🐬\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👋 Welcome / স্বাগতম, *{first_name or 'User'}*!\n"
        f"🆔 ID / আইডি: `{user_id}`\n"
        f"_{note}_\n\n"
        "👇 Select / সিলেক্ট করুন:"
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
                    f"🎉 *Referral Bonus / রেফারেল বোনাস!*\n"
                    f"User / ইউজার: `{user.id}`\n"
                    f"💰 +{bonus_added:.0f} BDT"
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
                    f"✨ *New User / নতুন ইউজার*\n"
                    f"• ID: `{user.id}`\n"
                    f"• Total / মোট: *{total_users}*"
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
            InlineKeyboardButton("📁 Files / ফাইল", callback_data="u_latest_files"),
            InlineKeyboardButton("🛍 Store / স্টোর", callback_data="u_store"),
        ],
        [
            InlineKeyboardButton("🔑 Buy Keys / কি", callback_data="u_buy_keys"),
            InlineKeyboardButton("💳 Balance / ব্যালেন্স", callback_data="u_addbal"),
        ],
        [
            InlineKeyboardButton("👤 Account / একাউন্ট", callback_data="u_acc"),
            InlineKeyboardButton("🎁 Ref & Support / সাপোর্ট", callback_data="u_ref_sup"),
        ],
    ]
    if is_admin:
        rows.append([InlineKeyboardButton("⚙️ Admin Panel / অ্যাডমিন", callback_data="adm_panel")])
    return InlineKeyboardMarkup(rows)


def buy_tier_menu(is_admin=False):
    tiers = [
        ("1d", "⚡ 1 Day / ১ দিন"),
        ("3d", "🔥 3 Days / ৩ দিন"),
        ("7d", "💎 7 Days / ৭ দিন"),
        ("15d", "👑 15 Days / ১৫ দিন"),
        ("30d", "🚀 30 Days / ৩০ দিন"),
    ]
    custom_on = get_setting("custom_key_enabled", "1") == "1"
    rows = []
    for code, label in tiers:
        price = get_setting(f"price_{code}", "0")
        if custom_on:
            btn_text = f"✍️ {label} — {price} BDT (Custom)"
            cb = f"custom_key_tier:{code}"
        else:
            if is_admin:
                stock = get_key_stock_count(code)
                st = f"Stock: {stock}" if stock > 0 else "Out"
                btn_text = f"{label} — {price} BDT ({st})"
            else:
                btn_text = f"{label} — {price} BDT"
            cb = f"buy_tier:{code}"
        rows.append([InlineKeyboardButton(btn_text, callback_data=cb)])
    rows.append([InlineKeyboardButton("🔙 Main Menu / মেনু", callback_data="u_home")])
    return InlineKeyboardMarkup(rows)


def admin_panel_menu():
    ref_st = "🟢 ON" if get_setting("ref_enabled", "1") == "1" else "🔴 OFF"
    pay_st = "⚡ AUTO" if get_setting("auto_approve", "0") == "1" else "🛡 MANUAL"
    cust_st = "✍️ ON" if get_setting("custom_key_enabled", "1") == "1" else "📦 STOCK"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📁 Add File / ফাইল যোগ", callback_data="adm_add_file"),
                InlineKeyboardButton("🗑 Del File / ডিলিট", callback_data="adm_del_file"),
            ],
            [
                InlineKeyboardButton("🛍 Add Prod / প্রোডাক্ট যোগ", callback_data="adm_add_prod"),
                InlineKeyboardButton("🗑 Del Prod / ডিলিট", callback_data="adm_del_prod"),
            ],
            [
                InlineKeyboardButton("➕ Add Keys / কি যোগ", callback_data="adm_addkeys"),
                InlineKeyboardButton("🔑 Stock / স্টক", callback_data="adm_stock_sum"),
            ],
            [
                InlineKeyboardButton("🧾 Pending / পেন্ডিং", callback_data="adm_pending"),
                InlineKeyboardButton("📦 Orders / অর্ডার", callback_data="adm_orders"),
            ],
            [
                InlineKeyboardButton("💵 Balance / ব্যালেন্স", callback_data="adm_addbal"),
                InlineKeyboardButton("👥 Users / ইউজার", callback_data="adm_users"),
            ],
            [
                InlineKeyboardButton(f"✍️ Key Mode: {cust_st}", callback_data="adm_tog_ckey"),
                InlineKeyboardButton(f"🎁 Ref: {ref_st}", callback_data="adm_tog_ref"),
            ],
            [
                InlineKeyboardButton(f"💳 Pay: {pay_st}", callback_data="adm_tog_pay"),
                InlineKeyboardButton("⚙️ Settings / সেটিংস", callback_data="adm_settings"),
            ],
            [
                InlineKeyboardButton("📣 Broadcast / ব্রডকাস্ট", callback_data="adm_bcast"),
                InlineKeyboardButton("🔙 Main Menu / মেনু", callback_data="u_home"),
            ],
        ]
    )


async def sync_bot_menu_commands(app: Application):
    try:
        await app.bot.set_my_commands([BotCommand("start", "Start / শুরু করুন")])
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
            "🔄 Menu ready / মেনু রেডি",
            reply_markup=ReplyKeyboardRemove(),
        )
    await target_message.reply_text(
        build_welcome_text(user.id, user.first_name or "User"),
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
        back_rows.append([InlineKeyboardButton("➕ Add File / ফাইল যোগ", callback_data="adm_add_file")])
    back_rows.append([InlineKeyboardButton("🔙 Main Menu / মেনু", callback_data="u_home")])

    header = (
        "📁 *Latest Files / লেটেস্ট ফাইল*\n"
        + bi(
            "Choose your sector / version below:",
            "নিচে আপনার সেক্টর / ভার্সন বেছে নিন:",
        )
    )

    if not files:
        msg = (
            f"{header}\n\n"
            + bi(
                "No files available right now.",
                "এই মুহূর্তে কোনো ফাইল নেই।",
            )
        )
        kb = InlineKeyboardMarkup(back_rows)
        if is_callback:
            await safe_edit(target_message_or_query, msg, kb)
        else:
            await target_message_or_query.reply_text(msg, reply_markup=kb, parse_mode="Markdown")
        return

    lines = [header, f"\n📊 *{len(files)}* file(s):"]
    btn_rows = []
    for f in files:
        size_part = f" ({f['file_size_label']})" if f["file_size_label"] else ""
        ver_part = f" • {f['version_info']}" if f["version_info"] else ""
        lines.append(
            f"\n📄 *{f['title']}*{size_part}\n"
            f"   Sector/সেক্টর: `{f['sector']}`{ver_part}\n"
            f"   ⬇️ [Download / ডাউনলোড]({f['file_url']})"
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
            st_txt = f"Stock: {p['stock_count']}" if p["stock_count"] > 0 else "Out"
            btn_txt = f"🛍 {p['name'][:22]} — {float(p['price']):.0f} BDT ({st_txt})"
        else:
            btn_txt = f"🛍 {p['name'][:26]} — {float(p['price']):.0f} BDT"
        rows.append([InlineKeyboardButton(btn_txt, callback_data=f"buy_prod:{p['id']}")])
    if is_admin:
        rows.append([InlineKeyboardButton("➕ Add Product / প্রোডাক্ট যোগ", callback_data="adm_add_prod")])
    rows.append([InlineKeyboardButton("🔙 Main Menu / মেনু", callback_data="u_home")])

    txt = (
        "🛍 *Store Products / স্টোর প্রোডাক্ট*\n"
        + bi(
            "Select a product to buy using balance:",
            "ব্যালেন্স দিয়ে কিনতে একটি প্রোডাক্ট সিলেক্ট করুন:",
        )
    )
    if is_callback:
        await safe_edit(target_message_or_query, txt, InlineKeyboardMarkup(rows))
    else:
        await target_message_or_query.reply_text(txt, reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown")


async def send_admin_panel(target_message, user):
    if user.id != ADMIN_ID:
        await target_message.reply_text(
            bi(
                "🔒 Only the owner can access admin panel.",
                "🔒 শুধু অ্যাডমিন এই প্যানেল ব্যবহার করতে পারবেন।",
            )
        )
        return
    with get_conn() as conn:
        u_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        f_count = conn.execute("SELECT COUNT(*) AS c FROM latest_files").fetchone()["c"]
        p_count = conn.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"]
        avail_keys = conn.execute("SELECT COUNT(*) AS c FROM keys_stock WHERE is_sold = 0").fetchone()["c"]
        sold_keys = conn.execute("SELECT COUNT(*) AS c FROM keys_stock WHERE is_sold = 1").fetchone()["c"]
        pend_trx = conn.execute("SELECT COUNT(*) AS c FROM transactions WHERE status = 'pending'").fetchone()["c"]
    mode_lbl = "Custom Name Key" if get_setting("custom_key_enabled", "1") == "1" else "Pre-added Stock"
    txt = (
        "🛠 *ADMIN CONTROL PANEL / অ্যাডমিন প্যানেল*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• Users/ইউজার: *{u_count}* | Files/ফাইল: *{f_count}* | Products/প্রোডাক্ট: *{p_count}*\n"
        f"• Key Mode: *{mode_lbl}* (Prefix: `{get_setting('key_prefix', 'DOLPHIN')}`)\n"
        f"• Keys/কি: *{avail_keys}* avail / *{sold_keys}* sold | Pending: *{pend_trx}*"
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
            build_welcome_text(user.id, user.first_name or "User"),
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
                    bi("⚠️ Product not found.", "⚠️ প্রোডাক্ট পাওয়া যায়নি।"),
                    InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Store / স্টোর", callback_data="u_store")]]),
                )
                return
            if int(prod["stock_count"]) <= 0:
                await safe_edit(
                    query,
                    bi("❌ Out of stock!", "❌ স্টক শেষ!"),
                    InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Store / স্টোর", callback_data="u_store")]]),
                )
                return
            u_row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user.id,)).fetchone()
            bal = float(u_row["balance"]) if u_row else 0.0
            price = float(prod["price"])
            if bal < price:
                kb = InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("💳 Add Balance / ব্যালেন্স যোগ", callback_data="u_addbal")],
                        [InlineKeyboardButton("🔙 Store / স্টোর", callback_data="u_store")],
                    ]
                )
                await safe_edit(
                    query,
                    "❌ *Insufficient Balance / ব্যালেন্স কম!*\n"
                    f"Need/প্রয়োজন: *{price:.0f} BDT* | Have/আছে: *{bal:.0f} BDT*.",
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
            "✅ *Order Completed / অর্ডার সম্পন্ন!*\n"
            f"• Item/আইটেম: *{prod['name']}*\n"
            f"• Paid/পরিশোধ: *{price:.0f} BDT*\n"
            f"• Link/লিংক: [Open / খুলুন]({prod['file_url']})",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu / মেনু", callback_data="u_home")]]),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🛒 *Product Sold*\n• User: `{user.id}`\n• Item: *{prod['name']}* (*{price:.0f} BDT*)",
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if data == "u_buy_keys":
        custom_on = get_setting("custom_key_enabled", "1") == "1"
        if custom_on:
            txt = (
                "🔑 *Buy Custom Key / নিজের পছন্দের কি কিনুন*\n"
                + bi(
                    "Select a duration below — then type your own name or custom word to generate your key!",
                    "নিচে মেয়াদ সিলেক্ট করুন — এরপর নিজের নাম বা পছন্দের যেকোনো লেখা লিখে কি বানিয়ে নিন!",
                )
            )
        else:
            txt = (
                "🔑 *Buy Keys / কি কিনুন*\n"
                + bi(
                    "Select a key package below:",
                    "নিচে একটি কি প্যাকেজ সিলেক্ট করুন:",
                )
            )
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
                        [InlineKeyboardButton("💳 Add Balance / ব্যালেন্স যোগ", callback_data="u_addbal")],
                        [InlineKeyboardButton("🔙 Back / পেছনে", callback_data="u_buy_keys")],
                    ]
                )
                await safe_edit(
                    query,
                    "❌ *Insufficient Balance / ব্যালেন্স কম!*\n"
                    f"Need/প্রয়োজন: *{price:.0f} BDT* | Have/আছে: *{bal:.0f} BDT*.",
                    kb,
                )
                return

        context.user_data["awaiting"] = f"custom_key_word:{tier}"
        prefix = sanitize_custom_text(get_setting("key_prefix", "DOLPHIN")) or "DOLPHIN"
        txt = (
            f"✍️ *Custom Key ({tier.upper()}) — {price:.0f} BDT*\n"
            + bi(
                f"Type your name or custom text (3–16 letters/numbers, e.g. `ABDULLAH` → `{prefix}-ABDULLAH-{tier.upper()}`):",
                f"আপনার নাম বা পছন্দের লেখা পাঠান (৩–১৬ অক্ষর/নম্বর, যেমন: `ABDULLAH` → `{prefix}-ABDULLAH-{tier.upper()}`):",
            )
        )
        await safe_edit(
            query,
            txt,
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel / বাতিল", callback_data="u_buy_keys")]]),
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
                        [InlineKeyboardButton("💳 Add Balance / ব্যালেন্স যোগ", callback_data="u_addbal")],
                        [InlineKeyboardButton("🔙 Back / পেছনে", callback_data="u_buy_keys")],
                    ]
                )
                await safe_edit(
                    query,
                    "❌ *Insufficient Balance / ব্যালেন্স কম!*\n"
                    f"Need/প্রয়োজন: *{price:.0f} BDT* | Have/আছে: *{bal:.0f} BDT*.",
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
                    bi("⚠️ Out of stock!", "⚠️ স্টক শেষ!"),
                    InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back / পেছনে", callback_data="u_buy_keys")]]),
                )
                return

            conn.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (price, user.id))
            conn.execute(
                "UPDATE keys_stock SET is_sold = 1, buyer_id = ?, sold_at = CURRENT_TIMESTAMP WHERE id = ?",
                (user.id, key_row["id"]),
            )
            conn.execute(
                "INSERT INTO orders (user_id, item_type, item_name, amount, delivered_data) VALUES (?, 'key', ?, ?, ?)",
                (user.id, f"Key ({tier.upper()})", price, key_row["key_value"]),
            )
            conn.commit()

        await safe_edit(
            query,
            "✅ *Key Delivered / কি ডেলিভারি হয়েছে!*\n"
            f"• Plan/প্ল্যান: *{tier.upper()}*\n"
            f"• Key/কি: `{key_row['key_value']}`",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu / মেনু", callback_data="u_home")]]),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🛒 Sold *{tier.upper()}* key to `{user.id}` (`{key_row['key_value']}`).",
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if data == "u_addbal":
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("📲 bKash", callback_data="pay_method:bKash"),
                    InlineKeyboardButton("📲 Nagad", callback_data="pay_method:Nagad"),
                ],
                [InlineKeyboardButton("🔙 Main Menu / মেনু", callback_data="u_home")],
            ]
        )
        txt = (
            "💳 *Add Balance / ব্যালেন্স যোগ করুন*\n"
            + bi(
                "Select payment method:",
                "পেমেন্ট মেথড সিলেক্ট করুন:",
            )
        )
        await safe_edit(query, txt, kb)
        return

    if data.startswith("pay_method:"):
        method = data.split(":", 1)[1]
        num = get_setting("bkash", "N/A") if method == "bKash" else get_setting("nagad", "N/A")
        context.user_data["awaiting"] = "pay_amount"
        context.user_data["pay_method"] = method
        txt = (
            f"📲 *{method} Send Money*\n"
            f"Number/নম্বর: `{num}`\n\n"
            + bi(
                "Send amount in BDT (e.g. `100`):",
                "টাকার পরিমাণ (BDT) পাঠান (যেমন: `100`):",
            )
        )
        await safe_edit(
            query,
            txt,
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel / বাতিল", callback_data="u_addbal")]]),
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
            "👤 *My Account / আমার একাউন্ট*",
            f"• ID/আইডি: `{user.id}`",
            f"• Balance/ব্যালেন্স: *{bal:.0f} BDT*",
            f"• Referrals/রেফার: *{refs}*",
        ]
        if keys:
            lines.append("\n🔑 *Stock Keys / কি:*")
            for k in keys:
                lines.append(f"  • `{k['key_value']}` (*{k['tier'].upper()}*)")
        if orders:
            lines.append("\n🧾 *Orders & Keys / অর্ডার ও কি:*")
            for o in orders:
                extra = f" → `{o['delivered_data']}`" if o["delivered_data"] and not str(o["delivered_data"]).startswith("http") else ""
                lines.append(f"  • {o['item_name']} — *{float(o['amount']):.0f} BDT*{extra}")
        await safe_edit(
            query,
            "\n".join(lines),
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu / মেনু", callback_data="u_home")]]),
        )
        return

    if data == "u_ref_sup":
        bot_username = context.bot.username or "Bot"
        link = f"https://t.me/{bot_username}?start=ref_{user.id}"
        sup = get_setting("support_link", "https://t.me/itzabdullah_82")
        bonus = get_setting("ref_bonus", "10")
        st = "🟢 Active / চালু" if get_setting("ref_enabled", "1") == "1" else "🔴 Paused / বন্ধ"
        txt = (
            "🎁 *Referral & Support / রেফারেল ও সাপোর্ট*\n"
            f"• Status/স্ট্যাটাস: *{st}*\n"
            f"• Reward/বোনাস: *1 referral = {bonus} BDT / ১টি রেফারে {bonus} টাকা পাবে*\n"
            f"• Invite Link/ইনভাইট লিংক:\n`{link}`\n\n"
            + bi(
                "Need help? Tap Support below:",
                "সাহায্য লাগলে নিচের Support বাটনে চাপুন:",
            )
        )
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("💬 Support / সাপোর্ট", url=sup)],
                [InlineKeyboardButton("🔙 Main Menu / মেনু", callback_data="u_home")],
            ]
        )
        await safe_edit(query, txt, kb)
        return

    if not is_admin:
        await safe_edit(
            query,
            bi(
                "🔒 Only the owner can use admin controls.",
                "🔒 শুধু অ্যাডমিন এই কন্ট্রোল ব্যবহার করতে পারবেন।",
            ),
        )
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
        lines = ["🔑 *Key Stock Summary / কি স্টক (Admin Only)*"]
        for t in tiers:
            lines.append(f"• *{t.upper()}*: *{get_key_stock_count(t)}* (*{get_setting(f'price_{t}')} BDT*)")
        await safe_edit(
            query,
            "\n".join(lines),
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel / অ্যাডমিন", callback_data="adm_panel")]]),
        )
        return

    if data == "adm_add_file":
        context.user_data["awaiting"] = "adm_add_file"
        txt = (
            "📁 *Add Latest File / ফাইল যোগ করুন*\n"
            "`Title | Sector | Version/Size | https://link`\n\n"
            "`Internal-5.3xx.apk | Android | v5.3xx • 5.6 MB | https://example.com/file.apk`"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel / বাতিল", callback_data="adm_panel")]]))
        return

    if data == "adm_del_file":
        with get_conn() as conn:
            files = conn.execute("SELECT id, title FROM latest_files ORDER BY id DESC LIMIT 15").fetchall()
        rows = [[InlineKeyboardButton(f"🗑 #{f['id']} {f['title'][:24]}", callback_data=f"del_lfile:{f['id']}")] for f in files]
        rows.append([InlineKeyboardButton("🔙 Admin Panel / অ্যাডমিন", callback_data="adm_panel")])
        await safe_edit(query, "🗑 *Delete File / ফাইল ডিলিট:*", InlineKeyboardMarkup(rows))
        return

    if data.startswith("del_lfile:"):
        fid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            conn.execute("DELETE FROM latest_files WHERE id = ?", (fid,))
            conn.commit()
        await safe_edit(query, f"✅ Deleted `#{fid}`.", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel / অ্যাডমিন", callback_data="adm_panel")]]))
        return

    if data == "adm_add_prod":
        context.user_data["awaiting"] = "adm_add_prod"
        txt = (
            "🛍 *Add Product / প্রোডাক্ট যোগ করুন*\n"
            "`Name | Price | Stock | https://link | Description`"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel / বাতিল", callback_data="adm_panel")]]))
        return

    if data == "adm_del_prod":
        with get_conn() as conn:
            prods = conn.execute("SELECT id, name, price FROM products ORDER BY id DESC LIMIT 15").fetchall()
        rows = [[InlineKeyboardButton(f"🗑 #{p['id']} {p['name'][:20]} ({float(p['price']):.0f})", callback_data=f"del_prod:{p['id']}")] for p in prods]
        rows.append([InlineKeyboardButton("🔙 Admin Panel / অ্যাডমিন", callback_data="adm_panel")])
        await safe_edit(query, "🗑 *Delete Product / প্রোডাক্ট ডিলিট:*", InlineKeyboardMarkup(rows))
        return

    if data.startswith("del_prod:"):
        pid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            conn.execute("DELETE FROM products WHERE id = ?", (pid,))
            conn.commit()
        await safe_edit(query, f"✅ Deleted `#{pid}`.", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel / অ্যাডমিন", callback_data="adm_panel")]]))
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
                bi("✅ No pending transactions.", "✅ কোনো পেন্ডিং ট্রানজেকশন নেই।"),
                InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel / অ্যাডমিন", callback_data="adm_panel")]]),
            )
            return
        for r in rows:
            kb = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("✅ Approve / অনুমোদন", callback_data=f"trx_ok:{r['id']}"),
                        InlineKeyboardButton("❌ Reject / বাতিল", callback_data=f"trx_no:{r['id']}"),
                    ]
                ]
            )
            if query.message:
                await query.message.reply_text(
                    f"🧾 *Trx #{r['id']}*\n• User: `{r['user_id']}`\n• {r['method']} | *{float(r['amount']):.0f} BDT*\n• TrxID: `{r['trx_id']}`",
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
                await safe_edit(query, "⚠️ Already processed.")
                return
            t_uid, amt, trx_code = r["user_id"], float(r["amount"]), r["trx_id"]
            if approved:
                conn.execute("UPDATE transactions SET status = 'approved' WHERE id = ?", (row_id,))
                conn.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amt, t_uid))
                conn.commit()
                await safe_edit(query, f"✅ Approved `{trx_code}` (+{amt:.0f} BDT).")
                try:
                    await context.bot.send_message(
                        chat_id=t_uid,
                        text=f"✅ *Approved / অনুমোদিত!*\n+{amt:.0f} BDT (`{trx_code}`)",
                        parse_mode="Markdown",
                    )
                except Exception:
                    pass
            else:
                conn.execute("UPDATE transactions SET status = 'rejected' WHERE id = ?", (row_id,))
                conn.commit()
                await safe_edit(query, f"❌ Rejected `{trx_code}`.")
                try:
                    await context.bot.send_message(
                        chat_id=t_uid,
                        text=f"❌ *Rejected / বাতিল!*\nTrxID: `{trx_code}`",
                        parse_mode="Markdown",
                    )
                except Exception:
                    pass
        return

    if data == "adm_addkeys":
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("1d", callback_data="set_key_tier:1d"),
                    InlineKeyboardButton("3d", callback_data="set_key_tier:3d"),
                    InlineKeyboardButton("7d", callback_data="set_key_tier:7d"),
                ],
                [
                    InlineKeyboardButton("15d", callback_data="set_key_tier:15d"),
                    InlineKeyboardButton("30d", callback_data="set_key_tier:30d"),
                ],
                [InlineKeyboardButton("🔙 Admin Panel / অ্যাডমিন", callback_data="adm_panel")],
            ]
        )
        await safe_edit(query, "➕ *Add Keys / কি যোগ করুন:*", kb)
        return

    if data.startswith("set_key_tier:"):
        tier = data.split(":", 1)[1]
        context.user_data["awaiting"] = f"add_keys:{tier}"
        await safe_edit(
            query,
            f"Send keys for *{tier.upper()}* (one per line):",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel / বাতিল", callback_data="adm_addkeys")]]),
        )
        return

    if data == "adm_orders":
        with get_conn() as conn:
            orders = conn.execute("SELECT user_id, item_name, amount, delivered_data FROM orders ORDER BY id DESC LIMIT 10").fetchall()
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel / অ্যাডমিন", callback_data="adm_panel")]])
        lines = ["📦 *Orders & Generated Keys / অর্ডার ও কি*"]
        for o in orders:
            key_info = f" (`{o['delivered_data']}`)" if o["delivered_data"] and not str(o["delivered_data"]).startswith("http") else ""
            lines.append(f"• `{o['user_id']}` → *{o['item_name']}* (*{float(o['amount']):.0f} BDT*){key_info}")
        if len(lines) == 1:
            lines.append("No sales yet / এখনো কোনো বিক্রি হয়নি।")
        await safe_edit(query, "\n".join(lines), kb)
        return

    if data == "adm_users":
        with get_conn() as conn:
            rows = conn.execute("SELECT user_id, first_name, balance FROM users ORDER BY joined_at DESC LIMIT 12").fetchall()
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("💵 Balance / ব্যালেন্স", callback_data="adm_addbal")],
                [InlineKeyboardButton("🔙 Admin Panel / অ্যাডমিন", callback_data="adm_panel")],
            ]
        )
        txt = "👥 *Users / ইউজার*\n" + "\n".join(
            f"• `{r['user_id']}` — {r['first_name'] or 'User'} (*{float(r['balance']):.0f} BDT*)" for r in rows
        )
        await safe_edit(query, txt, kb)
        return

    if data == "adm_addbal":
        context.user_data["awaiting"] = "add_balance"
        await safe_edit(
            query,
            "💵 Send `USER_ID AMOUNT` (e.g. `123456789 200` or `-50`):",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel / বাতিল", callback_data="adm_panel")]]),
        )
        return

    if data == "adm_settings":
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("1d", callback_data="set_cfg:price_1d"),
                    InlineKeyboardButton("3d", callback_data="set_cfg:price_3d"),
                    InlineKeyboardButton("7d", callback_data="set_cfg:price_7d"),
                ],
                [
                    InlineKeyboardButton("15d", callback_data="set_cfg:price_15d"),
                    InlineKeyboardButton("30d", callback_data="set_cfg:price_30d"),
                    InlineKeyboardButton("Key Prefix", callback_data="set_cfg:key_prefix"),
                ],
                [
                    InlineKeyboardButton("Ref Bonus", callback_data="set_cfg:ref_bonus"),
                    InlineKeyboardButton("bKash", callback_data="set_cfg:bkash"),
                    InlineKeyboardButton("Nagad", callback_data="set_cfg:nagad"),
                ],
                [
                    InlineKeyboardButton("Support", callback_data="set_cfg:support_link"),
                    InlineKeyboardButton("Banner Note", callback_data="set_cfg:welcome_note"),
                ],
                [InlineKeyboardButton("🔙 Admin Panel / অ্যাডমিন", callback_data="adm_panel")],
            ]
        )
        txt = (
            "⚙️ *Settings / সেটিংস*\n"
            f"• Key Prefix: `{get_setting('key_prefix', 'DOLPHIN')}`\n"
            f"• Prices: *{get_setting('price_1d')}* / *{get_setting('price_3d')}* / *{get_setting('price_7d')}* / *{get_setting('price_15d')}* / *{get_setting('price_30d')}*\n"
            f"• Ref Bonus: *{get_setting('ref_bonus')} BDT* | bKash: `{get_setting('bkash')}`"
        )
        await safe_edit(query, txt, kb)
        return

    if data.startswith("set_cfg:"):
        k = data.split(":", 1)[1]
        context.user_data["awaiting"] = f"cfg:{k}"
        await safe_edit(
            query,
            f"Send new *{k}* (`{get_setting(k)}`):",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel / বাতিল", callback_data="adm_settings")]]),
        )
        return

    if data == "adm_bcast":
        context.user_data["awaiting"] = "broadcast"
        await safe_edit(
            query,
            "📣 Send broadcast message:",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel / বাতিল", callback_data="adm_panel")]]),
        )
        return


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return

    text = (update.message.text or "").strip()
    awaiting = context.user_data.get("awaiting")

    if text in ("🔵 Start", "Start"):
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
                bi(
                    "⚠️ Enter at least 3 letters or numbers (e.g. `ABDULLAH` or `VIP2026`).",
                    "⚠️ অন্তত ৩টি অক্ষর বা নম্বর লিখুন (যেমন: `ABDULLAH` বা `VIP2026`)।",
                ),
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
                    "❌ *Insufficient Balance / ব্যালেন্স কম!*\n"
                    f"Need/প্রয়োজন: *{price:.0f} BDT* | Have/আছে: *{bal:.0f} BDT*.",
                    parse_mode="Markdown",
                    reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
                )
                return

            dup_key = conn.execute(
                "SELECT id FROM keys_stock WHERE key_value = ?", (generated_key,)
            ).fetchone()
            if dup_key:
                await update.message.reply_text(
                    f"⚠️ Key `{generated_key}` already exists! Try another name or word.\n"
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
                (user.id, f"Custom Key ({tier.upper()})", price, generated_key),
            )
            conn.commit()

        context.user_data.pop("awaiting", None)
        await update.message.reply_text(
            "✅ *Custom Key Created & Delivered / কাস্টম কি তৈরি ও ডেলিভারি সম্পন্ন!*\n"
            f"• Plan/প্ল্যান: *{tier.upper()}*\n"
            f"• Paid/পরিশোধ: *{price:.0f} BDT*\n"
            f"• Your Key/আপনার কি: `{generated_key}`",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"🔑 *Custom Key Sold*\n"
                    f"• User: `{user.id}`\n"
                    f"• Plan: *{tier.upper()}* (*{price:.0f} BDT*)\n"
                    f"• Key: `{generated_key}`"
                ),
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if awaiting == "pay_amount":
        try:
            amt = float(text)
            if amt <= 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text(
                bi(
                    "⚠️ Enter a valid positive amount (e.g. `100`).",
                    "⚠️ সঠিক পরিমাণ লিখুন (যেমন: `100`)।",
                ),
                parse_mode="Markdown",
            )
            return
        context.user_data["pay_amount"] = amt
        context.user_data["awaiting"] = "pay_trx"
        await update.message.reply_text(
            "🔖 *TrxID*\n"
            + bi(
                "Send a valid TrxID (8–15 letters & numbers, e.g. `8A7B9C2D1E`):",
                "সঠিক TrxID পাঠান (৮–১৫টি অক্ষর ও নম্বর মিলিয়ে, যেমন: `8A7B9C2D1E`):",
            ),
            parse_mode="Markdown",
        )
        return

    if awaiting == "pay_trx":
        clean_trx = text.upper()
        if not validate_trx_id(clean_trx):
            await update.message.reply_text(
                "🚫 *Invalid TrxID / ভুল TrxID!*\n"
                + bi(
                    "Use 8–15 characters with both letters and numbers (e.g. `8A7B9C2D1E`).",
                    "৮ থেকে ১৫ অক্ষরের মধ্যে অক্ষর ও নম্বর মিলিয়ে সঠিক TrxID দিন (যেমন: `8A7B9C2D1E`)।",
                ),
                parse_mode="Markdown",
            )
            return

        with get_conn() as conn:
            dup = conn.execute("SELECT status FROM transactions WHERE trx_id = ?", (clean_trx,)).fetchone()
            if dup:
                await update.message.reply_text(
                    f"🚫 *Duplicate TrxID / ডুপ্লিকেট TrxID!*\n`{clean_trx}` (`{dup['status']}`)",
                    parse_mode="Markdown",
                )
                return

            method = context.user_data.get("pay_method", "bKash")
            amt = float(context.user_data.get("pay_amount", 0))
            auto_ok = get_setting("auto_approve", "0") == "1"
            status_val = "approved" if auto_ok else "pending"

            conn.execute(
                "INSERT INTO transactions (user_id, method, amount, trx_id, status) VALUES (?, ?, ?, ?, ?)",
                (user.id, method, amt, clean_trx, status_val),
            )
            if auto_ok:
                conn.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amt, user.id))
            conn.commit()

        for k in ("awaiting", "pay_amount", "pay_method"):
            context.user_data.pop(k, None)

        if auto_ok:
            await update.message.reply_text(
                f"✅ *{amt:.0f} BDT* (`{clean_trx}`)\n"
                + bi("Balance added!", "ব্যালেন্স যোগ হয়েছে!"),
                parse_mode="Markdown",
                reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
            )
        else:
            await update.message.reply_text(
                f"⏳ `{clean_trx}` (*{amt:.0f} BDT*)\n"
                + bi(
                    "Sent for admin verification. Balance will be added after approval.",
                    "অ্যাডমিন ভেরিফিকেশনের জন্য পাঠানো হয়েছে। অনুমোদনের পর ব্যালেন্স যোগ হবে।",
                ),
                parse_mode="Markdown",
                reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
            )
            try:
                await context.bot.send_message(
                    chat_id=ADMIN_ID,
                    text=f"🔔 *New Trx*\n• User: `{user.id}`\n• {method} | *{amt:.0f} BDT*\n• TrxID: `{clean_trx}`",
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
                "⚠️ Format: `Title | Sector | Version/Size | https://link`",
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
        await update.message.reply_text(f"✅ Added *{title}*.", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        return

    if awaiting == "adm_add_prod":
        parts = [p.strip() for p in text.split("|")]
        if len(parts) < 4 or not parts[0] or not parts[3]:
            await update.message.reply_text(
                "⚠️ Format: `Name | Price | Stock | https://link | Description`",
                reply_markup=admin_panel_menu(),
                parse_mode="Markdown",
            )
            return
        name = parts[0]
        try:
            price = float(parts[1])
            stock = int(parts[2])
        except ValueError:
            await update.message.reply_text("⚠️ Price and Stock must be numbers.", reply_markup=admin_panel_menu())
            return
        url = parts[3]
        desc = parts[4] if len(parts) > 4 else ""
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO products (name, price, description, file_url, stock_count) VALUES (?, ?, ?, ?, ?)",
                (name, price, desc, url, stock),
            )
            conn.commit()
        await update.message.reply_text(f"✅ Added *{name}* (*{price:.0f} BDT*).", reply_markup=admin_panel_menu(), parse_mode="Markdown")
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
        await update.message.reply_text(f"✅ Added *{added}* key(s) to *{tier.upper()}*.", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        return

    if awaiting == "add_balance":
        parts = text.split()
        if len(parts) != 2:
            await update.message.reply_text("⚠️ Use: `USER_ID AMOUNT`", reply_markup=admin_panel_menu(), parse_mode="Markdown")
            return
        try:
            uid, amt = int(parts[0]), float(parts[1])
        except ValueError:
            await update.message.reply_text("⚠️ Invalid numbers.", reply_markup=admin_panel_menu())
            return
        with get_conn() as conn:
            cur = conn.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amt, uid))
            conn.commit()
        if cur.rowcount == 0:
            await update.message.reply_text(f"⚠️ User `{uid}` not found.", reply_markup=admin_panel_menu(), parse_mode="Markdown")
            return
        await update.message.reply_text(f"✅ Updated `{uid}` by *{amt:.0f} BDT*.", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        try:
            await context.bot.send_message(
                chat_id=uid,
                text=f"💳 *{amt:.0f} BDT*\n"
                + bi("Balance updated!", "ব্যালেন্স আপডেট হয়েছে!"),
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if awaiting.startswith("cfg:"):
        cfg_key = awaiting.split(":", 1)[1]
        set_setting(cfg_key, text)
        await update.message.reply_text(f"✅ Updated *{cfg_key}*.", reply_markup=admin_panel_menu(), parse_mode="Markdown")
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
        await update.message.reply_text(f"📣 Sent to *{sent}* / *{len(users)}*.", reply_markup=admin_panel_menu(), parse_mode="Markdown")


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
