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
BRAND_NAME = "PREMIUM PANEL HUB"
DB_NAME = "panel_sales_en.db"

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
        self.wfile.write(b"Panel Sales Bot is live!")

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
                price_1d REAL DEFAULT 100.0,
                price_3d REAL DEFAULT 250.0,
                price_7d REAL DEFAULT 500.0,
                price_15d REAL DEFAULT 900.0,
                price_30d REAL DEFAULT 1500.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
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
            "auto_approve": "0",
            "custom_key_enabled": "1",
            "key_prefix": "VIP",
            "bkash": "017XXXXXXXX",
            "nagad": "018XXXXXXXX",
            "support_link": "https://t.me/itzabdullah_82",
            "welcome_note": "⚡ Instant keys, fresh builds, multi-panel pricing & fast top-up.",
        }
        for k, v in defaults.items():
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v)
            )
        cur.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES ('auto_approve', '0')"
        )

        if cur.execute("SELECT COUNT(*) AS c FROM panels").fetchone()["c"] == 0:
            sample_panels = [
                ("Booyah Hunters", "🛡️ Main-ID safe VIP build • Ultra smooth aim & speed", 10.0, 25.0, 50.0, 90.0, 140.0),
                ("Dolphin Pro", "🐬 High-precision touch & recoil stability panel", 15.0, 35.0, 70.0, 120.0, 200.0),
                ("Shadow Core", "⚡ Lightweight performance panel for low-end devices", 12.0, 30.0, 60.0, 100.0, 170.0),
            ]
            cur.executemany(
                "INSERT INTO panels (name, description, price_1d, price_3d, price_7d, price_15d, price_30d) VALUES (?, ?, ?, ?, ?, ?, ?)",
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


def tier_label(tier: str) -> str:
    return {
        "1d": "1 Day",
        "3d": "3 Days",
        "7d": "7 Days",
        "15d": "15 Days",
        "30d": "30 Days",
    }.get(tier.lower(), tier.upper())


def get_panel_price(panel_row, tier: str) -> float:
    col = f"price_{tier}"
    return float(panel_row[col]) if col in panel_row.keys() else 0.0


def build_welcome_text(user_id: int, first_name: str) -> str:
    brand = get_setting("brand_name", BRAND_NAME)
    note = get_setting("welcome_note", "⚡ Instant keys, fresh builds, multi-panel pricing & fast top-up.")
    maint_txt = "\n🚧 *Maintenance Mode Active:* Purchases and orders are temporarily paused.\n" if is_maintenance() else ""
    return (
        "✨━━━━━━━━━━━━━━━━━━━━✨\n"
        f"🚀 *{brand}* 🚀\n"
        "✨━━━━━━━━━━━━━━━━━━━━✨\n\n"
        f"👋 Welcome, *{first_name or 'Member'}*!\n"
        f"🆔 User ID: `{user_id}`\n"
        f"_{note}_\n"
        f"{maint_txt}\n"
        "👇 Choose an option below:"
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
                text=f"🎉 *Referral Bonus Earned!*\n👤 Referred User: `{user.id}`\n💰 Bonus: *+{bonus_added:.0f} BDT*",
                parse_mode="Markdown",
            )
        except Exception:
            pass

    if is_new:
        try:
            total_users = get_conn().execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🌟 *New User Joined*\n• ID: `{user.id}`\n• Total Users: *{total_users}*",
                parse_mode="Markdown",
            )
        except Exception:
            pass


def main_menu_keyboard(is_admin=False):
    rows = [
        [
            InlineKeyboardButton("📂 Latest Files", callback_data="u_latest_files"),
            InlineKeyboardButton("🛍 Panel Store", callback_data="u_panels"),
        ],
        [
            InlineKeyboardButton("🔑 Buy Key", callback_data="u_panels"),
            InlineKeyboardButton("💳 Add Balance", callback_data="u_addbal"),
        ],
        [
            InlineKeyboardButton("👤 My Account", callback_data="u_acc"),
            InlineKeyboardButton("🎁 Refer & Support", callback_data="u_ref_sup"),
        ],
    ]
    if is_admin:
        rows.append([InlineKeyboardButton("⚙️ Admin Control Center", callback_data="adm_panel")])
    return InlineKeyboardMarkup(rows)


