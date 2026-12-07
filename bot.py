import logging
import os
import re
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ==========================================
# CONFIGURATION
# ==========================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "9167807615:AAGoRUi1E_oPTb7gEf5SKbqsogwuYn7bZfo")
ADMIN_ID = int(os.getenv("ADMIN_ID", "7267150215"))
BRAND_NAME = "LOW PRICE DOLPHIN"
DB_NAME = "dolphin_full.db"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# ==========================================
# KEEP-ALIVE SERVER FOR RENDER FREE WEB SERVICE
# ==========================================
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Dolphin Full Control Bot is alive!")

    def log_message(self, format, *args):
        return


def start_keep_alive_server():
    port = int(os.getenv("PORT", "10000"))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    logger.info("Keep-alive server running on port %s", port)


# ==========================================
# DATABASE SETUP & HELPERS
# ==========================================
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
            CREATE TABLE IF NOT EXISTS keys_stock (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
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
            CREATE TABLE IF NOT EXISTS files_vault (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                file_link TEXT NOT NULL,
                description TEXT DEFAULT ''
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
        }
        for k, v in defaults.items():
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, v),
            )

        conn.commit()


def get_setting(key, default=""):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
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
            ref_user = cur.execute(
                "SELECT user_id FROM users WHERE user_id = ?", (ref_id,)
            ).fetchone()
            if ref_user:
                valid_ref = ref_id

        cur.execute(
            "INSERT INTO users (user_id, username, first_name, ref_by) VALUES (?, ?, ?, ?)",
            (user.id, user.username or "", user.first_name or "", valid_ref),
        )

        ref_enabled = get_setting("ref_enabled", "1") == "1"
        bonus_val = float(get_setting("ref_bonus", "10") or "0")
        if valid_ref and ref_enabled and bonus_val > 0:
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
                    f"🎉 *New Referral Bonus!*\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"👤 User `{user.id}` joined via your referral link.\n"
                    f"💰 Added: *{bonus_added:.0f} BDT*"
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
                    f"✨ *New User Joined*\n"
                    f"• Name: {user.first_name or 'N/A'}\n"
                    f"• Username: @{user.username if user.username else 'none'}\n"
                    f"• ID: `{user.id}`\n"
                    f"• Total Users: *{total_users}*"
                ),
                parse_mode="Markdown",
            )
        except Exception:
            pass


def get_stock_count(tier):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM keys_stock WHERE tier = ? AND is_sold = 0",
            (tier,),
        ).fetchone()
        return row["c"] if row else 0


# ==========================================
# MENUS & SAFE EDIT HELPER
# ==========================================
def user_menu(is_admin=False):
    rows = [
        [
            InlineKeyboardButton("🔑 Buy Keys", callback_data="u_buy"),
            InlineKeyboardButton("📂 File Vault", callback_data="u_files"),
        ],
        [
            InlineKeyboardButton("💳 Add Balance", callback_data="u_addbal"),
            InlineKeyboardButton("👤 My Account", callback_data="u_acc"),
        ],
        [
            InlineKeyboardButton("🎁 Referral Link", callback_data="u_ref"),
            InlineKeyboardButton("📞 Support", callback_data="u_support"),
        ],
    ]
    if is_admin:
        rows.append(
            [InlineKeyboardButton("⚙️ Full Admin Control", callback_data="adm_panel")]
        )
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
        stock = get_stock_count(code)
        status = f"Stock: {stock}" if stock > 0 else "Out of Stock"
        rows.append(
            [
                InlineKeyboardButton(
                    f"{label} — {price} BDT ({status})",
                    callback_data=f"buy_tier:{code}",
                )
            ]
        )
    rows.append([InlineKeyboardButton("🔙 Back to Menu", callback_data="u_home")])
    return InlineKeyboardMarkup(rows)


