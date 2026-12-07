import os
import re
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "9167807615:AAGoRUi1E_oPTb7gEf5SKbqsogwuYn7bZfo")
ADMIN_ID = int(os.getenv("ADMIN_ID", "7267150215"))
PORT = int(os.getenv("PORT", "10000"))
DB_PATH = "dolphin_full.db"

PLANS = {
    "1d": ("⚡ 1 Day Key", 120),
    "3d": ("🔥 3 Days Key", 300),
    "7d": ("💎 7 Days Key", 600),
    "15d": ("👑 15 Days Key", 1050),
    "30d": ("🚀 30 Days Key", 1800),
}


def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT DEFAULT '',
            balance INTEGER DEFAULT 0,
            referrals INTEGER DEFAULT 0,
            purchased_keys INTEGER DEFAULT 0,
            referred_by INTEGER DEFAULT 0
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

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            method TEXT NOT NULL,
            amount INTEGER NOT NULL,
            trx_id TEXT UNIQUE NOT NULL,
            status TEXT DEFAULT 'pending'
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS keys_stock (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_code TEXT NOT NULL,
            key_value TEXT UNIQUE NOT NULL,
            is_used INTEGER DEFAULT 0
        )
        """
    )

    defaults = {
        "ref_enabled": "1",
        "ref_bonus": "20",
        "auto_approve": "0",
        "bkash_num": "017XXXXXXXX",
        "nagad_num": "018XXXXXXXX",
        "support_link": "https://t.me/itzabdullah_82",
        "vault_link": "https://t.me/itzabdullah_82",
    }
    for k, v in defaults.items():
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

    conn.commit()
    conn.close()


def get_setting(key: str) -> str:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else ""


def set_setting(key: str, value: str):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    conn.commit()
    conn.close()


def get_or_create_user(user_id: int, username: str = "", ref_id: int = 0):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT user_id, username, balance, referrals, purchased_keys, referred_by FROM users WHERE user_id = ?",
        (user_id,),
    )
    row = cur.fetchone()
    if not row:
        valid_ref = 0
        if ref_id and ref_id != user_id:
            cur.execute("SELECT user_id FROM users WHERE user_id = ?", (ref_id,))
            if cur.fetchone():
                valid_ref = ref_id

        cur.execute(
            """
            INSERT INTO users (user_id, username, balance, referrals, purchased_keys, referred_by)
            VALUES (?, ?, 0, 0, 0, ?)
            """,
            (user_id, username, valid_ref),
        )

        if valid_ref and get_setting("ref_enabled") == "1":
            bonus = int(get_setting("ref_bonus") or "0")
            cur.execute(
                "UPDATE users SET referrals = referrals + 1, balance = balance + ? WHERE user_id = ?",
                (bonus, valid_ref),
            )

        conn.commit()
        cur.execute(
            "SELECT user_id, username, balance, referrals, purchased_keys, referred_by FROM users WHERE user_id = ?",
            (user_id,),
        )
        row = cur.fetchone()
    elif username and row[1] != username:
        cur.execute("UPDATE users SET username = ? WHERE user_id = ?", (username, user_id))
        conn.commit()

    conn.close()
    return row


class KeepAliveHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        return


def start_keep_alive_server():
    server = HTTPServer(("0.0.0.0", PORT), KeepAliveHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    def main_menu_keyboard(user_id: int) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton("🛒 Buy Keys", callback_data="menu_shop"),
            InlineKeyboardButton("📁 File Vault", callback_data="menu_vault"),
        ],
        [
            InlineKeyboardButton("💳 Add Balance", callback_data="menu_deposit"),
            InlineKeyboardButton("👤 My Account", callback_data="menu_account"),
        ],
        [
            InlineKeyboardButton("🎁 Referral Link", callback_data="menu_referral"),
            InlineKeyboardButton("📞 Support", callback_data="menu_support"),
        ],
    ]
    if user_id == ADMIN_ID:
        rows.append([InlineKeyboardButton("⚙️ Admin Control", callback_data="admin_panel")])
    return InlineKeyboardMarkup(rows)


def back_keyboard(target: str = "main_menu") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=target)]])


def validate_trx_id(trx: str) -> bool:
    clean = trx.strip().upper()
    return bool(re.fullmatch(r"[A-Z0-9]{6,20}", clean))


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    user = update.effective_user
    ref_id = 0
    if context.args:
        try:
            ref_id = int(context.args[0])
        except ValueError:
            ref_id = 0

    context.user_data.clear()
    get_or_create_user(user.id, user.username or "", ref_id)

    caption = (
        f"✨ **LOW PRICE DOLPHIN — PREMIUM BOT**\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👋 Welcome, **{user.first_name}**!\n"
        f"🆔 Your ID: `{user.id}`\n\n"
        f"Select an option below to continue:"
    )
    await update.message.reply_text(
        text=caption,
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(user.id),
    )


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("🚫 Unauthorized access.")
        return
    await show_admin_panel(update.message, edit=False)


async def show_admin_panel(target_msg, edit: bool = True):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users")
    total_users = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM transactions WHERE status = 'pending'")
    pending_tx = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM keys_stock WHERE is_used = 0")
    avail_keys = cur.fetchone()[0]
    conn.close()

    ref_status = "🟢 ON" if get_setting("ref_enabled") == "1" else "🔴 OFF"
    ref_bonus = get_setting("ref_bonus")
    auto_app = "🟢 ON" if get_setting("auto_approve") == "1" else "🟡 MANUAL"

    text = (
        f"⚙️ **ADMIN CONTROL CENTER**\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 Total Users: **{total_users}**\n"
        f"⏳ Pending Payments: **{pending_tx}**\n"
        f"🔑 Available Keys: **{avail_keys}**\n"
        f"🎁 Referral System: **{ref_status}** (`{ref_bonus} BDT`)\n"
        f"⚡ Payment Mode: **{auto_app}**"
    )

    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🧾 Pending Trx", callback_data="adm_pending"),
                InlineKeyboardButton("🔑 Add Keys", callback_data="adm_addkey"),
            ],
            [
                InlineKeyboardButton("🎁 Toggle Ref", callback_data="adm_tog_ref"),
                InlineKeyboardButton("💰 Set Ref Bonus", callback_data="adm_set_bonus"),
            ],
            [
                InlineKeyboardButton("💳 Edit Balance", callback_data="adm_edit_bal"),
                InlineKeyboardButton("⚡ Auto/Manual Pay", callback_data="adm_tog_auto"),
            ],
            [InlineKeyboardButton("⬅️ Main Menu", callback_data="main_menu")],
        ]
    )

    if edit:
        await target_msg.edit_text(text=text, parse_mode="Markdown", reply_markup=kb)
    else:
        await target_msg.reply_text(text=text, parse_mode="Markdown", reply_markup=kb)
    async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.from_user or not query.message:
        return
    await query.answer()

    uid = query.from_user.id
    data = query.data
    user_row = get_or_create_user(uid, query.from_user.username or "")

    if data == "main_menu":
        context.user_data.clear()
        await query.message.edit_text(
            text=(
                f"✨ **LOW PRICE DOLPHIN — MAIN MENU**\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🆔 Your ID: `{uid}`\n"
                f"Choose an option below:"
            ),
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(uid),
        )

    elif data == "menu_account":
        _, _, balance, referrals, purchased_keys, _ = user_row
        text = (
            f"👤 **MY ACCOUNT PROFILE**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 User ID: `{uid}`\n"
            f"💰 Balance: **{balance} BDT**\n"
            f"🎁 Referrals: **{referrals}**\n"
            f"🔑 Purchased Keys: **{purchased_keys}**"
        )
        await query.message.edit_text(text=text, parse_mode="Markdown", reply_markup=back_keyboard())

    elif data == "menu_vault":
        vault = get_setting("vault_link")
        text = (
            f"📁 **FILE VAULT**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📥 Latest files & updates:\n{vault}"
        )
        await query.message.edit_text(text=text, parse_mode="Markdown", reply_markup=back_keyboard())

    elif data == "menu_support":
        sup = get_setting("support_link")
        text = (
            f"📞 **CUSTOMER SUPPORT**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"💬 Direct Support:\n{sup}"
        )
        await query.message.edit_text(text=text, parse_mode="Markdown", reply_markup=back_keyboard())

    elif data == "menu_referral":
        bot_info = await context.bot.get_me()
        ref_link = f"https://t.me/{bot_info.username}?start={uid}"
        enabled = get_setting("ref_enabled") == "1"
        bonus = get_setting("ref_bonus")
        status_txt = f"Active (**{bonus} BDT** / referral)" if enabled else "Currently Paused by Admin"
        text = (
            f"🎁 **REFERRAL PROGRAM**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📌 Status: {status_txt}\n"
            f"👥 Your Referrals: **{user_row[3]}**\n\n"
            f"🔗 Share your link:\n`{ref_link}`"
        )
        await query.message.edit_text(text=text, parse_mode="Markdown", reply_markup=back_keyboard())

    elif data == "menu_shop":
        buttons = []
        for code, (label, price) in PLANS.items():
            buttons.append([InlineKeyboardButton(f"{label} — {price} BDT", callback_data=f"buy_{code}")])
        buttons.append([InlineKeyboardButton("⬅️ Back", callback_data="main_menu")])
        await query.message.edit_text(
            text="🛒 **SELECT A KEY PLAN**\n━━━━━━━━━━━━━━━━━━━━\nChoose a plan to buy using your balance:",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(buttons),
        )

    elif data.startswith("buy_"):
        code = data.replace("buy_", "")
        if code not in PLANS:
            return
        label, price = PLANS[code]
        balance = user_row[2]

        if balance < price:
            await query.message.edit_text(
                text=(
                    f"❌ **INSUFFICIENT BALANCE**\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"Required: **{price} BDT**\n"
                    f"Your Balance: **{balance} BDT**\n\n"
                    f"Use **💳 Add Balance** first."
                ),
                parse_mode="Markdown",
                reply_markup=back_keyboard("menu_shop"),
            )
            return

        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute(
            "SELECT id, key_value FROM keys_stock WHERE plan_code = ? AND is_used = 0 LIMIT 1",
            (code,),
        )
        key_row = cur.fetchone()
        if not key_row:
            conn.close()
            await query.message.edit_text(
                text="⚠️ **OUT OF STOCK**\nNo keys available for this plan right now.",
                parse_mode="Markdown",
                reply_markup=back_keyboard("menu_shop"),
            )
            return

        key_id, key_val = key_row
        cur.execute("UPDATE keys_stock SET is_used = 1 WHERE id = ?", (key_id,))
        cur.execute(
            "UPDATE users SET balance = balance - ?, purchased_keys = purchased_keys + 1 WHERE user_id = ?",
            (price, uid),
        )
        conn.commit()
        conn.close()

        await query.message.edit_text(
            text=(
                f"✅ **KEY DELIVERED!**\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"📦 Plan: **{label}**\n"
                f"🔑 Key: `{key_val}`\n"
                f"💸 Deducted: **{price} BDT**"
            ),
            parse_mode="Markdown",
            reply_markup=back_keyboard(),
        )

    elif data == "menu_deposit":
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("📲 bKash", callback_data="dep_bKash"),
                    InlineKeyboardButton("📲 Nagad", callback_data="dep_Nagad"),
                ],
                [InlineKeyboardButton("⬅️ Back", callback_data="main_menu")],
            ]
        )
        await query.message.edit_text(
            text="💳 **ADD BALANCE**\n━━━━━━━━━━━━━━━━━━━━\nSelect payment method:",
            parse_mode="Markdown",
            reply_markup=kb,
        )

    elif data.startswith("dep_"):
        method = data.replace("dep_", "")
        num = get_setting("bkash_num") if method == "bKash" else get_setting("nagad_num")
        context.user_data["step"] = "wait_amount"
        context.user_data["pay_method"] = method
        await query.message.edit_text(
            text=(
                f"📲 **{method} PAYMENT**\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"Send Money Number: `{num}`\n\n"
                f"✍️ Enter the **amount (BDT)** you sent (e.g. `120`):"
            ),
            parse_mode="Markdown",
            reply_markup=back_keyboard("menu_deposit"),
        )

    # Admin actions
    elif data == "admin_panel" and uid == ADMIN_ID:
        context.user_data.clear()
        await show_admin_panel(query.message, edit=True)

    elif data == "adm_tog_ref" and uid == ADMIN_ID:
        new_val = "0" if get_setting("ref_enabled") == "1" else "1"
        set_setting("ref_enabled", new_val)
        await show_admin_panel(query.message, edit=True)

    elif data == "adm_tog_auto" and uid == ADMIN_ID:
        new_val = "0" if get_setting("auto_approve") == "1" else "1"
        set_setting("auto_approve", new_val)
        await show_admin_panel(query.message, edit=True)

    elif data == "adm_set_bonus" and uid == ADMIN_ID:
        context.user_data["step"] = "adm_bonus_val"
        await query.message.edit_text(
            text="💰 Enter new **referral bonus amount** in BDT (e.g. `25`):",
            parse_mode="Markdown",
            reply_markup=back_keyboard("admin_panel"),
        )

    elif data == "adm_edit_bal" and uid == ADMIN_ID:
        context.user_data["step"] = "adm_bal_input"
        await query.message.edit_text(
            text=(
                "💳 Send `USER_ID AMOUNT` to add/deduct balance.\n"
                "Example: `7267150215 500` or `7267150215 -100`"
            ),
            parse_mode="Markdown",
            reply_markup=back_keyboard("admin_panel"),
        )

    elif data == "adm_addkey" and uid == ADMIN_ID:
        context.user_data["step"] = "adm_key_input"
        await query.message.edit_text(
            text=(
                "🔑 Send `PLAN_CODE KEY_VALUE` (`1d`, `3d`, `7d`, `15d`, `30d`).\n"
                "Example: `1d DOLPHIN-XXXX-111`"
            ),
            parse_mode="Markdown",
            reply_markup=back_keyboard("admin_panel"),
        )

    elif data == "adm_pending" and uid == ADMIN_ID:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute(
            "SELECT id, user_id, method, amount, trx_id FROM transactions WHERE status = 'pending' ORDER BY id ASC LIMIT 5"
        )
        rows = cur.fetchall()
        conn.close()

        if not rows:
            await query.message.edit_text(
                text="✅ No pending transactions.",
                reply_markup=back_keyboard("admin_panel"),
            )
            return

        for tx_id_row, u_id, method, amt, trx_code in rows:
            kb = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("✅ Approve", callback_data=f"tx_app_{tx_id_row}"),
                        InlineKeyboardButton("❌ Reject/Block", callback_data=f"tx_rej_{tx_id_row}"),
                    ]
                ]
            )
            await query.message.reply_text(
                text=(
                    f"🧾 **PENDING TRX #{tx_id_row}**\n"
                    f"👤 User: `{u_id}`\n"
                    f"💳 Method: **{method}**\n"
                    f"💰 Amount: **{amt} BDT**\n"
                    f"🔖 TrxID: `{trx_code}`"
                ),
                parse_mode="Markdown",
                reply_markup=kb,
            )

    elif (data.startswith("tx_app_") or data.startswith("tx_rej_")) and uid == ADMIN_ID:
        approve = data.startswith("tx_app_")
        tx_row_id = int(data.split("_")[-1])

        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute(
            "SELECT user_id, amount, trx_id, status FROM transactions WHERE id = ?",
            (tx_row_id,),
        )
        row = cur.fetchone()
        if not row or row[3] != "pending":
            conn.close()
            await query.message.edit_text("⚠️ Already processed.")
            return

        target_uid, amt, trx_code, _ = row
        if approve:
            cur.execute("UPDATE transactions SET status = 'approved' WHERE id = ?", (tx_row_id,))
            cur.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amt, target_uid))
            conn.commit()
            conn.close()
            await query.message.edit_text(f"✅ Approved `{trx_code}` (+{amt} BDT to `{target_uid}`).", parse_mode="Markdown")
            await context.bot.send_message(
                chat_id=target_uid,
                text=f"✅ **Payment Approved!**\n+{amt} BDT added to your balance (TrxID: `{trx_code}`).",
                parse_mode="Markdown",
            )
        else:
            cur.execute("UPDATE transactions SET status = 'rejected' WHERE id = ?", (tx_row_id,))
            conn.commit()
            conn.close()
            await query.message.edit_text(f"❌ Rejected & Blocked `{trx_code}`.", parse_mode="Markdown")
            await context.bot.send_message(
                chat_id=target_uid,
                text=f"❌ **Invalid Transaction Rejected!**\nTrxID `{trx_code}` was rejected and no balance/key was given.",
                parse_mode="Markdown",
            )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message or not update.message.text:
        return
    uid = update.effective_user.id
    txt = update.message.text.strip()
    step = context.user_data.get("step")

    if step == "wait_amount":
        if not txt.isdigit() or int(txt) <= 0:
            await update.message.reply_text("❌ Please enter a valid positive number (e.g. `120`).", parse_mode="Markdown")
            return
        context.user_data["pay_amount"] = int(txt)
        context.user_data["step"] = "wait_trx"
        await update.message.reply_text(
            "🔖 Now send your **Transaction ID (TrxID)** (letters & numbers, 6–20 chars):",
            parse_mode="Markdown",
        )
        return

    if step == "wait_trx":
        clean_trx = txt.upper()
        if not validate_trx_id(clean_trx):
            await update.message.reply_text(
                "🚫 **Invalid TrxID Format!**\nFake/invalid TrxID is not allowed. Enter a valid 6–20 character TrxID:",
                parse_mode="Markdown",
            )
            return

        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("SELECT status FROM transactions WHERE trx_id = ?", (clean_trx,))
        existing = cur.fetchone()
        if existing:
            conn.close()
            await update.message.reply_text(
                f"🚫 **Duplicate / Blocked TrxID!**\n`{clean_trx}` has already been submitted (`{existing[0]}`). No balance or key issued.",
                parse_mode="Markdown",
            )
            return

        method = context.user_data.get("pay_method", "bKash")
        amount = context.user_data.get("pay_amount", 0)
        auto_ok = get_setting("auto_approve") == "1"
        status_val = "approved" if auto_ok else "pending"

        cur.execute(
            "INSERT INTO transactions (user_id, method, amount, trx_id, status) VALUES (?, ?, ?, ?, ?)",
            (uid, method, amount, clean_trx, status_val),
        )
        if auto_ok:
            cur.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, uid))
        conn.commit()
        conn.close()

        context.user_data.clear()

        if auto_ok:
            await update.message.reply_text(
                f"✅ **Auto Balance Added!**\n+{amount} BDT added for TrxID `{clean_trx}`.",
                parse_mode="Markdown",
                reply_markup=main_menu_keyboard(uid),
            )
        else:
            await update.message.reply_text(
                f"⏳ **Submitted for Verification**\nTrxID `{clean_trx}` (`{amount} BDT`) is pending admin check. Wrong/fake TrxID will be rejected without key.",
                parse_mode="Markdown",
                reply_markup=main_menu_keyboard(uid),
            )
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"🔔 **NEW PAYMENT REQUEST**\n"
                    f"👤 User: `{uid}`\n"
                    f"💳 Method: **{method}** | **{amount} BDT**\n"
                    f"🔖 TrxID: `{clean_trx}`\n\n"
                    f"Use `/admin` -> **Pending Trx** to Approve or Reject."
                ),
                parse_mode="Markdown",
            )
        return

    if uid == ADMIN_ID and step == "adm_bonus_val":
        if not txt.isdigit():
            await update.message.reply_text("❌ Send a valid number.")
            return
        set_setting("ref_bonus", txt)
        context.user_data.clear()
        await update.message.reply_text(f"✅ Referral bonus set to **{txt} BDT**.", parse_mode="Markdown", reply_markup=main_menu_keyboard(uid))
        return

    if uid == ADMIN_ID and step == "adm_bal_input":
        parts = txt.split()
        if len(parts) != 2:
            await update.message.reply_text("❌ Format: `USER_ID AMOUNT`", parse_mode="Markdown")
            return
        try:
            t_uid = int(parts[0])
            delta = int(parts[1])
        except ValueError:
            await update.message.reply_text("❌ Numbers only.")
            return
        get_or_create_user(t_uid)
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (delta, t_uid))
        conn.commit()
        conn.close()
        context.user_data.clear()
        await update.message.reply_text(f"✅ Updated balance of `{t_uid}` by **{delta} BDT**.", parse_mode="Markdown", reply_markup=main_menu_keyboard(uid))
        return

    if uid == ADMIN_ID and step == "adm_key_input":
        parts = txt.split(maxsplit=1)
        if len(parts) != 2 or parts[0].lower() not in PLANS:
            await update.message.reply_text("❌ Format: `1d KEY_CODE` (plans: 1d, 3d, 7d, 15d, 30d)", parse_mode="Markdown")
            return
        p_code = parts[0].lower()
        k_val = parts[1].strip()
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        try:
            cur.execute("INSERT INTO keys_stock (plan_code, key_value, is_used) VALUES (?, ?, 0)", (p_code, k_val))
            conn.commit()
            await update.message.reply_text(f"✅ Key added to `{p_code}` stock.", parse_mode="Markdown", reply_markup=main_menu_keyboard(uid))
        except sqlite3.IntegrityError:
            await update.message.reply_text("⚠️ That key already exists.")
        finally:
            conn.close()
        context.user_data.clear()
        return

    await update.message.reply_text(
        "👇 Please use the menu buttons or type `/start`.",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(uid),
    )


def main():
    init_db()
    start_keep_alive_server()
    print("LOW PRICE DOLPHIN Bot is live...", flush=True)

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
        
