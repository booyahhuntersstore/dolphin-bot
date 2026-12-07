import logging
import os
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
BRAND_NAME = "DOLPHIN FULL CONTROL"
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
            "ref_bonus": "10",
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


async def register_user(user, context: ContextTypes.DEFAULT_TYPE, ref_id=None):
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

        valid_ref = None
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

        bonus = float(get_setting("ref_bonus", "10"))
        if valid_ref:
            cur.execute(
                "UPDATE users SET ref_count = ref_count + 1, balance = balance + ? WHERE user_id = ?",
                (bonus, valid_ref),
            )

        conn.commit()

    if valid_ref:
        bonus = get_setting("ref_bonus", "10")
        try:
            await context.bot.send_message(
                chat_id=valid_ref,
                text=(
                    f"🎉 *New Referral Bonus!*\n"
                    f"User `{user.id}` joined using your referral link.\n"
                    f"💰 Added: *{bonus} BDT*"
                ),
                parse_mode="Markdown",
            )
        except Exception:
            pass

    try:
        total_users = get_conn().execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                f"👤 *New User Joined*\n"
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
        ("1d", "1 Day"),
        ("3d", "3 Days"),
        ("7d", "7 Days"),
        ("15d", "15 Days"),
        ("30d", "30 Days"),
    ]
    rows = []
    for code, label in tiers:
        price = get_setting(f"price_{code}", "0")
        stock = get_stock_count(code)
        status = f"Stock: {stock}" if stock > 0 else "Out of Stock"
        rows.append(
            [
                InlineKeyboardButton(
                    f"🎟 {label} — {price} BDT ({status})",
                    callback_data=f"buy_tier:{code}",
                )
            ]
        )
    rows.append([InlineKeyboardButton("🔙 Back to Menu", callback_data="u_home")])
    return InlineKeyboardMarkup(rows)


def admin_panel_menu():
    rows = [
        [
            InlineKeyboardButton("➕ Add Keys", callback_data="adm_addkeys"),
            InlineKeyboardButton("📜 Key Buyers List", callback_data="adm_buyers"),
        ],
        [
            InlineKeyboardButton("👥 Joined Users", callback_data="adm_users"),
            InlineKeyboardButton("📁 Add File Guide", callback_data="adm_addfile_guide"),
        ],
        [
            InlineKeyboardButton("🗑 Delete File", callback_data="adm_delfile"),
            InlineKeyboardButton("💵 Add User Balance", callback_data="adm_addbal"),
        ],
        [
            InlineKeyboardButton("⚙️ Prices & Numbers", callback_data="adm_settings"),
            InlineKeyboardButton("📣 Broadcast", callback_data="adm_bcast"),
        ],
        [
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
        f"⚡ *{BRAND_NAME}* ⚡\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👋 Welcome, *{user.first_name or 'User'}*!\n"
        f"🆔 Your ID: `{user.id}`\n\n"
        "Choose an option from the menu below:"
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
        f_count = conn.execute("SELECT COUNT(*) AS c FROM files_vault").fetchone()["c"]

    txt = (
        "🛠 *ADMIN CONTROL PANEL*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• Total Users: *{u_count}*\n"
        f"• Available Keys: *{avail_keys}*\n"
        f"• Sold Keys: *{sold_keys}*\n"
        f"• Vault Files: *{f_count}*"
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
            f"⚡ *{BRAND_NAME}* ⚡\n"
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
            "🔑 *Select Key Package*\n\nChoose your preferred duration:",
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
            f"✅ *Purchase Successful!*\n\n"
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

        lines = ["📂 *File Vault*\n"]
        for f in files:
            line = f"• *#{f['id']} {f['title']}*: [Download]({f['file_link']})"
            if f["description"]:
                line += f"\n  _{f['description']}_"
            lines.append(line)

        await safe_edit(query, "\n".join(lines), back)
        return

    if data == "u_addbal":
        bkash = get_setting("bkash", "N/A")
        nagad = get_setting("nagad", "N/A")
        sup = get_setting("support_link", "https://t.me/itzabdullah_82")
        back = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("📞 Send TrxID to Support", url=sup)],
                [InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")],
            ]
        )
        txt = (
            "💳 *Add Balance*\n\n"
            f"• bKash (Send Money): `{bkash}`\n"
            f"• Nagad (Send Money): `{nagad}`\n\n"
            f"After sending payment, share your TrxID and User ID `{user.id}` with support."
        )
        await safe_edit(query, txt, back)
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
            "👤 *My Account*\n\n"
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
        bonus = get_setting("ref_bonus", "10")
        back = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Main Menu", callback_data="u_home")]]
        )
        txt = (
            "🎁 *Referral Program*\n\n"
            f"Earn *{bonus} BDT* for every valid new user who joins with your link!\n\n"
            f"`{ref_link}`"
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
            "💵 *Add User Balance*\n\nSend in format:\n`USER_ID AMOUNT`\nExample: `123456789 200`",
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
# TEXT INPUT HANDLER FOR ADMIN FLOWS
# ==========================================
async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message or user.id != ADMIN_ID:
        return

    awaiting = context.user_data.get("awaiting")
    if not awaiting:
        return

    text = (update.message.text or "").strip()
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
            f"✅ Added *{amt:.0f} BDT* to user `{uid}`.",
            reply_markup=admin_panel_menu(),
            parse_mode="Markdown",
        )
        try:
            await context.bot.send_message(
                chat_id=uid,
                text=f"💳 *{amt:.0f} BDT* has been added to your balance!",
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
    