def admin_panel_menu():
    ref_state = "🟢 ON" if get_setting("ref_enabled", "1") == "1" else "🔴 OFF"
    pay_state = "⚡ AUTO" if get_setting("auto_approve", "0") == "1" else "🛡 MANUAL"
    rows = [
        [
            InlineKeyboardButton("➕ Add Keys", callback_data="adm_addkeys"),
            InlineKeyboardButton("🧾 Pending Trx", callback_data="adm_pending"),
        ],
        [
            InlineKeyboardButton("📜 Key Buyers List", callback_data="adm_buyers"),
            InlineKeyboardButton("👥 Joined Users", callback_data="adm_users"),
        ],
        [
            InlineKeyboardButton(f"🎁 Ref: {ref_state}", callback_data="adm_tog_ref"),
            InlineKeyboardButton(f"💳 Pay: {pay_state}", callback_data="adm_tog_pay"),
        ],
        [
            InlineKeyboardButton("💵 Add User Balance", callback_data="adm_addbal"),
            InlineKeyboardButton("📁 Add File Guide", callback_data="adm_addfile_guide"),
        ],
        [
            InlineKeyboardButton("🗑 Delete File", callback_data="adm_delfile"),
            InlineKeyboardButton("⚙️ Prices & Numbers", callback_data="adm_settings"),
        ],
        [
            InlineKeyboardButton("📣 Broadcast", callback_data="adm_bcast"),
            InlineKeyboardButton("🔙 Back to Bot Menu", callback_data="u_home"),
        ],
    ]
    return InlineKeyboardMarkup(rows)


async def safe_edit(query, text, markup=None):
    try:
        await query.edit_message_text(
            text=text,
            reply_markup=markup,
            parse_mode="Markdown",
            disable_web_page_preview=True,
        )
    except Exception:
        try:
            await query.message.reply_text(
                text=text,
                reply_markup=markup,
                parse_mode="Markdown",
                disable_web_page_preview=True,
            )
        except Exception:
            pass


# ==========================================
# COMMANDS
# ==========================================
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

    await register_user(user, context, ref_id)

    txt = (
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🌊 *{BRAND_NAME}* 🌊\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👋 Welcome, *{user.first_name or 'User'}*!\n"
        f"🆔 Your ID: `{user.id}`\n\n"
        "Select an option from the menu below:"
    )
    await update.message.reply_text(
        txt,
        reply_markup=user_menu(user.id == ADMIN_ID),
        parse_mode="Markdown",
    )


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    if user.id != ADMIN_ID:
        await update.message.reply_text("❌ Admin access only.")
        return

    context.user_data.clear()
    with get_conn() as conn:
        u_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        avail_keys = conn.execute(
            "SELECT COUNT(*) AS c FROM keys_stock WHERE is_sold = 0"
        ).fetchone()["c"]
        sold_keys = conn.execute(
            "SELECT COUNT(*) AS c FROM keys_stock WHERE is_sold = 1"
        ).fetchone()["c"]
        pend_trx = conn.execute(
            "SELECT COUNT(*) AS c FROM transactions WHERE status = 'pending'"
        ).fetchone()["c"]

    txt = (
        "🛠 *ADMIN CONTROL PANEL*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• Total Users: *{u_count}*\n"
        f"• Available Keys: *{avail_keys}*\n"
        f"• Sold Keys: *{sold_keys}*\n"
        f"• Pending Trx: *{pend_trx}*\n"
        f"• Ref Bonus: *{get_setting('ref_bonus', '10')} BDT*"
    )
    await update.message.reply_text(
        txt, reply_markup=admin_panel_menu(), parse_mode="Markdown"
    )


async def addfile_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message or user.id != ADMIN_ID:
        return

    raw = update.message.text.replace("/addfile", "", 1).strip()
    parts = [p.strip() for p in raw.split("|")]
    if len(parts) < 2 or not parts[0] or not parts[1]:
        await update.message.reply_text(
            "⚠️ Format:\n`/addfile File Title | https://example.com/file | Optional note`",
            parse_mode="Markdown",
        )
        return

    title = parts[0]
    link = parts[1]
    desc = parts[2] if len(parts) > 2 else ""

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO files_vault (title, file_link, description) VALUES (?, ?, ?)",
            (title, link, desc),
        )
        conn.commit()

    await update.message.reply_text(
        f"✅ File added to vault:\n• *Title:* {title}\n• *Link:* {link}",
        parse_mode="Markdown",
        disable_web_page_preview=True,
        )
    # ==========================================
