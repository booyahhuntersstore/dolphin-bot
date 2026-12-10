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
            "brand_name": BRAND_NAME,
            "maintenance_mode": "0",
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

        if cur.execute("SELECT COUNT(*) AS c FROM panels").fetchone()["c"] == 0:
            sample_panels = [
                ("ডলফিন ভিআইপি প্যানেল", "অ্যান্টি-ব্যান মেইন আইডি সেফ প্রিমিয়াম প্যানেল", 100.0, 250.0, 500.0, 900.0, 1500.0),
                ("ফ্ল্যাশ হেডশট প্যানেল", "হাই-স্পিড স্মুথ পারফরম্যান্স প্যানেল", 80.0, 200.0, 400.0, 750.0, 1200.0),
            ]
            cur.executemany(
                "INSERT INTO panels (name, description, price_1d, price_3d, price_7d, price_15d, price_30d) VALUES (?, ?, ?, ?, ?, ?, ?)",
                sample_panels,
            )

        if cur.execute("SELECT COUNT(*) AS c FROM latest_files").fetchone()["c"] == 0:
            sample_files = [
                ("Internal-5.2xx.apk", "অ্যান্ড্রয়েড", "v5.2xx • ৫.৪ MB APK", "https://example.com/Internal-5.2xx.apk", "৫.৪ MB APK"),
                ("Free Fire MAX 2.133.1.apks", "ফ্রি ফায়ার ম্যাক্স", "v2.133.1 • ৩৯৬.৩ MB APKS", "https://example.com/Free-Fire-MAX-2.133.1.apks", "৩৯৬.৩ MB APKS"),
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
    prefix = sanitize_custom_text(get_setting("key_prefix", "DOLPHIN")) or "DOLPHIN"
    p_tag = sanitize_custom_text(panel_name)[:6] or "PNL"
    return f"{prefix}-{p_tag}-{custom_word}-{tier.upper()}"


def tier_bangla(tier: str) -> str:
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


def build_welcome_text(user_id: int, first_name: str) -> str:
    brand = get_setting("brand_name", BRAND_NAME)
    note = get_setting("welcome_note", "ইনস্ট্যান্ট কি, লেটেস্ট ফাইল ও দ্রুত ব্যালেন্স টপ-আপ।")
    maint_txt = "\n🚧 *মেইনটেনেন্স চলছে: বটের কাজ সাময়িকভাবে বন্ধ আছে।*\n" if is_maintenance() else ""
    return (
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🐬 *{brand}* 🐬\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👋 স্বাগতম, *{first_name or 'ইউজার'}*!\n"
        f"🆔 আইডি: `{user_id}`\n"
        f"_{note}_\n"
        f"{maint_txt}\n"
        "👇 নিচ থেকে অপশন বেছে নিন:"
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
                text=f"🎉 *রেফারেল বোনাস!*\nইউজার: `{user.id}`\n💰 +{bonus_added:.0f} টাকা",
                parse_mode="Markdown",
            )
        except Exception:
            pass

    if is_new:
        try:
            total_users = get_conn().execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"✨ *নতুন ইউজার*\n• আইডি: `{user.id}`\n• মোট ইউজার: *{total_users}*",
                parse_mode="Markdown",
            )
        except Exception:
            pass


def main_menu_keyboard(is_admin=False):
    rows = [
        [
            InlineKeyboardButton("📁 লেটেস্ট ফাইল", callback_data="u_latest_files"),
            InlineKeyboardButton("🛍 প্যানেল লিস্ট", callback_data="u_panels"),
        ],
        [
            InlineKeyboardButton("🔑 কি কিনুন", callback_data="u_panels"),
            InlineKeyboardButton("💳 ব্যালেন্স যোগ", callback_data="u_addbal"),
        ],
        [
            InlineKeyboardButton("👤 একাউন্ট", callback_data="u_acc"),
            InlineKeyboardButton("🎁 রেফার ও সাপোর্ট", callback_data="u_ref_sup"),
        ],
    ]
    if is_admin:
        rows.append([InlineKeyboardButton("⚙️ অ্যাডমিন কন্ট্রোল প্যানেল", callback_data="adm_panel")])
    return InlineKeyboardMarkup(rows)


