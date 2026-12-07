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
    KeyboardButton,
    ReplyKeyboardMarkup,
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
BRAND_NAME = "DOLPHIN SALES BOT"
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
        self.wfile.write(b"Dolphin Sales Bot is alive!")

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
                file_type TEXT DEFAULT 'link',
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
            "bkash": "017XXXXXXXX",
            "nagad": "018XXXXXXXX",
            "support_link": "https://t.me/itzabdullah_82",
            "welcome_note": "Fast delivery, latest files & verified keys.",
        }
        for k, v in defaults.items():
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v)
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
                    "Full VIP pack with latest build & instant setup guide.",
                    "https://example.com/dolphin-vip-pack",
                    "link",
                    50,
                ),
                (
                    "Dolphin Config & Script Bundle",
                    150.0,
                    "Optimized sensitivity & performance configuration bundle.",
                    "https://example.com/dolphin-config-bundle",
                    "link",
                    100,
                ),
            ]
            cur.executemany(
                "INSERT INTO products (name, price, description, file_url, file_type, stock_count) VALUES (?, ?, ?, ?, ?, ?)",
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
    return bool(re.fullmatch(r"[A-Z0-9]{6,20}", trx.strip().upper()))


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
                text=f"🎉 *New Referral Bonus!*\nUser `{user.id}` joined.\n💰 Added: *{bonus_added:.0f} BDT*",
                parse_mode="Markdown",
            )
        except Exception:
            pass

    if is_new:
        try:
            total_users = get_conn().execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"✨ *New User Joined*\n• ID: `{user.id}`\n• Total Users: *{total_users}*",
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


def side_start_keyboard(is_admin=False):
    rows = [[KeyboardButton("🔵 Start")]]
    if is_admin:
        rows.append([KeyboardButton("⚙️ Admin")])
    return ReplyKeyboardMarkup(
        rows,
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Tap 🔵 Start or Menu...",
    )


def main_menu_keyboard(is_admin=False):
    rows = [
        [
            InlineKeyboardButton("📁 Latest Files", callback_data="u_latest_files"),
            InlineKeyboardButton("🛍 Store Products", callback_data="u_store"),
        ],
        [
            InlineKeyboardButton("🔑 Buy Keys", callback_data="u_buy_keys"),
            InlineKeyboardButton("💳 Add Balance", callback_data="u_addbal"),
        ],
        [
            InlineKeyboardButton("👤 My Account & Orders", callback_data="u_acc"),
            InlineKeyboardButton("🎁 Referral & Support", callback_data="u_ref_sup"),
        ],
    ]
    if is_admin:
        rows.append([InlineKeyboardButton("⚙️ Owner Control Panel", callback_data="adm_panel")])
    return InlineKeyboardMarkup(rows)


def buy_tier_menu():
    tiers = [
        ("1d", "⚡ 1 Day"),
        ("3d", "🔥 3 Days"),
        ("7d", "💎 7 Days"),
        ("15d", "👑 15 Days"),
        ("30d", "🚀 30 Days"),
    ]
    rows = []
    for code, label in tiers:
        price = get_setting(f"price_{code}", "0")
        stock = get_key_stock_count(code)
        st = f"Stock: {stock}" if stock > 0 else "Out of Stock"
        rows.append(
            [InlineKeyboardButton(f"{label} — {price} BDT ({st})", callback_data=f"buy_tier:{code}")]
        )
    rows.append([InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")])
    return InlineKeyboardMarkup(rows)


def admin_panel_menu():
    ref_st = "🟢 ON" if get_setting("ref_enabled", "1") == "1" else "🔴 OFF"
    pay_st = "⚡ AUTO" if get_setting("auto_approve", "0") == "1" else "🛡 MANUAL"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📁 Add Latest File", callback_data="adm_add_file"),
                InlineKeyboardButton("🗑 Delete Latest File", callback_data="adm_del_file"),
            ],
            [
                InlineKeyboardButton("🛍 Add Product", callback_data="adm_add_prod"),
                InlineKeyboardButton("🗑 Delete Product", callback_data="adm_del_prod"),
            ],
            [
                InlineKeyboardButton("➕ Add Keys", callback_data="adm_addkeys"),
                InlineKeyboardButton("🧾 Pending Trx", callback_data="adm_pending"),
            ],
            [
                InlineKeyboardButton("📦 Sold & Orders", callback_data="adm_orders"),
                InlineKeyboardButton("👥 Users & Balance", callback_data="adm_users_bal"),
            ],
            [
                InlineKeyboardButton(f"🎁 Ref: {ref_st}", callback_data="adm_tog_ref"),
                InlineKeyboardButton(f"💳 Pay: {pay_st}", callback_data="adm_tog_pay"),
            ],
            [
                InlineKeyboardButton("⚙️ Prices & Numbers", callback_data="adm_settings"),
                InlineKeyboardButton("📣 Broadcast", callback_data="adm_bcast"),
            ],
            [InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")],
        ]
    )