# CALLBACK HANDLER
# ==========================================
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
        txt = (
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🌊 *{BRAND_NAME}* 🌊\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"👋 Welcome, *{user.first_name or 'User'}*!\n"
            f"🆔 Your ID: `{user.id}`\n\n"
            "Select an option below:"
        )
        await safe_edit(query, txt, user_menu(is_admin))
        return

    if data == "u_buy":
        await safe_edit(
            query,
            "🔑 *Select Key Package*\n━━━━━━━━━━━━━━━━━━━━\nChoose your preferred duration:",
            buy_tier_menu(),
        )
        return

    if data.startswith("buy_tier:"):
        tier = data.split(":", 1)[1]
        price = float(get_setting(f"price_{tier}", "0"))

        with get_conn() as conn:
            u_row = conn.execute(
                "SELECT balance FROM users WHERE user_id = ?", (user.id,)
            ).fetchone()
            bal = float(u_row["balance"]) if u_row else 0.0

            if bal < price:
                back = InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("💳 Add Balance", callback_data="u_addbal")],
                        [InlineKeyboardButton("🔙 Back", callback_data="u_buy")],
                    ]
                )
                await safe_edit(
                    query,
                    f"❌ *Insufficient Balance!*\n\n"
                    f"• Required: *{price:.0f} BDT*\n"
                    f"• Your Balance: *{bal:.0f} BDT*",
                    back,
                )
                return

            key_row = conn.execute(
                "SELECT id, key_value FROM keys_stock WHERE tier = ? AND is_sold = 0 ORDER BY id ASC LIMIT 1",
                (tier,),
            ).fetchone()

            if not key_row:
                back = InlineKeyboardMarkup(
                    [[InlineKeyboardButton("🔙 Back", callback_data="u_buy")]]
                )
                await safe_edit(
                    query,
                    "⚠️ *Out of Stock!*\n\nKeys for this package are currently sold out.",
                    back,
                )
                return

            conn.execute(
                "UPDATE users SET balance = balance - ? WHERE user_id = ?",
                (price, user.id),
            )
            conn.execute(
                "UPDATE keys_stock SET is_sold = 1, buyer_id = ?, sold_at = CURRENT_TIMESTAMP WHERE id = ?",
                (user.id, key_row["id"]),
            )
            conn.commit()

        back = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")]]
        )
        await safe_edit(
            query,
            f"✅ *Purchase Successful!*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"• Package: *{tier.upper()}*\n"
            f"• Paid: *{price:.0f} BDT*\n"
            f"• Key: `{key_row['key_value']}`",
            back,
        )

        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"🛒 *Key Sold!*\n"
                    f"• Buyer ID: `{user.id}` (@{user.username or 'none'})\n"
                    f"• Tier: *{tier.upper()}*\n"
                    f"• Amount: *{price:.0f} BDT*\n"
                    f"• Key: `{key_row['key_value']}`"
                ),
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if data == "u_files":
        with get_conn() as conn:
            files = conn.execute(
                "SELECT id, title, file_link, description FROM files_vault ORDER BY id DESC"
            ).fetchall()

        back = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")]]
        )
        if not files:
            await safe_edit(query, "📂 *File Vault*\n\nNo files available right now.", back)
            return

        lines = ["📂 *File Vault*\n━━━━━━━━━━━━━━━━━━━━"]
        for f in files:
            line = f"• *#{f['id']} {f['title']}*: [Download]({f['file_link']})"
            if f["description"]:
                line += f"\n  _{f['description']}_"
            lines.append(line)

        await safe_edit(query, "\n".join(lines), back)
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
        await safe_edit(
            query,
            "💳 *Add Balance*\n━━━━━━━━━━━━━━━━━━━━\nSelect your payment method:",
            kb,
        )
        return

    if data.startswith("pay_method:"):
        method = data.split(":", 1)[1]
        num = get_setting("bkash", "N/A") if method == "bKash" else get_setting("nagad", "N/A")
        context.user_data["awaiting"] = "pay_amount"
        context.user_data["pay_method"] = method
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Cancel", callback_data="u_addbal")]]
        )
        await safe_edit(
            query,
            f"📲 *{method} Send Money*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"• Number: `{num}`\n\n"
            f"✍️ Send the *amount (BDT)* you sent (e.g. `100`):",
            kb,
        )
        return

    if data == "u_acc":
        with get_conn() as conn:
            row = conn.execute(
                "SELECT balance, ref_count FROM users WHERE user_id = ?", (user.id,)
            ).fetchone()
            sold_count = conn.execute(
                "SELECT COUNT(*) AS c FROM keys_stock WHERE buyer_id = ?", (user.id,)
            ).fetchone()["c"]

        bal = float(row["balance"]) if row else 0.0
        refs = int(row["ref_count"]) if row else 0
        back = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")]]
        )
        txt = (
            "👤 *My Account*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"• User ID: `{user.id}`\n"
            f"• Balance: *{bal:.0f} BDT*\n"
            f"• Referrals: *{refs}*\n"
            f"• Purchased Keys: *{sold_count}*"
        )
        await safe_edit(query, txt, back)
        return

    if data == "u_ref":
        bot_username = context.bot.username or "Bot"
        ref_link = f"https://t.me/{bot_username}?start=ref_{user.id}"
        enabled = get_setting("ref_enabled", "1") == "1"
        bonus = get_setting("ref_bonus", "10")
        status_txt = f"🟢 Active (*{bonus} BDT* / referral)" if enabled else "🔴 Disabled by Admin"
        back = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")]]
        )
        txt = (
            "🎁 *Referral Program*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"• Status: {status_txt}\n\n"
            f"🔗 Share your invite link:\n`{ref_link}`"
        )
        await safe_edit(query, txt, back)
        return

    if data == "u_support":
        sup = get_setting("support_link", "https://t.me/itzabdullah_82")
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("💬 Contact Support", url=sup)],
                [InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")],
            ]
        )
        await safe_edit(query, "📞 *Support*\n\nClick below to reach support:", kb)
        return

    # ---------------- ADMIN ACTIONS ----------------
    if not is_admin:
        await safe_edit(query, "❌ Unauthorized.")
        return

    if data == "adm_panel":
        context.user_data.clear()
        await admin_cmd(update, context)
        return

    if data == "adm_tog_ref":
        cur_val = get_setting("ref_enabled", "1")
        set_setting("ref_enabled", "0" if cur_val == "1" else "1")
        await admin_cmd(update, context)
        return

    if data == "adm_tog_pay":
        cur_val = get_setting("auto_approve", "0")
        set_setting("auto_approve", "1" if cur_val == "0" else "0")
        await admin_cmd(update, context)
        return

    if data == "adm_pending":
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT id, user_id, method, amount, trx_id FROM transactions WHERE status = 'pending' ORDER BY id ASC LIMIT 5"
            ).fetchall()

        if not rows:
            kb = InlineKeyboardMarkup(
                [[InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")]]
            )
            await safe_edit(query, "✅ No pending transactions right now.", kb)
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
            await query.message.reply_text(
                text=(
                    f"🧾 *Pending Transaction #{r['id']}*\n"
                    f"• User ID: `{r['user_id']}`\n"
                    f"• Method: *{r['method']}*\n"
                    f"• Amount: *{float(r['amount']):.0f} BDT*\n"
                    f"• TrxID: `{r['trx_id']}`"
                ),
                parse_mode="Markdown",
                reply_markup=kb,
            )
        return

    if data.startswith("trx_ok:") or data.startswith("trx_no:"):
        approved = data.startswith("trx_ok:")
        trx_row_id = int(data.split(":", 1)[1])

        with get_conn() as conn:
            row = conn.execute(
                "SELECT user_id, amount, trx_id, status FROM transactions WHERE id = ?",
                (trx_row_id,),
            ).fetchone()

            if not row or row["status"] != "pending":
                await safe_edit(query, "⚠️ Transaction already processed.")
                return

            target_uid = row["user_id"]
            amt = float(row["amount"])
            trx_code = row["trx_id"]

            if approved:
                conn.execute(
                    "UPDATE transactions SET status = 'approved' WHERE id = ?",
                    (trx_row_id,),
                )
                conn.execute(
                    "UPDATE users SET balance = balance + ? WHERE user_id = ?",
                    (amt, target_uid),
                )
                conn.commit()
                await safe_edit(
                    query,
                    f"✅ Approved `{trx_code}` (+{amt:.0f} BDT to `{target_uid}`).",
                )
                try:
                    await context.bot.send_message(
                        chat_id=target_uid,
                        text=(
                            f"✅ *Payment Verified & Added!*\n"
                            f"• Amount: *+{amt:.0f} BDT*\n"
                            f"• TrxID: `{trx_code}`"
                        ),
                        parse_mode="Markdown",
                    )
                except Exception:
                    pass
            else:
                conn.execute(
                    "UPDATE transactions SET status = 'rejected' WHERE id = ?",
                    (trx_row_id,),
                )
                conn.commit()
                await safe_edit(
                    query,
                    f"❌ Rejected & Blocked `{trx_code}` (No balance or key issued).",
                )
                try:
                    await context.bot.send_message(
                        chat_id=target_uid,
                        text=(
                            f"❌ *Invalid Transaction Rejected!*\n"
                            f"TrxID `{trx_code}` was rejected. No balance or key was given."
                        ),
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
                [InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")],
            ]
        )
        await safe_edit(query, "➕ *Add Keys*\n\nSelect package tier:", kb)
        return

    if data.startswith("set_key_tier:"):
        tier = data.split(":", 1)[1]
        context.user_data["awaiting"] = f"add_keys:{tier}"
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Cancel", callback_data="adm_addkeys")]]
        )
        await safe_edit(
            query,
            f"Send keys for *{tier.upper()}* (one key per line):",
            kb,
        )
        return

    if data == "adm_buyers":
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT tier, key_value, buyer_id, sold_at FROM keys_stock WHERE is_sold = 1 ORDER BY id DESC LIMIT 15"
            ).fetchall()

        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")]]
        )
        if not rows:
            await safe_edit(query, "📜 *Key Buyers List*\n\nNo keys sold yet.", kb)
            return

        lines = ["📜 *Recent Key Buyers*\n"]
        for r in rows:
            lines.append(
                f"• `{r['key_value']}` | *{r['tier']}* | User `{r['buyer_id']}`"
            )
        await safe_edit(query, "\n".join(lines), kb)
        return

    if data == "adm_users":
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT user_id, first_name, balance FROM users ORDER BY joined_at DESC LIMIT 15"
            ).fetchall()

        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")]]
        )
        if not rows:
            await safe_edit(query, "👥 *Joined Users*\n\nNo users yet.", kb)
            return

        lines = ["👥 *Recent Joined Users*\n"]
        for r in rows:
            lines.append(
                f"• `{r['user_id']}` — {r['first_name'] or 'User'} (*{float(r['balance']):.0f} BDT*)"
            )
        await safe_edit(query, "\n".join(lines), kb)
        return

    if data == "adm_addfile_guide":
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")]]
        )
        await safe_edit(
            query,
            "📁 *Add File to Vault*\n\nSend command:\n"
            "`/addfile Title | https://link.com/file | Short note`",
            kb,
        )
        return

    if data == "adm_delfile":
        with get_conn() as conn:
            files = conn.execute(
                "SELECT id, title FROM files_vault ORDER BY id DESC LIMIT 15"
            ).fetchall()

        rows = []
        for f in files:
            rows.append(
                [
                    InlineKeyboardButton(
                        f"🗑 #{f['id']} {f['title']}",
                        callback_data=f"del_file_id:{f['id']}",
                    )
                ]
            )
        rows.append([InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")])
        await safe_edit(
            query, "🗑 *Delete File*\n\nTap a file to remove:", InlineKeyboardMarkup(rows)
        )
        return

    if data.startswith("del_file_id:"):
        fid = int(data.split(":", 1)[1])
        with get_conn() as conn:
            conn.execute("DELETE FROM files_vault WHERE id = ?", (fid,))
            conn.commit()
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")]]
        )
        await safe_edit(query, f"✅ Deleted file `#{fid}`.", kb)
        return

    if data == "adm_addbal":
        context.user_data["awaiting"] = "add_balance"
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Cancel", callback_data="adm_panel")]]
        )
        await safe_edit(
            query,
            "💵 *Add / Deduct User Balance*\n\nSend in format:\n`USER_ID AMOUNT`\nExample: `123456789 200` or `123456789 -50`",
            kb,
        )
        return

    if data == "adm_settings":
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("1d Price", callback_data="set_cfg:price_1d"),
                    InlineKeyboardButton("3d Price", callback_data="set_cfg:price_3d"),
                    InlineKeyboardButton("7d Price", callback_data="set_cfg:price_7d"),
                ],
                [
                    InlineKeyboardButton("15d Price", callback_data="set_cfg:price_15d"),
                    InlineKeyboardButton("30d Price", callback_data="set_cfg:price_30d"),
                    InlineKeyboardButton("Ref Bonus", callback_data="set_cfg:ref_bonus"),
                ],
                [
                    InlineKeyboardButton("bKash", callback_data="set_cfg:bkash"),
                    InlineKeyboardButton("Nagad", callback_data="set_cfg:nagad"),
                ],
                [InlineKeyboardButton("🔙 Admin Panel", callback_data="adm_panel")],
            ]
        )
        txt = (
            "⚙️ *Current Settings*\n\n"
            f"• 1d / 3d / 7d: *{get_setting('price_1d')}* / *{get_setting('price_3d')}* / *{get_setting('price_7d')}* BDT\n"
            f"• 15d / 30d: *{get_setting('price_15d')}* / *{get_setting('price_30d')}* BDT\n"
            f"• Ref Bonus: *{get_setting('ref_bonus')}* BDT\n"
            f"• bKash: `{get_setting('bkash')}`\n"
            f"• Nagad: `{get_setting('nagad')}`"
        )
        await safe_edit(query, txt, kb)
        return

    if data.startswith("set_cfg:"):
        cfg_key = data.split(":", 1)[1]
        context.user_data["awaiting"] = f"cfg:{cfg_key}"
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Cancel", callback_data="adm_settings")]]
        )
        await safe_edit(
            query,
            f"Send new value for *{cfg_key}* (current: `{get_setting(cfg_key)}`):",
            kb,
        )
        return

    if data == "adm_bcast":
        context.user_data["awaiting"] = "broadcast"
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Cancel", callback_data="adm_panel")]]
        )
        await safe_edit(
            query,
            "📣 *Broadcast*\n\nSend the message to broadcast to all users:",
            kb,
        )
        return