def admin_panel_menu():
    ref_st = "🟢 চালু" if get_setting("ref_enabled", "1") == "1" else "🔴 বন্ধ"
    cust_st = "✍️ কাস্টম" if get_setting("custom_key_enabled", "1") == "1" else "📦 স্টক"
    maint_st = "🔴 চালু" if is_maintenance() else "🟢 বন্ধ"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🛡 প্যানেল তৈরি/ডিলিট", callback_data="adm_panels"),
                InlineKeyboardButton("💲 প্রাইস সেট করুন", callback_data="adm_prices"),
            ],
            [
                InlineKeyboardButton("➕ কি যোগ করুন", callback_data="adm_addkeys"),
                InlineKeyboardButton("🔑 কি স্টক", callback_data="adm_stock_sum"),
            ],
            [
                InlineKeyboardButton("📁 ফাইল যোগ", callback_data="adm_add_file"),
                InlineKeyboardButton("🗑 ফাইল ডিলিট", callback_data="adm_del_file"),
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
                InlineKeyboardButton(f"🚧 মেইনটেনেন্স: {maint_st}", callback_data="adm_tog_maint"),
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
        await target_message.reply_text("🔄 মেনু প্রস্তুত", reply_markup=ReplyKeyboardRemove())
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


async def send_panels_list(query, is_admin=False):
    if is_maintenance() and not is_admin:
        await safe_edit(
            query,
            "🚧 *মেইনটেনেন্স চলছে!*\nবট এখন মেইনটেনেন্স মোডে আছে। কাজ শেষ হলে আবার প্যানেল ও কি কিনতে পারবেন।",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 মূল মেনু", callback_data="u_home")]]),
        )
        return

    with get_conn() as conn:
        panels = conn.execute("SELECT id, name, description FROM panels ORDER BY id ASC").fetchall()

    rows = []
    for p in panels:
        rows.append([InlineKeyboardButton(f"🛡 {p['name']}", callback_data=f"open_panel:{p['id']}")])
    if is_admin:
        rows.append([InlineKeyboardButton("➕ নতুন প্যানেল তৈরি করুন", callback_data="adm_add_panel")])
    rows.append([InlineKeyboardButton("🔙 মূল মেনু", callback_data="u_home")])

    txt = (
        "🛍 *প্যানেল সিলেক্ট করুন*\n"
        "আপনি যে প্যানেলের কি কিনতে চান, নিচে থেকে সেই প্যানেল বেছে নিন:"
    )
    await safe_edit(query, txt, InlineKeyboardMarkup(rows))


async def send_panel_tiers(query, panel_id: int, is_admin=False):
    with get_conn() as conn:
        panel = conn.execute("SELECT * FROM panels WHERE id = ?", (panel_id,)).fetchone()
    if not panel:
        await safe_edit(
            query,
            "⚠️ প্যানেলটি পাওয়া যায়নি।",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 প্যানেল লিস্ট", callback_data="u_panels")]]),
        )
        return

    custom_on = get_setting("custom_key_enabled", "1") == "1"
    tiers = ["1d", "3d", "7d", "15d", "30d"]
    rows = []
    for t in tiers:
        price = get_panel_price(panel, t)
        if custom_on:
            btn_txt = f"✍️ {tier_bangla(t)} — {price:.0f} টাকা"
            cb = f"ckey_start:{panel_id}:{t}"
        else:
            with get_conn() as conn:
                stk = conn.execute(
                    "SELECT COUNT(*) AS c FROM keys_stock WHERE panel_id = ? AND tier = ? AND is_sold = 0",
                    (panel_id, t),
                ).fetchone()["c"]
            st_lbl = f" ({stk}টি)" if is_admin else ""
            btn_txt = f"🔑 {tier_bangla(t)} — {price:.0f} টাকা{st_lbl}"
            cb = f"buy_pkey:{panel_id}:{t}"
        rows.append([InlineKeyboardButton(btn_txt, callback_data=cb)])

    rows.append([InlineKeyboardButton("🔙 প্যানেল লিস্ট", callback_data="u_panels")])
    desc_txt = f"\n_{panel['description']}_" if panel["description"] else ""
    txt = f"🛡 *{panel['name']}*{desc_txt}\n\nনিচ থেকে মেয়াদ সিলেক্ট করুন:"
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

    mode_lbl = "কাস্টম নামের কি" if get_setting("custom_key_enabled", "1") == "1" else "স্টক কি"
    maint_lbl = "🔴 চালু" if is_maintenance() else "🟢 বন্ধ"
    txt = (
        "🛠 *অ্যাডমিন কন্ট্রোল প্যানেল*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• প্যানেল: *{pnl_count}টি* | ইউজার: *{u_count}* | ফাইল: *{f_count}*\n"
        f"• কি মোড: *{mode_lbl}* (প্রিফিক্স: `{get_setting('key_prefix', 'DOLPHIN')}`)\n"
        f"• কি: *{avail_keys}* বাকি / *{sold_keys}* বিক্রি | পেন্ডিং: *{pend_trx}*\n"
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
            build_welcome_text(user.id, user.first_name or "ইউজার"),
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
            await safe_edit(query, "🚧 বট এখন মেইনটেনেন্স মোডে আছে।")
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
                    [InlineKeyboardButton("💳 ব্যালেন্স যোগ করুন", callback_data="u_addbal")],
                    [InlineKeyboardButton("🔙 পেছনে", callback_data=f"open_panel:{panel_id}")],
                ]
            )
            await safe_edit(
                query,
                f"❌ *ব্যালেন্স কম!*\nপ্রয়োজন: *{price:.0f} টাকা* | আপনার আছে: *{bal:.0f} টাকা*।",
                kb,
            )
            return

        context.user_data["awaiting"] = f"custom_key_word:{panel_id}:{tier}"
        sample_key = build_final_custom_key(panel["name"], "ABDULLAH", tier)
        txt = (
            f"✍️ *কাস্টম কি — {panel['name']} ({tier_bangla(tier)})*\n"
            f"• মূল্য: *{price:.0f} টাকা*\n"
            f"আপনার নাম বা পছন্দের শব্দ লিখুন (৩–১৬ অক্ষর/নম্বর, যেমন: `ABDULLAH` → `{sample_key}`):"
        )
        await safe_edit(
            query,
            txt,
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 বাতিল", callback_data=f"open_panel:{panel_id}")]]),
        )
        return

    if data.startswith("buy_pkey:"):
        if is_maintenance() and not is_admin:
            await safe_edit(query, "🚧 বট এখন মেইনটেনেন্স মোডে আছে।")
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
                        [InlineKeyboardButton("💳 ব্যালেন্স যোগ করুন", callback_data="u_addbal")],
                        [InlineKeyboardButton("🔙 পেছনে", callback_data=f"open_panel:{panel_id}")],
                    ]
                )
                await safe_edit(
                    query,
                    f"❌ *ব্যালেন্স কম!*\nপ্রয়োজন: *{price:.0f} টাকা* | আপনার আছে: *{bal:.0f} টাকা*।",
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
                    "⚠️ এই মেয়াদের কি স্টকে নেই!",
                    InlineKeyboardMarkup([[InlineKeyboardButton("🔙 পেছনে", callback_data=f"open_panel:{panel_id}")]]),
                )
                return

            conn.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (price, user.id))
            conn.execute(
                "UPDATE keys_stock SET is_sold = 1, buyer_id = ?, sold_at = CURRENT_TIMESTAMP WHERE id = ?",
                (user.id, key_row["id"]),
            )
            conn.execute(
                "INSERT INTO orders (user_id, item_type, item_name, amount, delivered_data) VALUES (?, 'key', ?, ?, ?)",
                (user.id, f"{panel['name']} ({tier_bangla(tier)})", price, key_row["key_value"]),
            )
            conn.commit()

        await safe_edit(
            query,
            "✅ *কি ডেলিভারি হয়েছে!*\n"
            f"• প্যানেল: *{panel['name']}*\n"
            f"• মেয়াদ: *{tier_bangla(tier)}*\n"
            f"• কি: `{key_row['key_value']}`",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 মূল মেনু", callback_data="u_home")]]),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🛒 *{panel['name']}* ({tier_bangla(tier)}) কি বিক্রি হয়েছে `{user.id}` আইডিতে (`{key_row['key_value']}`)।",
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
        await safe_edit(query, "💳 *ব্যালেন্স যোগ করুন*\nপেমেন্ট মেথড সিলেক্ট করুন:", kb)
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
            orders = conn.execute("SELECT item_name, amount, delivered_data FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 6", (user.id,)).fetchall()
        bal = float(row["balance"]) if row else 0.0
        refs = int(row["ref_count"]) if row else 0
        lines = [
            "👤 *আমার একাউন্ট*",
            f"• আইডি: `{user.id}`",
            f"• ব্যালেন্স: *{bal:.0f} টাকা*",
            f"• রেফারেল: *{refs}*",
        ]
        if orders:
            lines.append("\n🧾 *কেনা কি ও অর্ডার:*")
            for o in orders:
                lines.append(f"  • {o['item_name']} — *{float(o['amount']):.0f} টাকা* → `{o['delivered_data']}`")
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
            panels = conn.execute("SELECT id, name FROM panels ORDER BY id ASC").fetchall()
        rows = [[InlineKeyboardButton("➕ নতুন প্যানেল তৈরি করুন", callback_data="adm_add_panel")]]
        for p in panels:
            rows.append([InlineKeyboardButton(f"🗑 ডিলিট: {p['name']}", callback_data=f"del_panel:{p['id']}")])
        rows.append([InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")])
        await safe_edit(query, "🛡 *প্যানেল ম্যানেজমেন্ট*\nনতুন প্যানেল তৈরি করুন বা ডিলিট করুন:", InlineKeyboardMarkup(rows))
        return

    if data == "adm_add_panel":
        context.user_data["awaiting"] = "adm_add_panel"
        txt = (
            "➕ *নতুন প্যানেল তৈরি করুন*\n"
            "ফরম্যাট: `প্যানেলের নাম | বিবরণ | ১দিন | ৩দিন | ৭দিন | ১৫দিন | ৩০দিন`\n\n"
            "উদাহরণ:\n`আলফা ভিআইপি প্যানেল | মেইন আইডি সেফ | 100 | 250 | 500 | 900 | 1500`"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("🔙 বাতিল", callback_data="adm_panels")]]))
        return

    if data.startswith("del_panel:"):
        pid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            conn.execute("DELETE FROM panels WHERE id = ?", (pid,))
            conn.execute("DELETE FROM keys_stock WHERE panel_id = ?", (pid,))
            conn.commit()
        await safe_edit(query, "✅ প্যানেল ডিলিট হয়েছে।", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 প্যানেল লিস্ট", callback_data="adm_panels")]]))
        return

    if data == "adm_prices":
        with get_conn() as conn:
            panels = conn.execute("SELECT id, name FROM panels ORDER BY id ASC").fetchall()
        rows = [[InlineKeyboardButton(f"💲 {p['name']}", callback_data=f"edit_p_prices:{p['id']}")] for p in panels]
        rows.append([InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")])
        await safe_edit(query, "💲 *কোন প্যানেলের প্রাইস বদলাতে চান?*", InlineKeyboardMarkup(rows))
        return

    if data.startswith("edit_p_prices:"):
        pid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            p = conn.execute("SELECT * FROM panels WHERE id = ?", (pid,)).fetchone()
        if not p:
            return
        context.user_data["awaiting"] = f"set_panel_prices:{pid}"
        txt = (
            f"💲 *{p['name']} — প্রাইস সেট করুন*\n"
            f"বর্তমান দাম: ১দিন `{p['price_1d']:.0f}` | ৩দিন `{p['price_3d']:.0f}` | ৭দিন `{p['price_7d']:.0f}` | ১৫দিন `{p['price_15d']:.0f}` | ৩০দিন `{p['price_30d']:.0f}`\n\n"
            "নতুন দাম স্পেস দিয়ে পাঠান (`১দিন ৩দিন ৭দিন ১৫দিন ৩০দিন`):\n"
            "`100 250 500 900 1500`"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup([[InlineKeyboardButton("🔙 বাতিল", callback_data="adm_prices")]]))
        return

    if data == "adm_addkeys":
        with get_conn() as conn:
            panels = conn.execute("SELECT id, name FROM panels ORDER BY id ASC").fetchall()
        rows = [[InlineKeyboardButton(f"➕ {p['name']}", callback_data=f"pick_key_panel:{p['id']}")] for p in panels]
        rows.append([InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")])
        await safe_edit(query, "➕ *কোন প্যানেলে কি যোগ করবেন?*", InlineKeyboardMarkup(rows))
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
                [InlineKeyboardButton("🔙 পেছনে", callback_data="adm_addkeys")],
            ]
        )
        await safe_edit(query, "মেয়াদ সিলেক্ট করুন:", kb)
        return

    if data.startswith("add_pkey:"):
        _, p_str, tier = data.split(":")
        context.user_data["awaiting"] = f"add_pkey_vals:{p_str}:{tier}"
        await safe_edit(
            query,
            f"*{tier_bangla(tier)}*-এর কি কোড পাঠান (প্রতি লাইনে একটি করে):",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 বাতিল", callback_data="adm_addkeys")]]),
        )
        return

    if data == "adm_stock_sum":
        with get_conn() as conn:
            panels = conn.execute("SELECT id, name FROM panels ORDER BY id ASC").fetchall()
            lines = ["🔑 *কি স্টক সারাংশ*"]
            for p in panels:
                parts = []
                for t in ["1d", "3d", "7d", "15d", "30d"]:
                    c = conn.execute(
                        "SELECT COUNT(*) AS c FROM keys_stock WHERE panel_id = ? AND tier = ? AND is_sold = 0",
                        (p["id"], t),
                    ).fetchone()["c"]
                    parts.append(f"{tier_bangla(t)}:{c}")
                lines.append(f"\n🛡 *{p['name']}*\n   " + " | ".join(parts))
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

    if data == "adm_orders":
        with get_conn() as conn:
            orders = conn.execute("SELECT user_id, item_name, amount, delivered_data FROM orders ORDER BY id DESC LIMIT 10").fetchall()
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel")]])
        lines = ["📦 *অর্ডার ও কি হিস্ট্রি*"]
        for o in orders:
            lines.append(f"• `{o['user_id']}` → *{o['item_name']}* (*{float(o['amount']):.0f} টাকা*) (`{o['delivered_data']}`)")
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
                    InlineKeyboardButton("বট নাম", callback_data="set_cfg:brand_name"),
                    InlineKeyboardButton("কি প্রিফিক্স", callback_data="set_cfg:key_prefix"),
                ],
                [
                    InlineKeyboardButton("রেফার বোনাস", callback_data="set_cfg:ref_bonus"),
                    InlineKeyboardButton("বিকাশ নম্বর", callback_data="set_cfg:bkash"),
                ],
                [
                    InlineKeyboardButton("নগদ নম্বর", callback_data="set_cfg:nagad"),
                    InlineKeyboardButton("সাপোর্ট লিংক", callback_data="set_cfg:support_link"),
                ],
                [
                    InlineKeyboardButton("ব্যানার নোট", callback_data="set_cfg:welcome_note"),
                    InlineKeyboardButton("🔙 অ্যাডমিন প্যানেল", callback_data="adm_panel"),
                ],
            ]
        )
        txt = (
            "⚙️ *সেটিংস*\n"
            f"• নাম: *{get_setting('brand_name', BRAND_NAME)}*\n"
            f"• কি প্রিফিক্স: `{get_setting('key_prefix', 'DOLPHIN')}`\n"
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
        _, p_str, tier = awaiting.split(":")
        panel_id = int(p_str)
        custom_word = sanitize_custom_text(text)
        if len(custom_word) < 3:
            await update.message.reply_text(
                "⚠️ অন্তত ৩টি অক্ষর বা নম্বর লিখুন (যেমন: `ABDULLAH` বা `VIP2026`)।",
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
                    f"❌ *ব্যালেন্স কম!*\nপ্রয়োজন: *{price:.0f} টাকা* | আপনার আছে: *{bal:.0f} টাকা*।",
                    parse_mode="Markdown",
                    reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
                )
                return

            generated_key = build_final_custom_key(panel["name"], custom_word, tier)
            dup = conn.execute("SELECT id FROM keys_stock WHERE key_value = ?", (generated_key,)).fetchone()
            if dup:
                await update.message.reply_text(
                    f"⚠️ `{generated_key}` কি-টি আগেই তৈরি হয়েছে! অন্য নাম বা শব্দ লিখুন।",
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
                (user.id, f"{panel['name']} ({tier_bangla(tier)})", price, generated_key),
            )
            conn.commit()

        context.user_data.pop("awaiting", None)
        await update.message.reply_text(
            "✅ *কাস্টম কি তৈরি ও ডেলিভারি সম্পন্ন!*\n"
            f"• প্যানেল: *{panel['name']}*\n"
            f"• মেয়াদ: *{tier_bangla(tier)}*\n"
            f"• পরিশোধ: *{price:.0f} টাকা*\n"
            f"• আপনার কি: `{generated_key}`",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(user.id == ADMIN_ID),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🔑 *কাস্টম কি বিক্রি হয়েছে*\n• ইউজার: `{user.id}`\n• প্যানেল: *{panel['name']}* ({tier_bangla(tier)})\n• কি: `{generated_key}`",
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if awaiting == "pay_trx":
        clean_trx = text.upper()
        if not validate_trx_id(clean_trx):
            await update.message.reply_text(
                "🚫 *ভুল TrxID!*\n৮ থেকে ১৫ অক্ষরের মধ্যে অক্ষর ও নম্বর মিলিয়ে সঠিক TrxID দিন (যেমন: `8A7B9C2D1E`)।",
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
            conn.execute(
                "INSERT INTO transactions (user_id, method, amount, trx_id, status) VALUES (?, ?, 0.0, ?, 'pending')",
                (user.id, method, clean_trx),
            )
            conn.commit()

        for k in ("awaiting", "pay_method"):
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

    if awaiting == "adm_add_panel":
        parts = [p.strip() for p in text.split("|")]
        if len(parts) < 2 or not parts[0]:
            await update.message.reply_text("⚠️ ফরম্যাট: `প্যানেলের নাম | বিবরণ | ১দিন | ৩দিন | ৭দিন | ১৫দিন | ৩০দিন`", reply_markup=admin_panel_menu(), parse_mode="Markdown")
            return
        name = parts[0]
        desc = parts[1] if len(parts) > 1 else ""
        prices = [100.0, 250.0, 500.0, 900.0, 1500.0]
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
        await update.message.reply_text(f"✅ *{name}* প্যানেল তৈরি হয়েছে!", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        return

    if awaiting.startswith("set_panel_prices:"):
        pid = int(awaiting.split(":", 1)[1])
        vals = text.split()
        if len(vals) != 5:
            await update.message.reply_text("⚠️ ৫টি দাম স্পেস দিয়ে লিখুন (যেমন: `100 250 500 900 1500`)।", reply_markup=admin_panel_menu(), parse_mode="Markdown")
            return
        try:
            p1, p3, p7, p15, p30 = [float(x) for x in vals]
        except ValueError:
            await update.message.reply_text("⚠️ সব দাম সংখ্যায় লিখুন।", reply_markup=admin_panel_menu())
            return
        with get_conn() as conn:
            conn.execute(
                "UPDATE panels SET price_1d=?, price_3d=?, price_7d=?, price_15d=?, price_30d=? WHERE id=?",
                (p1, p3, p7, p15, p30, pid),
            )
            conn.commit()
        await update.message.reply_text("✅ প্যানেলের প্রাইস আপডেট হয়েছে!", reply_markup=admin_panel_menu(), parse_mode="Markdown")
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
        await update.message.reply_text(f"✅ *{tier_bangla(tier)}*-তে *{added}*টি কি যোগ হয়েছে।", reply_markup=admin_panel_menu(), parse_mode="Markdown")
        return

    if awaiting == "adm_add_file":
        parts = [p.strip() for p in text.split("|")]
        if len(parts) < 4 or not parts[0] or not parts[3]:
            await update.message.reply_text("⚠️ ফরম্যাট: `নাম | সেক্টর | ভার্সন/সাইজ | https://লিংক`", reply_markup=admin_panel_menu(), parse_mode="Markdown")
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