async def sync_bot_menu_commands(app: Application):
    try:
        user_cmds = [
            BotCommand("start", "Start the bot and view the main menu"),
            BotCommand("files", "Browse latest available files"),
            BotCommand("store", "Browse store products and packages"),
            BotCommand("balance", "Check balance or add funds"),
            BotCommand("account", "View your account, keys and orders"),
        ]
        await app.bot.set_my_commands(user_cmds)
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


async def send_home(target_message, user, context: ContextTypes.DEFAULT_TYPE, ref_id=None):
    await register_user(user, context, ref_id)
    is_admin = user.id == ADMIN_ID
    note = get_setting("welcome_note", "")
    txt = (
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🐬 *{BRAND_NAME}* 🐬\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👋 Welcome, *{user.first_name or 'User'}*!\n"
        f"🆔 Your ID: `{user.id}`\n"
        f"_{note}_\n\n"
        "Choose an option from the menu below:"
    )
    await target_message.reply_text(
        txt, reply_markup=side_start_keyboard(is_admin), parse_mode="Markdown"
    )
    await target_message.reply_text(
        "📋 *Main Menu*\nWhich sector / section do you want to open?",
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
        back_rows.append([InlineKeyboardButton("➕ Add Latest File", callback_data="adm_add_file")])
    back_rows.append([InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")])
    kb = InlineKeyboardMarkup(back_rows)

    if not files:
        msg = "📁 *Latest Files*\n\nNo files available right now."
        if is_callback:
            await safe_edit(target_message_or_query, msg, kb)
        else:
            await target_message_or_query.reply_text(msg, reply_markup=kb, parse_mode="Markdown")
        return

    lines = [
        "📁 *Latest Files*",
        f"*{len(files)} file(s) available:*\n",
        "_Which sector / version do you use?_",
    ]
    btn_rows = []
    for f in files:
        size_part = f" ({f['file_size_label']})" if f["file_size_label"] else ""
        ver_part = f" • {f['version_info']}" if f["version_info"] else ""
        lines.append(
            f"\n📄 *{f['title']}*{size_part}\n"
            f"   Sector: `{f['sector']}`{ver_part}\n"
            f"   ⬇️ [Download / Open File]({f['file_url']})"
        )
        btn_rows.append(
            [InlineKeyboardButton(f"⬇️ {f['title'][:28]}", url=f["file_url"])]
        )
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
        st_txt = f"Stock: {p['stock_count']}" if p["stock_count"] > 0 else "Out of Stock"
        rows.append(
            [
                InlineKeyboardButton(
                    f"🛍 {p['name']} — {float(p['price']):.0f} BDT ({st_txt})",
                    callback_data=f"buy_prod:{p['id']}",
                )
            ]
        )
    if is_admin:
        rows.append([InlineKeyboardButton("➕ Add Product", callback_data="adm_add_prod")])
    rows.append([InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")])

    txt = "🛍 *Store Products*\nSelect a product to purchase using your balance:"
    if is_callback:
        await safe_edit(target_message_or_query, txt, InlineKeyboardMarkup(rows))
    else:
        await target_message_or_query.reply_text(txt, reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown")


async def send_admin_panel(target_message, user):
    if user.id != ADMIN_ID:
        await target_message.reply_text(
            "🔒 Only the bot owner can access admin controls.",
            reply_markup=side_start_keyboard(False),
        )
        return
    with get_conn() as conn:
        u_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        f_count = conn.execute("SELECT COUNT(*) AS c FROM latest_files").fetchone()["c"]
        p_count = conn.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"]
        avail_keys = conn.execute("SELECT COUNT(*) AS c FROM keys_stock WHERE is_sold = 0").fetchone()["c"]
        sold_keys = conn.execute("SELECT COUNT(*) AS c FROM keys_stock WHERE is_sold = 1").fetchone()["c"]
        pend_trx = conn.execute("SELECT COUNT(*) AS c FROM transactions WHERE status = 'pending'").fetchone()["c"]
    txt = (
        "🛠 *OWNER CONTROL PANEL*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• Users: *{u_count}* | Files: *{f_count}* | Products: *{p_count}*\n"
        f"• Keys: *{avail_keys}* avail / *{sold_keys}* sold\n"
        f"• Pending Trx: *{pend_trx}* | Ref Bonus: *{get_setting('ref_bonus', '10')} BDT*"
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
    await send_home(update.message, user, context, ref_id)


async def files_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    await register_user(user, context)
    await send_latest_files(update.message, user.id, is_callback=False)


async def store_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    await register_user(user, context)
    await send_store_products(update.message, user.id, is_callback=False)


async def balance_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    await register_user(user, context)
    with get_conn() as conn:
        row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user.id,)).fetchone()
    bal = float(row["balance"]) if row else 0.0
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📲 bKash", callback_data="pay_method:bKash"),
                InlineKeyboardButton("📲 Nagad", callback_data="pay_method:Nagad"),
            ],
            [InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")],
        ]
    )
    await update.message.reply_text(
        f"💳 *Balance & Deposit*\nCurrent Balance: *{bal:.0f} BDT*\n\nSelect payment method to add balance:",
        reply_markup=kb,
        parse_mode="Markdown",
    )


async def account_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    await register_user(user, context)
    with get_conn() as conn:
        row = conn.execute("SELECT balance, ref_count FROM users WHERE user_id = ?", (user.id,)).fetchone()
        keys = conn.execute("SELECT tier, key_value FROM keys_stock WHERE buyer_id = ? ORDER BY id DESC LIMIT 5", (user.id,)).fetchall()
        orders = conn.execute("SELECT item_name, amount FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 5", (user.id,)).fetchall()
    bal = float(row["balance"]) if row else 0.0
    refs = int(row["ref_count"]) if row else 0
    lines = [
        "👤 *My Account*",
        f"• ID: `{user.id}`",
        f"• Balance: *{bal:.0f} BDT*",
        f"• Referrals: *{refs}*",
    ]
    if keys:
        lines.append("\n🔑 *Recent Keys:*")
        for k in keys:
            lines.append(f"  • `{k['key_value']}` (*{k['tier'].upper()}*)")
    if orders:
        lines.append("\n🧾 *Recent Orders:*")
        for o in orders:
            lines.append(f"  • {o['item_name']} — *{float(o['amount']):.0f} BDT*")
    await update.message.reply_text(
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")]]),
        parse_mode="Markdown",
    )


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
        note = get_setting("welcome_note", "")
        txt = (
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🐬 *{BRAND_NAME}* 🐬\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"👋 Welcome, *{user.first_name or 'User'}*!\n"
            f"🆔 Your ID: `{user.id}`\n"
            f"_{note}_"
        )
        await safe_edit(query, txt, main_menu_keyboard(is_admin))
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
                await safe_edit(query, "⚠️ Product not found.", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Store", callback_data="u_store")]]))
                return
            if int(prod["stock_count"]) <= 0:
                await safe_edit(query, "❌ *Out of Stock!*", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Store", callback_data="u_store")]]))
                return
            u_row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user.id,)).fetchone()
            bal = float(u_row["balance"]) if u_row else 0.0
            price = float(prod["price"])
            if bal < price:
                kb = InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("💳 Add Balance", callback_data="u_addbal")],
                        [InlineKeyboardButton("🔙 Store", callback_data="u_store")],
                    ]
                )
                await safe_edit(query, f"❌ *Insufficient Balance!*\nNeed *{price:.0f} BDT*, available *{bal:.0f} BDT*.", kb)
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
            f"✅ *Order Completed!*\n"
            f"• Product: *{prod['name']}*\n"
            f"• Paid: *{price:.0f} BDT*\n"
            f"• Access Link: [Open Product]({prod['file_url']})",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")]]),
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
        await safe_edit(query, "🔑 *Select Key Package*", buy_tier_menu())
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
                        [InlineKeyboardButton("💳 Add Balance", callback_data="u_addbal")],
                        [InlineKeyboardButton("🔙 Back", callback_data="u_buy_keys")],
                    ]
                )
                await safe_edit(query, f"❌ *Insufficient Balance!* Need *{price:.0f}*, have *{bal:.0f} BDT*.", kb)
                return

            key_row = conn.execute(
                "SELECT id, key_value FROM keys_stock WHERE tier = ? AND is_sold = 0 ORDER BY id ASC LIMIT 1",
                (tier,),
            ).fetchone()
            if not key_row:
                await safe_edit(query, "⚠️ *Out of Stock!*", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="u_buy_keys")]]))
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
            f"✅ *Key Delivered!*\n• Plan: *{tier.upper()}*\n• Key: `{key_row['key_value']}`",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")]]),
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
                [InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")],
            ]
        )
        await safe_edit(query, "💳 *Add Balance*\nSelect payment method:", kb)
        return

    if data.startswith("pay_method:"):
        method = data.split(":", 1)[1]
        num = get_setting("bkash", "N/A") if method == "bKash" else get_setting("nagad", "N/A")
        context.user_data["awaiting"] = "pay_amount"
        context.user_data["pay_method"] = method
        await safe_edit(
            query,
            f"📲 *{method} Send Money*\nNumber: `{num}`\n\nSend *amount (BDT)* (e.g. `100`):",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="u_addbal")]]),
        )
        return

    if data == "u_acc":
        with get_conn() as conn:
            row = conn.execute("SELECT balance, ref_count FROM users WHERE user_id = ?", (user.id,)).fetchone()
            keys = conn.execute("SELECT tier, key_value FROM keys_stock WHERE buyer_id = ? ORDER BY id DESC LIMIT 5", (user.id,)).fetchall()
            orders = conn.execute("SELECT item_name, amount FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 5", (user.id,)).fetchall()
        bal = float(row["balance"]) if row else 0.0
        refs = int(row["ref_count"]) if row else 0
        lines = [
            "👤 *My Account*",
            f"• ID: `{user.id}`",
            f"• Balance: *{bal:.0f} BDT*",
            f"• Referrals: *{refs}*",
        ]
        if keys:
            lines.append("\n🔑 *Recent Keys:*")
            for k in keys:
                lines.append(f"  • `{k['key_value']}` (*{k['tier'].upper()}*)")
        if orders:
            lines.append("\n🧾 *Recent Orders:*")
            for o in orders:
                lines.append(f"  • {o['item_name']} — *{float(o['amount']):.0f} BDT*")
        await safe_edit(
            query,
            "\n".join(lines),
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")]]),
        )
        return

    if data == "u_ref_sup":
        bot_username = context.bot.username or "Bot"
        link = f"https://t.me/{bot_username}?start=ref_{user.id}"
        sup = get_setting("support_link", "https://t.me/itzabdullah_82")
        st = "🟢 Active" if get_setting("ref_enabled", "1") == "1" else "🔴 Paused"
        txt = (
            f"🎁 *Referral Program*\n"
            f"Status: *{st}* (*{get_setting('ref_bonus', '10')} BDT*)\n"
            f"Invite Link:\n`{link}`\n\n"
            f"📞 Need help? Tap Support below."
        )
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("💬 Support", url=sup)],
                [InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")],
            ]
        )
        await safe_edit(query, txt, kb)
        return

    if not is_admin:
        await safe_edit(query, "🔒 Only the owner can use admin controls.")
        return

    if data == "adm_panel":
        context.user_data.clear()
        if query.message:
            await send_admin_panel(query.message, user)
        return

    if data == "adm_add_file":
        context.user_data["awaiting"] = "adm_add_file"
        txt = (
            "📁 *Add Latest File*\n"
            "Send in one line:\n"
            "`File Title | Sector | Version/Size | https://download-link`\n\n"
            "Example:\n"
            "`Internal-5.3xx.apk | Android | v5.3xx • 5.6 MB | https://example.com/file.apk`"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="adm_panel")]]))
        return

    if data == "adm_del_file":
        with get_conn() as conn:
            files = conn.execute("SELECT id, title FROM latest_files ORDER BY id DESC LIMIT 15").fetchall()
        rows = [[InlineKeyboardButton(f"🗑 #{f['id']} {f['title']}", callback_data=f"del_lfile:{f['id']}")] for f in files]
        rows.append([InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")])
        await safe_edit(query, "🗑 *Delete Latest File*:", InlineKeyboardMarkup(rows))
        return

    if data.startswith("del_lfile:"):
        fid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            conn.execute("DELETE FROM latest_files WHERE id = ?", (fid,))
            conn.commit()
        await safe_edit(query, f"✅ Deleted file `#{fid}`.", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")]]))
        return

    if data == "adm_add_prod":
        context.user_data["awaiting"] = "adm_add_prod"
        txt = (
            "🛍 *Add Store Product*\n"
            "Send in one line:\n"
            "`Product Name | Price | Stock | https://link | Short Description`\n\n"
            "Example:\n"
            "`Dolphin Pro Panel | 350 | 20 | https://example.com/panel | Instant access`"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="adm_panel")]]))
        return

    if data == "adm_del_prod":
        with get_conn() as conn:
            prods = conn.execute("SELECT id, name, price FROM products ORDER BY id DESC LIMIT 15").fetchall()
        rows = [[InlineKeyboardButton(f"🗑 #{p['id']} {p['name']} ({float(p['price']):.0f})", callback_data=f"del_prod:{p['id']}")] for p in prods]
        rows.append([InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")])
        await safe_edit(query, "🗑 *Delete Store Product*:", InlineKeyboardMarkup(rows))
        return

    if data.startswith("del_prod:"):
        pid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            conn.execute("DELETE FROM products WHERE id = ?", (pid,))
            conn.commit()
        await safe_edit(query, f"✅ Deleted product `#{pid}`.", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")]]))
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
            await safe_edit(query, "✅ No pending transactions.", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")]]))
            return
        for r in rows:
            kb = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("✅ Approve", callback_data=f"trx_ok:{r['id']}"),
                        InlineKeyboardButton("❌ Reject/Block", callback_data=f"trx_no:{r['id']}"),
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
                    await context.bot.send_message(chat_id=t_uid, text=f"✅ Payment Approved! +{amt:.0f} BDT (`{trx_code}`).", parse_mode="Markdown")
                except Exception:
                    pass
            else:
                conn.execute("UPDATE transactions SET status = 'rejected' WHERE id = ?", (row_id,))
                conn.commit()
                await safe_edit(query, f"❌ Rejected & Blocked `{trx_code}`.")
                try:
                    await context.bot.send_message(chat_id=t_uid, text=f"❌ TrxID `{trx_code}` rejected.", parse_mode="Markdown")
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
                [InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")],
            ]
        )
        await safe_edit(query, "➕ *Add Keys* — Select tier:", kb)
        return

    if data.startswith("set_key_tier:"):
        tier = data.split(":", 1)[1]
        context.user_data["awaiting"] = f"add_keys:{tier}"
        await safe_edit(query, f"Send keys for *{tier.upper()}* (one per line):", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="adm_addkeys")]]))
        return

    if data == "adm_orders":
        with get_conn() as conn:
            orders = conn.execute("SELECT user_id, item_name, amount FROM orders ORDER BY id DESC LIMIT 10").fetchall()
            keys = conn.execute("SELECT tier, key_value, buyer_id FROM keys_stock WHERE is_sold = 1 ORDER BY id DESC LIMIT 10").fetchall()
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")]])
        lines = ["📦 *Recent Orders & Sold Keys*"]
        for o in orders:
            lines.append(f"• `{o['user_id']}` bought *{o['item_name']}* (*{float(o['amount']):.0f} BDT*)")
        for k in keys:
            lines.append(f"• Key `{k['key_value']}` (*{k['tier']}*) → `{k['buyer_id']}`")
        if len(lines) == 1:
            lines.append("No sales yet.")
        await safe_edit(query, "\n".join(lines), kb)
        return

    if data == "adm_users_bal":
        with get_conn() as conn:
            rows = conn.execute("SELECT user_id, first_name, balance FROM users ORDER BY joined_at DESC LIMIT 12").fetchall()
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("💵 Add / Deduct Balance", callback_data="adm_addbal")],
                [InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")],
            ]
        )
        txt = "👥 *Recent Users*\n" + "\n".join(
            f"• `{r['user_id']}` — {r['first_name'] or 'User'} (*{float(r['balance']):.0f} BDT*)" for r in rows
        )
        await safe_edit(query, txt, kb)
        return

    if data == "adm_addbal":
        context.user_data["awaiting"] = "add_balance"
        await safe_edit(query, "💵 Send `USER_ID AMOUNT` (use `-` to deduct, e.g. `123456789 200`):", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="adm_panel")]]))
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
                    InlineKeyboardButton("Ref Bonus", callback_data="set_cfg:ref_bonus"),
                ],
                [
                    InlineKeyboardButton("bKash", callback_data="set_cfg:bkash"),
                    InlineKeyboardButton("Nagad", callback_data="set_cfg:nagad"),
                ],
                [
                    InlineKeyboardButton("Support", callback_data="set_cfg:support_link"),
                    InlineKeyboardButton("Banner Note", callback_data="set_cfg:welcome_note"),
                ],
                [InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")],
            ]
        )
        txt = (
            "⚙️ *Settings*\n"
            f"• Prices: *{get_setting('price_1d')}* / *{get_setting('price_3d')}* / *{get_setting('price_7d')}* / *{get_setting('price_15d')}* / *{get_setting('price_30d')}*\n"
            f"• Ref Bonus: *{get_setting('ref_bonus')} BDT*\n"
            f"• bKash: `{get_setting('bkash')}` | Nagad: `{get_setting('nagad')}`"
        )
        await safe_edit(query, txt, kb)
        return

    if data.startswith("set_cfg:"):
        k = data.split(":", 1)[1]
        context.user_data["awaiting"] = f"cfg:{k}"
        await safe_edit(query, f"Send new *{k}* (`{get_setting(k)}`):", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="adm_settings")]]))
        return

    if data == "adm_bcast":
        context.user_data["awaiting"] = "broadcast"
        await safe_edit(query, "📣 Send broadcast message:", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="adm_panel")]]))
        return


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return

    text = (update.message.text or "").strip()
    awaiting = context.user_data.get("awaiting")

    if text in ("🔵 Start", "Start"):
        context.user_data.clear()
        await send_home(update.message, user, context)
        return

    if text in ("⚙️ Admin", "Admin"):
        context.user_data.clear()
        await send_admin_panel(update.message, user)
        return

    if not awaiting:
        return

    if awaiting == "pay_amount":
        try:
            amt = float(text)
            if amt <= 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text("⚠️ Enter a valid positive amount (e.g. `100`).", parse_mode="Markdown")
            return
        context.user_data["pay_amount"] = amt
        context.user_data["awaiting"] = "pay_trx"
        await update.message.reply_text("🔖 Send *TrxID* (6–20 letters/numbers):", parse_mode="Markdown")
        return

    if awaiting == "pay_trx":
        clean_trx = text.upper()
        if not validate_trx_id(clean_trx):
            await update.message.reply_text("🚫 *Invalid TrxID!* Send a valid TrxID:", parse_mode="Markdown")
            return

        with get_conn() as conn:
            dup = conn.execute("SELECT status FROM transactions WHERE trx_id = ?", (clean_trx,)).fetchone()
            if dup:
                await update.message.reply_text(f"🚫 *Duplicate/Blocked TrxID!* `{clean_trx}` (`{dup['status']}`).", parse_mode="Markdown")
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
                f"✅ Added *{amt:.0f} BDT* (`{clean_trx}`).",
                parse_mode="Markdown",
                reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
            )
        else:
            await update.message.reply_text(
                f"⏳ TrxID `{clean_trx}` (*{amt:.0f} BDT*) sent for verification.",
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
        await update.message.reply_text(f"✅ Added *{title}* to Latest Files.", reply_markup=admin_panel_menu(), parse_mode="Markdown")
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
        await update.message.reply_text(f"✅ Added product *{name}* (*{price:.0f} BDT*).", reply_markup=admin_panel_menu(), parse_mode="Markdown")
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
        await update.message.reply_text(f"✅ Updated balance of `{uid}` by *{amt:.0f} BDT*.", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        try:
            await context.bot.send_message(chat_id=uid, text=f"💳 Balance updated by *{amt:.0f} BDT*!", parse_mode="Markdown")
        except Exception:
            pass
        return

    if awaiting.startswith("cfg:"):
        cfg_key = awaiting.split(":", 1)[1]
        set_setting(cfg_key, text)
        await update.message.reply_text(f"✅ Updated *{cfg_key}* to `{text}`.", reply_markup=admin_panel_menu(), parse_mode="Markdown")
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
        await update.message.reply_text(f"📣 Sent to *{sent}* / *{len(users)}* user(s).", reply_markup=admin_panel_menu(), parse_mode="Markdown")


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
    app.add_handler(CommandHandler("files", files_cmd))
    app.add_handler(CommandHandler("store", store_cmd))
    app.add_handler(CommandHandler("balance", balance_cmd))
    app.add_handler(CommandHandler("account", account_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    logger.info("Dolphin Sales Bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