# ==========================================
# TEXT INPUT HANDLER FOR USER & ADMIN FLOWS
# ==========================================
async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return

    awaiting = context.user_data.get("awaiting")
    if not awaiting:
        return

    text = (update.message.text or "").strip()

    if awaiting == "pay_amount":
        try:
            amt = float(text)
            if amt <= 0:
                raise ValueError
        except ValueError:
           if awaiting == "pay_amount":
        try:
            amt = float(text)
            if amt <= 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text(
                "⚠️ Enter a valid positive amount (e.g. `100`).",
                parse_mode="Markdown",
            )
            return

        context.user_data["pay_amount"] = amt
        context.user_data["awaiting"] = "pay_trx"
        await update.message.reply_text(
            "🔖 Now send your *Transaction ID (TrxID)* (6–20 letters/numbers):",
            parse_mode="Markdown",
        )
        return

    if awaiting == "pay_trx":
        clean_trx = text.upper()
        if not validate_trx_id(clean_trx):
            await update.message.reply_text(
                "🚫 *Invalid TrxID!* Wrong/fake TrxID is blocked. Enter a valid 6–20 character TrxID:",
                parse_mode="Markdown",
            )
            return

        with get_conn() as conn:
            dup = conn.execute(
                "SELECT status FROM transactions WHERE trx_id = ?", (clean_trx,)
            ).fetchone()
            if dup:
                await update.message.reply_text(
                    f"🚫 *Duplicate / Blocked TrxID!* `{clean_trx}` (`{dup['status']}`) cannot be reused.",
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
                conn.execute(
                    "UPDATE users SET balance = balance + ? WHERE user_id = ?",
                    (amt, user.id),
                )
            conn.commit()

        context.user_data.pop("awaiting", None)
        context.user_data.pop("pay_amount", None)
        context.user_data.pop("pay_method", None)

        if auto_ok:
            await update.message.reply_text(
                f"✅ *Balance Added!* +{amt:.0f} BDT for TrxID `{clean_trx}`.",
                parse_mode="Markdown",
                reply_markup=user_menu(user.id == ADMIN_ID),
            )
        else:
            await update.message.reply_text(
                f"⏳ *Submitted for Verification!*\n"
                f"TrxID `{clean_trx}` (`{amt:.0f} BDT`) is pending admin check. Wrong transactions will be rejected without key.",
                parse_mode="Markdown",
                reply_markup=user_menu(user.id == ADMIN_ID),
            )
            try:
                await context.bot.send_message(
                    chat_id=ADMIN_ID,
                    text=(
                        f"🔔 *New Payment Request*\n"
                        f"• User: `{user.id}` (@{user.username or 'none'})\n"
                        f"• Method: *{method}* | *{amt:.0f} BDT*\n"
                        f"• TrxID: `{clean_trx}`\n\n"
                        f"Open `/admin` -> *Pending Trx* to Approve or Reject."
                    ),
                    parse_mode="Markdown",
                )
            except Exception:
                pass
        return

    if user.id != ADMIN_ID:
        return

    context.user_data.pop("awaiting", None)

    if awaiting.startswith("add_keys:"):
        tier = awaiting.split(":", 1)[1]
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        added = 0
        with get_conn() as conn:
            for k in lines:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO keys_stock (tier, key_value) VALUES (?, ?)",
                    (tier, k),
                )
                if cur.rowcount > 0:
                    added += 1
            conn.commit()
        await update.message.reply_text(
            f"✅ Added *{added}* new key(s) to *{tier.upper()}*.",
            reply_markup=admin_panel_menu(),
            parse_mode="Markdown",
        )
        return

    if awaiting == "add_balance":
        parts = text.split()
        if len(parts) != 2:
            await update.message.reply_text(
                "⚠️ Invalid format. Use: `USER_ID AMOUNT`",
                reply_markup=admin_panel_menu(),
                parse_mode="Markdown",
            )
            return
        try:
            uid = int(parts[0])
            amt = float(parts[1])
        except ValueError:
            await update.message.reply_text(
                "⚠️ Invalid numbers.",
                reply_markup=admin_panel_menu(),
            )
            return

        with get_conn() as conn:
            cur = conn.execute(
                "UPDATE users SET balance = balance + ? WHERE user_id = ?",
                (amt, uid),
            )
            conn.commit()

        if cur.rowcount == 0:
            await update.message.reply_text(
                f"⚠️ User `{uid}` not found.",
                reply_markup=admin_panel_menu(),
                parse_mode="Markdown",
            )
            return

        await update.message.reply_text(
            f"✅ Updated balance of user `{uid}` by *{amt:.0f} BDT*.",
            reply_markup=admin_panel_menu(),
            parse_mode="Markdown",
        )
        try:
            await context.bot.send_message(
                chat_id=uid,
                text=f"💳 *{amt:.0f} BDT* has been updated on your balance!",
                parse_mode="Markdown",
            )
        except Exception:
            pass
        return

    if awaiting.startswith("cfg:"):
        cfg_key = awaiting.split(":", 1)[1]
        set_setting(cfg_key, text)
        await update.message.reply_text(
            f"✅ Updated *{cfg_key}* to `{text}`.",
            reply_markup=admin_panel_menu(),
            parse_mode="Markdown",
        )
        return

    if awaiting == "broadcast":
        with get_conn() as conn:
            users = conn.execute("SELECT user_id FROM users").fetchall()

        sent = 0
        for row in users:
            try:
                await context.bot.send_message(
                    chat_id=row["user_id"],
                    text=text,
                    parse_mode="Markdown",
                )
                sent += 1
            except Exception:
                pass

        await update.message.reply_text(
            f"📣 Broadcast sent to *{sent}* / *{len(users)}* user(s).",
            reply_markup=admin_panel_menu(),
            parse_mode="Markdown",
        )


# ==========================================
# MAIN ENTRYPOINT
# ==========================================
def main():
    init_db()
    start_keep_alive_server()

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("addfile", addfile_cmd))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))

    logger.info("Dolphin Full Control Bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
        