def admin_panel_menu():
    ref_st = "🟢 ON" if get_setting("ref_enabled", "1") == "1" else "🔴 OFF"
    cust_st = "✍️ Custom" if get_setting("custom_key_enabled", "1") == "1" else "📦 Stock"
    maint_st = "🔴 ON" if is_maintenance() else "🟢 OFF"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🧩 Panels (+ / -)", callback_data="adm_panels"),
                InlineKeyboardButton("💲 Set Panel Prices", callback_data="adm_prices"),
            ],
            [
                InlineKeyboardButton("➕ Add Stock Keys", callback_data="adm_addkeys"),
                InlineKeyboardButton("📊 Key Stock", callback_data="adm_stock_sum"),
            ],
            [
                InlineKeyboardButton("📤 Add File", callback_data="adm_add_file"),
                InlineKeyboardButton("🗑 Delete File", callback_data="adm_del_file"),
            ],
            [
                InlineKeyboardButton("⏳ Pending Trx", callback_data="adm_pending"),
                InlineKeyboardButton("🧾 Orders Log", callback_data="adm_orders"),
            ],
            [
                InlineKeyboardButton("💵 Give Balance", callback_data="adm_addbal"),
                InlineKeyboardButton("👥 Users List", callback_data="adm_users"),
            ],
            [
                InlineKeyboardButton(f"🔑 Mode: {cust_st}", callback_data="adm_tog_ckey"),
                InlineKeyboardButton(f"🎁 Refer: {ref_st}", callback_data="adm_tog_ref"),
            ],
            [
                InlineKeyboardButton(f"🚧 Maint: {maint_st}", callback_data="adm_tog_maint"),
                InlineKeyboardButton("⚙️ Settings", callback_data="adm_settings"),
            ],
            [
                InlineKeyboardButton("📣 Broadcast", callback_data="adm_bcast"),
                InlineKeyboardButton("🏠 Main Menu", callback_data="u_home"),
            ],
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
        await target_message.reply_text("✨ Menu loaded", reply_markup=ReplyKeyboardRemove())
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
        back_rows.append([InlineKeyboardButton("➕ Add New File", callback_data="adm_add_file")])
    back_rows.append([InlineKeyboardButton("🏠 Main Menu", callback_data="u_home")])

    header = "📂 *Latest Files & Downloads*\nSelect a file below to download:"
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
            f"   ⬇️ [Download Link]({f['file_url']})"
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
            "🚧 *Under Maintenance!*\nOur store is currently undergoing maintenance. Please check back shortly.",
            InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="u_home")]]),
        )
        return

    with get_conn() as conn:
        panels = conn.execute("SELECT id, name, description, price_1d FROM panels ORDER BY id ASC").fetchall()

    rows = []
    for p in panels:
        rows.append(
            [InlineKeyboardButton(f"🛡️ {p['name']} • From {float(p['price_1d']):.0f} BDT", callback_data=f"open_panel:{p['id']}")]
        )
    if is_admin:
        rows.append([InlineKeyboardButton("➕ Create New Panel", callback_data="adm_add_panel")])
    rows.append([InlineKeyboardButton("🏠 Main Menu", callback_data="u_home")])

    txt = (
        "🛍 *Available Panels*\n"
        "Each panel has its own custom pricing & duration plans.\n"
        "👇 Pick a panel to view prices:"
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

    custom_on = get_setting("custom_key_enabled", "1") == "1"
    tiers = ["1d", "3d", "7d", "15d", "30d"]
    rows = []
    for t in tiers:
        price = get_panel_price(panel, t)
        if price <= 0:
            continue
        if custom_on:
            btn_txt = f"✍️ {tier_label(t)} — {price:.0f} BDT"
            cb = f"ckey_start:{panel_id}:{t}"
        else:
            with get_conn() as conn:
                stk = conn.execute(
                    "SELECT COUNT(*) AS c FROM keys_stock WHERE panel_id = ? AND tier = ? AND is_sold = 0",
                    (panel_id, t),
                ).fetchone()["c"]
            st_lbl = f" ({stk} left)" if is_admin else ""
            btn_txt = f"🔑 {tier_label(t)} — {price:.0f} BDT{st_lbl}"
            cb = f"buy_pkey:{panel_id}:{t}"
        rows.append([InlineKeyboardButton(btn_txt, callback_data=cb)])

    if not rows:
        rows.append([InlineKeyboardButton("✍️ 1 Day — Set Price in Admin", callback_data=f"ckey_start:{panel_id}:1d")])

    rows.append([InlineKeyboardButton("⬅️ Back to Panels", callback_data="u_panels")])
    desc_txt = f"\n_{panel['description']}_" if panel["description"] else ""
    txt = f"🛡️ *{panel['name']}*{desc_txt}\n\n💎 Select a duration package:"
    await safe_edit(query, txt, InlineKeyboardMarkup(rows))


async def send_admin_panel(target_message, user):
    if user.id != ADMIN_ID:
        await target_message.reply_text("🔒 Admin access only.")
        return
    with get_conn() as conn:
        u_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        pnl_count = conn.execute("SELECT COUNT(*) AS c FROM panels").fetchone()["c"]
        f_count = conn.execute("SELECT COUNT(*) AS c FROM latest_files").fetchone()["c"]
        avail_keys = conn.execute("SELECT COUNT(*) AS c FROM keys_stock WHERE is_sold = 0").fetchone()["c"]
        sold_keys = conn.execute("SELECT COUNT(*) AS c FROM keys_stock WHERE is_sold = 1").fetchone()["c"]
        pend_trx = conn.execute("SELECT COUNT(*) AS c FROM transactions WHERE status = 'pending'").fetchone()["c"]

    mode_lbl = "Custom Key" if get_setting("custom_key_enabled", "1") == "1" else "Stock Key"
    maint_lbl = "🔴 ON" if is_maintenance() else "🟢 OFF"
    txt = (
        "⚙️ *Admin Control Center*\n"
        "✨━━━━━━━━━━━━━━━━━━━━✨\n"
        f"• Panels: *{pnl_count}* | Users: *{u_count}* | Files: *{f_count}*\n"
        f"• Key Mode: *{mode_lbl}* (Prefix: `{get_setting('key_prefix', 'VIP')}`)\n"
        f"• Keys: *{avail_keys}* available / *{sold_keys}* sold | Pending: *{pend_trx}*\n"
        f"• Maintenance: *{maint_lbl}*"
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

    if data.startswith("ckey_start:"):
        if is_maintenance() and not is_admin:
            await safe_edit(query, "🚧 Bot is currently under maintenance.")
            return
        _, p_str, tier = data.split(":")
        panel_id = int(p_str)
        with get_conn() as conn:
            panel = conn.execute("SELECT * FROM panels WHERE id = ?", (panel_id,)).fetchone()
            u_row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user.id,)).fetchone()
        if not panel:
            return
        price = get_panel_price(panel, tier)
        bal = float(u_row["balance"]) if u_row else 0.0
        if bal < price:
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("💳 Add Balance", callback_data="u_addbal")],
                    [InlineKeyboardButton("⬅️ Back", callback_data=f"open_panel:{panel_id}")],
                ]
            )
            await safe_edit(
                query,
                f"❌ *Insufficient Balance!*\nRequired: *{price:.0f} BDT* | Your Balance: *{bal:.0f} BDT*.",
                kb,
            )
            return

        context.user_data["awaiting"] = f"custom_key_word:{panel_id}:{tier}"
        sample_key = build_final_custom_key(panel["name"], "ABDULLAH", tier)
        txt = (
            f"✍️ *Custom Key — {panel['name']} ({tier_label(tier)})*\n"
            f"• Price: *{price:.0f} BDT*\n"
            f"Enter your custom name or tag (3–16 letters/numbers, e.g., `ABDULLAH` → `{sample_key}`):"
        )
        await safe_edit(
            query,
            txt,
            InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data=f"open_panel:{panel_id}")]]),
        )
        return

    if data.startswith("buy_pkey:"):
        if is_maintenance() and not is_admin:
            await safe_edit(query, "🚧 Bot is currently under maintenance.")
            return
        _, p_str, tier = data.split(":")
        panel_id = int(p_str)
        with get_conn() as conn:
            panel = conn.execute("SELECT * FROM panels WHERE id = ?", (panel_id,)).fetchone()
            u_row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user.id,)).fetchone()
            if not panel:
                return
            price = get_panel_price(panel, tier)
            bal = float(u_row["balance"]) if u_row else 0.0
            if bal < price:
                kb = InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("💳 Add Balance", callback_data="u_addbal")],
                        [InlineKeyboardButton("⬅️ Back", callback_data=f"open_panel:{panel_id}")],
                    ]
                )
                await safe_edit(
                    query,
                    f"❌ *Insufficient Balance!*\nRequired: *{price:.0f} BDT* | Your Balance: *{bal:.0f} BDT*.",
                    kb,
                )
                return

            key_row = conn.execute(
                "SELECT id, key_value FROM keys_stock WHERE panel_id = ? AND tier = ? AND is_sold = 0 ORDER BY id ASC LIMIT 1",
                (panel_id, tier),
            ).fetchone()
            if not key_row:
                await safe_edit(
                    query,
                    "⚠️ Out of stock for this duration!",
                    InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=f"open_panel:{panel_id}")]]),
                )
                return

            conn.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (price, user.id))
            conn.execute(
                "UPDATE keys_stock SET is_sold = 1, buyer_id = ?, sold_at = CURRENT_TIMESTAMP WHERE id = ?",
                (user.id, key_row["id"]),
            )
            conn.execute(
                "INSERT INTO orders (user_id, item_type, item_name, amount, delivered_data) VALUES (?, 'key', ?, ?, ?)",
                (user.id, f"{panel['name']} ({tier_label(tier)})", price, key_row["key_value"]),
            )
            conn.commit()

        await safe_edit(
            query,
            "🎉 *Key Delivered!*\n"
            f"• Panel: *{panel['name']}*\n"
            f"• Duration: *{tier_label(tier)}*\n"
            f"• Key: `{key_row['key_value']}`",
            InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="u_home")]]),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🛒 *{panel['name']}* ({tier_label(tier)}) key sold to `{user.id}` (`{key_row['key_value']}`).",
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
                [InlineKeyboardButton("🏠 Main Menu", callback_data="u_home")],
            ]
        )
        await safe_edit(query, "💳 *Add Balance*\nChoose your payment method:", kb)
        return

    if data.startswith("pay_method:"):
        method = data.split(":", 1)[1]
        num = get_setting("bkash", "N/A") if method == "bKash" else get_setting("nagad", "N/A")
        context.user_data["awaiting"] = "pay_trx"
        context.user_data["pay_method"] = method
        txt = (
            f"📲 *{method} Send Money*\n"
            f"📞 Number: `{num}`\n\n"
            "After sending payment, send only your *TrxID* (8–15 alphanumeric chars, e.g., `8A7B9C2D1E`):"
        )
        await safe_edit(
            query,
            txt,
            InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="u_addbal")]]),
        )
        return

    if data == "u_acc":
        with get_conn() as conn:
            row = conn.execute("SELECT balance, ref_count FROM users WHERE user_id = ?", (user.id,)).fetchone()
            orders = conn.execute("SELECT item_name, amount, delivered_data FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 6", (user.id,)).fetchall()
        bal = float(row["balance"]) if row else 0.0
        refs = int(row["ref_count"]) if row else 0
        lines = [
            "👤 *My Account*",
            f"• User ID: `{user.id}`",
            f"• Balance: *{bal:.0f} BDT*",
            f"• Referrals: *{refs}*",
        ]
        if orders:
            lines.append("\n🧾 *Recent Orders & Keys:*")
            for o in orders:
                lines.append(f"  • {o['item_name']} — *{float(o['amount']):.0f} BDT* → `{o['delivered_data']}`")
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
            f"• Bonus: *{bonus} BDT per valid referral*\n"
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
            panels = conn.execute("SELECT id, name, price_1d FROM panels ORDER BY id ASC").fetchall()
        rows = [[InlineKeyboardButton("➕ Create New Panel", callback_data="adm_add_panel")]]
        for p in panels:
            rows.append([InlineKeyboardButton(f"🗑 Delete: {p['name']} ({float(p['price_1d']):.0f} BDT)", callback_data=f"del_panel:{p['id']}")])
        rows.append([InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")])
        await safe_edit(query, "🧩 *Panel Manager*\nCreate a new panel or delete an existing one:", InlineKeyboardMarkup(rows))
        return

    if data == "adm_add_panel":
        context.user_data["awaiting"] = "adm_add_panel"
        txt = (
            "➕ *Create New Panel*\n"
            "Format: `Panel Name | Description | 1d | 3d | 7d | 15d | 30d`\n\n"
            "Example:\n`Booyah Hunters | Main ID safe VIP | 10 | 25 | 50 | 90 | 140`"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="adm_panels")]]))
        return

    if data.startswith("del_panel:"):
        pid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            conn.execute("DELETE FROM panels WHERE id = ?", (pid,))
            conn.execute("DELETE FROM keys_stock WHERE panel_id = ?", (pid,))
            conn.commit()
        await safe_edit(query, "✅ Panel deleted.", InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Panel Manager", callback_data="adm_panels")]]))
        return

    if data == "adm_prices":
        with get_conn() as conn:
            panels = conn.execute("SELECT id, name, price_1d, price_7d, price_30d FROM panels ORDER BY id ASC").fetchall()
        rows = [
            [InlineKeyboardButton(f"💲 {p['name']} (1d:{float(p['price_1d']):.0f} | 7d:{float(p['price_7d']):.0f} | 30d:{float(p['price_30d']):.0f})", callback_data=f"edit_p_prices:{p['id']}")]
            for p in panels
        ]
        rows.append([InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")])
        await safe_edit(query, "💲 *Set Individual Panel Prices*\nSelect a panel to customize its prices:", InlineKeyboardMarkup(rows))
        return

    if data.startswith("edit_p_prices:"):
        pid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            p = conn.execute("SELECT * FROM panels WHERE id = ?", (pid,)).fetchone()
        if not p:
            return
        context.user_data["awaiting"] = f"set_panel_prices:{pid}"
        txt = (
            f"💲 *{p['name']} — Custom Prices*\n"
            f"Current: 1d `{p['price_1d']:.0f}` | 3d `{p['price_3d']:.0f}` | 7d `{p['price_7d']:.0f}` | 15d `{p['price_15d']:.0f}` | 30d `{p['price_30d']:.0f}`\n\n"
            "Send 5 space-separated prices (`1d 3d 7d 15d 30d`):\n"
            "`10 25 50 90 140`"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="adm_prices")]]))
        return

    if data == "adm_addkeys":
        with get_conn() as conn:
            panels = conn.execute("SELECT id, name FROM panels ORDER BY id ASC").fetchall()
        rows = [[InlineKeyboardButton(f"➕ {p['name']}", callback_data=f"pick_key_panel:{p['id']}")] for p in panels]
        rows.append([InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")])
        await safe_edit(query, "➕ *Add Keys to Panel*\nChoose a panel:", InlineKeyboardMarkup(rows))
        return

    if data.startswith("pick_key_panel:"):
        pid = int(data.split(":", 1)[1])
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("1 Day", callback_data=f"add_pkey:{pid}:1d"),
                    InlineKeyboardButton("3 Days", callback_data=f"add_pkey:{pid}:3d"),
                    InlineKeyboardButton("7 Days", callback_data=f"add_pkey:{pid}:7d"),
                ],
                [
                    InlineKeyboardButton("15 Days", callback_data=f"add_pkey:{pid}:15d"),
                    InlineKeyboardButton("30 Days", callback_data=f"add_pkey:{pid}:30d"),
                ],
                [InlineKeyboardButton("⬅️ Back", callback_data="adm_addkeys")],
            ]
        )
        await safe_edit(query, "Select duration:", kb)
        return

    if data.startswith("add_pkey:"):
        _, p_str, tier = data.split(":")
        context.user_data["awaiting"] = f"add_pkey_vals:{p_str}:{tier}"
        await safe_edit(
            query,
            f"Send keys for *{tier_label(tier)}* (one key per line):",
            InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="adm_addkeys")]]),
        )
        return

    if data == "adm_stock_sum":
        with get_conn() as conn:
            panels = conn.execute("SELECT id, name FROM panels ORDER BY id ASC").fetchall()
            lines = ["📊 *Key Stock Summary*"]
            for p in panels:
                parts = []
                for t in ["1d", "3d", "7d", "15d", "30d"]:
                    c = conn.execute(
                        "SELECT COUNT(*) AS c FROM keys_stock WHERE panel_id = ? AND tier = ? AND is_sold = 0",
                        (p["id"], t),
                    ).fetchone()["c"]
                    parts.append(f"{tier_label(t)}:{c}")
                lines.append(f"\n🛡️ *{p['name']}*\n   " + " | ".join(parts))
        await safe_edit(
            query,
            "\n".join(lines),
            InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")]]),
        )
        return

    if data == "adm_add_file":
        context.user_data["awaiting"] = "adm_add_file"
        txt = (
            "📤 *Add New File*\n"
            "`Title | Sector | Version/Size | https://download-link`\n\n"
            "`Internal-v5.3.apk | Android | v5.3 • 5.6 MB | https://example.com/file.apk`"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="adm_panel")]]))
        return

    if data == "adm_del_file":
        with get_conn() as conn:
            files = conn.execute("SELECT id, title FROM latest_files ORDER BY id DESC LIMIT 15").fetchall()
        rows = [[InlineKeyboardButton(f"🗑 #{f['id']} {f['title'][:24]}", callback_data=f"del_lfile:{f['id']}")] for f in files]
        rows.append([InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")])
        await safe_edit(query, "🗑 *Delete a File:*", InlineKeyboardMarkup(rows))
        return

    if data.startswith("del_lfile:"):
        fid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            conn.execute("DELETE FROM latest_files WHERE id = ?", (fid,))
            conn.commit()
        await safe_edit(query, f"✅ File `#{fid}` deleted.", InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")]]))
        return

    if data == "adm_pending":
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT id, user_id, method, amount, trx_id FROM transactions WHERE status = 'pending' ORDER BY id ASC LIMIT 5"
            ).fetchall()
        if not rows:
            await safe_edit(
                query,
                "✅ No pending transactions.",
                InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")]]),
            )
            return
        for r in rows:
            kb = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("✅ Approve", callback_data=f"trx_ok:{r['id']}"),
                        InlineKeyboardButton("❌ Reject", callback_data=f"trx_no:{r['id']}"),
                    ]
                ]
            )
            if query.message:
                await query.message.reply_text(
                    f"🧾 *Request #{r['id']}*\n• User: `{r['user_id']}`\n• {r['method']} | *{float(r['amount']):.0f} BDT*\n• TrxID: `{r['trx_id']}`",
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
                        text=f"✅ *Balance Added!*\n+{amt:.0f} BDT (`{trx_code}`)",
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
                        text=f"❌ *Request Rejected!*\nTrxID: `{trx_code}`",
                        parse_mode="Markdown",
                    )
                except Exception:
                    pass
        return

    if data == "adm_orders":
        with get_conn() as conn:
            orders = conn.execute("SELECT user_id, item_name, amount, delivered_data FROM orders ORDER BY id DESC LIMIT 10").fetchall()
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")]])
        lines = ["🧾 *Orders & Delivered Keys*"]
        for o in orders:
            lines.append(f"• `{o['user_id']}` → *{o['item_name']}* (*{float(o['amount']):.0f} BDT*) (`{o['delivered_data']}`)")
        if len(lines) == 1:
            lines.append("No orders yet.")
        await safe_edit(query, "\n".join(lines), kb)
        return

    if data == "adm_users":
        with get_conn() as conn:
            rows = conn.execute("SELECT user_id, first_name, balance FROM users ORDER BY joined_at DESC LIMIT 12").fetchall()
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("💵 Give Balance", callback_data="adm_addbal")],
                [InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")],
            ]
        )
        txt = "👥 *Users List*\n" + "\n".join(
            f"• `{r['user_id']}` — {r['first_name'] or 'Member'} (*{float(r['balance']):.0f} BDT*)" for r in rows
        )
        await safe_edit(query, txt, kb)
        return

    if data == "adm_addbal":
        context.user_data["awaiting"] = "add_balance"
        await safe_edit(
            query,
            "💵 Send `<user_id> <amount>` (e.g., `123456789 200` or `-50`):",
            InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="adm_panel")]]),
        )
        return

    if data == "adm_settings":
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("Brand Name", callback_data="set_cfg:brand_name"),
                    InlineKeyboardButton("Key Prefix", callback_data="set_cfg:key_prefix"),
                ],
                [
                    InlineKeyboardButton("Refer Bonus", callback_data="set_cfg:ref_bonus"),
                    InlineKeyboardButton("bKash Number", callback_data="set_cfg:bkash"),
                ],
                [
                    InlineKeyboardButton("Nagad Number", callback_data="set_cfg:nagad"),
                    InlineKeyboardButton("Support Link", callback_data="set_cfg:support_link"),
                ],
                [
                    InlineKeyboardButton("Welcome Note", callback_data="set_cfg:welcome_note"),
                    InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel"),
                ],
            ]
        )
        txt = (
            "⚙️ *Bot Settings*\n"
            f"• Brand: *{get_setting('brand_name', BRAND_NAME)}*\n"
            f"• Key Prefix: `{get_setting('key_prefix', 'VIP')}`\n"
            f"• Refer Bonus: *{get_setting('ref_bonus')} BDT* | bKash: `{get_setting('bkash')}`"
        )
        await safe_edit(query, txt, kb)
        return

    if data.startswith("set_cfg:"):
        k = data.split(":", 1)[1]
        context.user_data["awaiting"] = f"cfg:{k}"
        await safe_edit(
            query,
            f"Send new value for `{k}` (current: `{get_setting(k)}`):",
            InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="adm_settings")]]),
        )
        return

    if data == "adm_bcast":
        context.user_data["awaiting"] = "broadcast"
        await safe_edit(
            query,
            "📣 Type the announcement message for all users:",
            InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="adm_panel")]]),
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

    if awaiting.startswith("custom_key_word:"):
        _, p_str, tier = awaiting.split(":")
        panel_id = int(p_str)
        custom_word = sanitize_custom_text(text)
        if len(custom_word) < 3:
            await update.message.reply_text(
                "⚠️ Enter at least 3 letters or numbers (e.g., `ABDULLAH` or `VIP2026`).",
                parse_mode="Markdown",
            )
            return

        with get_conn() as conn:
            panel = conn.execute("SELECT * FROM panels WHERE id = ?", (panel_id,)).fetchone()
            u_row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user.id,)).fetchone()
            if not panel:
                context.user_data.pop("awaiting", None)
                return
            price = get_panel_price(panel, tier)
            bal = float(u_row["balance"]) if u_row else 0.0
            if bal < price:
                context.user_data.pop("awaiting", None)
                await update.message.reply_text(
                    f"❌ *Insufficient Balance!*\nRequired: *{price:.0f} BDT* | Your Balance: *{bal:.0f} BDT*.",
                    parse_mode="Markdown",
                    reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
                )
                return

            generated_key = build_final_custom_key(panel["name"], custom_word, tier)
            dup = conn.execute("SELECT id FROM keys_stock WHERE key_value = ?", (generated_key,)).fetchone()
            if dup:
                await update.message.reply_text(
                    f"⚠️ `{generated_key}` already exists! Try another name or tag.",
                    parse_mode="Markdown",
                )
                return

            conn.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (price, user.id))
            conn.execute(
                "INSERT INTO keys_stock (panel_id, tier, key_value, is_sold, buyer_id, sold_at) VALUES (?, ?, ?, 1, ?, CURRENT_TIMESTAMP)",
                (panel_id, tier, generated_key, user.id),
            )
            conn.execute(
                "INSERT INTO orders (user_id, item_type, item_name, amount, delivered_data) VALUES (?, 'custom_key', ?, ?, ?)",
                (user.id, f"{panel['name']} ({tier_label(tier)})", price, generated_key),
            )
            conn.commit()

        context.user_data.pop("awaiting", None)
        await update.message.reply_text(
            "🎉 *Custom Key Generated & Delivered!*\n"
            f"• Panel: *{panel['name']}*\n"
            f"• Duration: *{tier_label(tier)}*\n"
            f"• Paid: *{price:.0f} BDT*\n"
            f"• Your Key: `{generated_key}`",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🔑 *Custom Key Sold*\n• User: `{user.id}`\n• Panel: *{panel['name']}* ({tier_label(tier)})\n• Key: `{generated_key}`",
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if awaiting == "pay_trx":
        clean_trx = text.upper()
        if not validate_trx_id(clean_trx):
            await update.message.reply_text(
                "🚫 *Invalid TrxID!*\nEnter 8–15 alphanumeric characters containing both letters and digits (e.g., `8A7B9C2D1E`).",
                parse_mode="Markdown",
            )
            return

        with get_conn() as conn:
            dup = conn.execute("SELECT status FROM transactions WHERE trx_id = ?", (clean_trx,)).fetchone()
            if dup:
                await update.message.reply_text(
                    f"🚫 *Duplicate TrxID!*\n`{clean_trx}` (Status: `{dup['status']}`)",
                    parse_mode="Markdown",
                )
                return

            method = context.user_data.get("pay_method", "bKash")
            conn.execute(
                "INSERT INTO transactions (user_id, method, amount, trx_id, status) VALUES (?, ?, 0.0, ?, 'pending')",
                (user.id, method, clean_trx),
            )
            conn.commit()

        for k in ("awaiting", "pay_method"):
            context.user_data.pop(k, None)

        await update.message.reply_text(
            f"⏳ TrxID `{clean_trx}` submitted for admin review. Balance will be credited once approved.",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"🔔 *New TrxID Submission*\n"
                    f"• User: `{user.id}`\n"
                    f"• Method: *{method}*\n"
                    f"• TrxID: `{clean_trx}`\n\n"
                    f"Tap *💵 Give Balance* or send `{user.id} <amount>`."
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
                "⚠️ Format: `Panel Name | Description | 1d | 3d | 7d | 15d | 30d`",
                reply_markup=admin_panel_menu(),
                parse_mode="Markdown",
            )
            return
        name = parts[0]
        desc = parts[1] if len(parts) > 1 and parts[1] else "Custom VIP Panel"
        prices = [10.0, 25.0, 50.0, 90.0, 140.0]
        for idx in range(5):
            if len(parts) > 2 + idx and parts[2 + idx]:
                try:
                    prices[idx] = float(parts[2 + idx])
                except ValueError:
                    pass
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO panels (name, description, price_1d, price_3d, price_7d, price_15d, price_30d) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name, desc, prices[0], prices[1], prices[2], prices[3], prices[4]),
            )
            conn.commit()
        await update.message.reply_text(
            f"✅ Panel *{name}* created!\n1d: *{prices[0]:.0f}* | 3d: *{prices[1]:.0f}* | 7d: *{prices[2]:.0f}* | 15d: *{prices[3]:.0f}* | 30d: *{prices[4]:.0f} BDT*",
            reply_markup=admin_panel_menu(),
            parse_mode="Markdown",
        )
        return

    if awaiting.startswith("set_panel_prices:"):
        pid = int(awaiting.split(":", 1)[1])
        vals = text.split()
        if len(vals) != 5:
            await update.message.reply_text(
                "⚠️ Enter 5 space-separated prices (e.g., `10 25 50 90 140`).",
                reply_markup=admin_panel_menu(),
                parse_mode="Markdown",
            )
            return
        try:
            p1, p3, p7, p15, p30 = [float(x) for x in vals]
        except ValueError:
            await update.message.reply_text("⚠️ All prices must be valid numbers.", reply_markup=admin_panel_menu())
            return
        with get_conn() as conn:
            conn.execute(
                "UPDATE panels SET price_1d=?, price_3d=?, price_7d=?, price_15d=?, price_30d=? WHERE id=?",
                (p1, p3, p7, p15, p30, pid),
            )
            conn.commit()
        await update.message.reply_text("✅ Panel prices updated!", reply_markup=admin_panel_menu(), parse_mode="Markdown")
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
        await update.message.reply_text(f"✅ Added *{added}* key(s) to *{tier_label(tier)}*.", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        return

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
        await update.message.reply_text(f"✅ File *{title}* added.", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        return

    if awaiting == "add_balance":
        parts = text.split()
        if len(parts) != 2:
            await update.message.reply_text("⚠️ Send `<user_id> <amount>`", reply_markup=admin_panel_menu(), parse_mode="Markdown")
            return
        try:
            uid, amt = int(parts[0]), float(parts[1])
        except ValueError:
            await update.message.reply_text("⚠️ Enter valid numeric values.", reply_markup=admin_panel_menu())
            return
        with get_conn() as conn:
            cur = conn.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amt, uid))
            conn.commit()
        if cur.rowcount == 0:
            await update.message.reply_text(f"⚠️ User `{uid}` not found.", reply_markup=admin_panel_menu(), parse_mode="Markdown")
            return
        await update.message.reply_text(f"✅ Updated `{uid}` balance by *{amt:.0f} BDT*.", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        try:
            await context.bot.send_message(
                chat_id=uid,
                text=f"💳 *{amt:.0f} BDT* has been added to your account balance!",
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if awaiting.startswith("cfg:"):
        cfg_key = awaiting.split(":", 1)[1]
        set_setting(cfg_key, text)
        await update.message.reply_text("✅ Setting updated!", reply_markup=admin_panel_menu(), parse_mode="Markdown")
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
        await update.message.reply_text(f"📣 Sent to *{sent}* / *{len(users)}* users.", reply_markup=admin_panel_menu(), parse_mode="Markdown")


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
    logger.info("Panel Sales Bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
