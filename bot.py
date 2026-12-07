import sqlite3
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# ================= BASIC CONFIG =================
TOKEN = "9167807615:AAGoRUi1E_oPTb7gEf5SKbqsogwuYn7bZfo"
ADMIN_ID = 7267150215
BRAND_NAME = "DOLPHIN VIP HUB"

# ================= DATABASE SETUP =================
conn = sqlite3.connect("dolphin_full.db", check_same_thread=False)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    balance REAL DEFAULT 0.0,
    resets_left INTEGER DEFAULT 0,
    referred_by INTEGER,
    ref_count INTEGER DEFAULT 0,
    keys_bought INTEGER DEFAULT 0,
    joined_at TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS key_stock (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_value TEXT UNIQUE,
    status TEXT DEFAULT 'AVAILABLE',
    assigned_to INTEGER,
    assigned_at TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS files_vault (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT,
    file_id TEXT,
    added_at TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
)
""")

defaults = {
    "bkash": "01326048602",
    "nagad": "01302858682",
    "pkg_price": "500",
    "reset_price": "100",
    "ref_bonus": "20",
    "reset_limit_per_key": "2",
}
for k, v in defaults.items():
    cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))
conn.commit()


def get_set(key):
    cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cursor.fetchone()
    return row[0] if row else ""


def set_val(key, value):
    cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
    conn.commit()


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


async def register_user(user, context: ContextTypes.DEFAULT_TYPE, ref_id=None):
    if not user:
        return False
    uid = user.id
    uname = user.username or "NoUsername"
    fname = user.first_name or "User"

    cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (uid,))
    exists = cursor.fetchone()
    if not exists:
        cursor.execute(
            "INSERT INTO users (user_id, username, first_name, referred_by, joined_at) VALUES (?, ?, ?, ?, ?)",
            (uid, uname, fname, ref_id, now_str()),
        )
        bonus = float(get_set("ref_bonus") or 0)
        if ref_id and ref_id != uid:
            cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (ref_id,))
            if cursor.fetchone():
                cursor.execute(
                    "UPDATE users SET ref_count = ref_count + 1, balance = balance + ? WHERE user_id = ?",
                    (bonus, ref_id),
                )
                try:
                    await context.bot.send_message(
                        chat_id=ref_id,
                        text=f"🎉 New referral! {fname} ({uid}) joined. +{bonus} BDT bonus added.",
                    )
                except Exception:
                    pass
        conn.commit()
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"🆕 ━━━ NEW USER JOINED ━━━ 🆕\n\n"
                    f"👤 Name: {fname}\n"
                    f"🔗 Username: @{uname}\n"
                    f"🆔 ID: {uid}\n"
                    f"🕒 Time: {now_str()}"
                ),
            )
        except Exception:
            pass
        return True
    else:
        cursor.execute("UPDATE users SET username = ?, first_name = ? WHERE user_id = ?", (uname, fname, uid))
        conn.commit()
        return False


def user_menu(is_admin=False):
    pkg_price = get_set("pkg_price")
    reset_price = get_set("reset_price")
    rows = [
        [
            InlineKeyboardButton(f"💎 Buy Key ({pkg_price}৳)", callback_data="u_buy_key"),
            InlineKeyboardButton(f"🔄 Buy Reset ({reset_price}৳)", callback_data="u_buy_reset"),
        ],
        [
            InlineKeyboardButton("💳 Deposit (bKash/Nagad)", callback_data="u_deposit"),
            InlineKeyboardButton("📥 Files Vault", callback_data="u_files"),
        ],
        [
            InlineKeyboardButton("🔑 My Keys & Reset", callback_data="u_mykeys"),
            InlineKeyboardButton("👤 My Profile", callback_data="u_profile"),
        ],
        [
            InlineKeyboardButton("👥 Referral Link", callback_data="u_ref"),
        ],
    ]
    if is_admin:
        rows.append([InlineKeyboardButton("🛠️ Full Admin Control", callback_data="adm_panel")])
    return InlineKeyboardMarkup(rows)


def admin_panel_menu():
    rows = [
        [
            InlineKeyboardButton("➕ Add Keys", callback_data="adm_addkeys"),
            InlineKeyboardButton("📊 Key Buyers List", callback_data="adm_buyers"),
        ],
        [
            InlineKeyboardButton("👥 Joined Users", callback_data="adm_users"),
            InlineKeyboardButton("📁 Add File Guide", callback_data="adm_addfile_guide"),
        ],
        [
            InlineKeyboardButton("🗑️ Delete File", callback_data="adm_delfile"),
            InlineKeyboardButton("💰 Add User Balance", callback_data="adm_addbal"),
        ],
        [
            InlineKeyboardButton("⚙️ Prices & Numbers", callback_data="adm_settings"),
            InlineKeyboardButton("📢 Broadcast", callback_data="adm_bcast"),
        ],
        [
            InlineKeyboardButton("⬅️ Back to Bot Menu", callback_data="u_home"),
        ],
    ]
    return InlineKeyboardMarkup(rows)
  async def safe_edit(query, text, markup=None):
    try:
        await query.edit_message_text(text=text, reply_markup=markup)
    except Exception:
        try:
            await query.message.reply_text(text=text, reply_markup=markup)
        except Exception:
            pass


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    ref_id = None
    if context.args and context.args[0].startswith("ref_"):
        try:
            ref_id = int(context.args[0].replace("ref_", ""))
        except ValueError:
            ref_id = None

    await register_user(user, context, ref_id)
    txt = (
        f"✨━━━━━━━━━━━━━━━━━━✨\n"
        f"      ⚡ {BRAND_NAME} ⚡\n"
        f"✨━━━━━━━━━━━━━━━━━━✨\n\n"
        f"👋 Welcome, {user.first_name}!\n"
        f"🆔 Your ID: {user.id}\n\n"
        f"Choose an option from the menu below:"
    )
    await update.message.reply_text(txt, reply_markup=user_menu(user.id == ADMIN_ID))


async def user_button_logic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query:
        return
    await query.answer()
    user = query.from_user
    uid = user.id
    await register_user(user, context)
    is_admin = (uid == ADMIN_ID)
    data = query.data

    if data == "u_home":
        txt = f"⚡ {BRAND_NAME}\n👋 Welcome, {user.first_name}! Select an option:"
        await safe_edit(query, txt, user_menu(is_admin))

    elif data == "u_buy_key":
        price = float(get_set("pkg_price") or 500)
        res_add = int(get_set("reset_limit_per_key") or 2)
        cursor.execute("SELECT balance, keys_bought, resets_left FROM users WHERE user_id = ?", (uid,))
        bal, kb_cnt, r_left = cursor.fetchone()

        if bal < price:
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("💳 Deposit Now", callback_data="u_deposit")],
                [InlineKeyboardButton("⬅️ Back", callback_data="u_home")],
            ])
            await safe_edit(query, f"❌ Insufficient balance!\nNeed: {price} BDT | Yours: {bal} BDT", kb)
            return

        cursor.execute("SELECT id, key_value FROM key_stock WHERE status = 'AVAILABLE' ORDER BY id ASC LIMIT 1")
        key_row = cursor.fetchone()
        if not key_row:
            await safe_edit(query, "⚠️ Out of stock! No keys available right now. Contact admin.", user_menu(is_admin))
            return

        key_id, key_val = key_row
        new_bal = bal - price
        cursor.execute("UPDATE users SET balance = ?, keys_bought = ?, resets_left = ? WHERE user_id = ?", (new_bal, kb_cnt + 1, r_left + res_add, uid))
        cursor.execute("UPDATE key_stock SET status = 'SOLD', assigned_to = ?, assigned_at = ? WHERE id = ?", (uid, now_str(), key_id))
        conn.commit()

        await safe_edit(
            query,
            f"🎉 ━━━ KEY PURCHASED ━━━ 🎉\n\n"
            f"🔑 Your Key: {key_val}\n"
            f"🔄 Resets Added: +{res_add}\n"
            f"💰 Remaining Balance: {new_bal} BDT",
            user_menu(is_admin),
        )
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🛒 Key Sold! User {uid} (@{user.username}) bought key: {key_val} for {price} BDT.",
            )
        except Exception:
            pass

    elif data == "u_buy_reset":
        r_price = float(get_set("reset_price") or 100)
        cursor.execute("SELECT balance, resets_left FROM users WHERE user_id = ?", (uid,))
        bal, r_left = cursor.fetchone()
        if bal < r_price:
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("💳 Deposit Now", callback_data="u_deposit")],
                [InlineKeyboardButton("⬅️ Back", callback_data="u_home")],
            ])
            await safe_edit(query, f"❌ Insufficient balance!\nReset Price: {r_price} BDT | Yours: {bal} BDT", kb)
            return

        cursor.execute("UPDATE users SET balance = ?, resets_left = ? WHERE user_id = ?", (bal - r_price, r_left + 1, uid))
        conn.commit()
        await safe_edit(
            query,
            f"✅ +1 Reset added!\n🔄 Total Resets Left: {r_left + 1}\n💰 Balance: {bal - r_price} BDT",
            user_menu(is_admin),
        )

    elif data == "u_deposit":
        bk = get_set("bkash")
        ng = get_set("nagad")
        txt = (
            f"💳 ━━━ DEPOSIT BALANCE ━━━ 💳\n\n"
            f"🔹 bKash (Send Money): {bk}\n"
            f"🔸 Nagad (Send Money): {ng}\n\n"
            f"Tap 'Submit TrxID' and send payment method, amount & TrxID."
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("✍️ Submit TrxID", callback_data="u_send_trx")],
            [InlineKeyboardButton("⬅️ Back", callback_data="u_home")],
        ])
        await safe_edit(query, txt, kb)

    elif data == "u_send_trx":
        context.user_data["awaiting"] = "user_trx"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="u_deposit")]])
        await safe_edit(query, "🧾 Send: Method Amount TrxID\nExample: bKash 500 TRX99A12B", kb)

    elif data == "u_files":
        cursor.execute("SELECT id, title, file_id FROM files_vault ORDER BY id DESC")
        files = cursor.fetchall()
        if not files:
            await safe_edit(query, "📂 No files in vault yet.", user_menu(is_admin))
            return
        kb = []
        for fid, title, _ in files[:15]:
            kb.append([InlineKeyboardButton(f"📄 {title}", callback_data=f"dlfile_{fid}")])
        kb.append([InlineKeyboardButton("⬅️ Back", callback_data="u_home")])
        await safe_edit(query, "📥 ━━━ FILES VAULT ━━━ 📥\nTap a file to download:", InlineKeyboardMarkup(kb))

    elif data.startswith("dlfile_"):
        fid = int(data.replace("dlfile_", ""))
        cursor.execute("SELECT title, file_id FROM files_vault WHERE id = ?", (fid,))
        row = cursor.fetchone()
        if row:
            await query.message.reply_document(document=row[1], caption=f"📦 {row[0]}")
        else:
            await query.message.reply_text("❌ File not found.")

    elif data == "u_mykeys":
        cursor.execute("SELECT key_value, assigned_at FROM key_stock WHERE assigned_to = ? ORDER BY id DESC", (uid,))
        my_keys = cursor.fetchall()
        cursor.execute("SELECT resets_left FROM users WHERE user_id = ?", (uid,))
        r_left = cursor.fetchone()[0]

        key_lines = "\n".join([f"• {k} ({dt})" for k, dt in my_keys]) if my_keys else "No keys bought yet."
        kb = [
            [InlineKeyboardButton("🔄 Use 1 Reset Now", callback_data="u_use_reset")],
            [InlineKeyboardButton("⬅️ Back", callback_data="u_home")],
        ]
        txt = (
            f"🔑 ━━━ MY KEYS & RESETS ━━━ 🔑\n\n"
            f"🔄 Resets Remaining: {r_left}\n\n"
            f"📜 Purchased Keys:\n{key_lines}"
        )
        await safe_edit(query, txt, InlineKeyboardMarkup(kb))

    elif data == "u_use_reset":
        cursor.execute("SELECT resets_left FROM users WHERE user_id = ?", (uid,))
        r_left = cursor.fetchone()[0]
        if r_left <= 0:
            await safe_edit(query, "❌ 0 resets left! Buy a reset pack first.", user_menu(is_admin))
            return
        cursor.execute("UPDATE users SET resets_left = ? WHERE user_id = ?", (r_left - 1, uid))
        conn.commit()
        await safe_edit(query, f"✅ 1 Reset used! Remaining resets: {r_left - 1}", user_menu(is_admin))
        try:
            await context.bot.send_message(chat_id=ADMIN_ID, text=f"🔄 Reset Alert: User {uid} used 1 reset. Left: {r_left - 1}.")
        except Exception:
            pass

    elif data == "u_profile":
        cursor.execute(
            "SELECT balance, resets_left, ref_count, keys_bought, joined_at FROM users WHERE user_id = ?",
            (uid,),
        )
        bal, r_left, refs, kb_cnt, j_at = cursor.fetchone()
        txt = (
            f"👤 ━━━ PROFILE ━━━ 👤\n\n"
            f"🆔 ID: {uid}\n"
            f"💰 Balance: {bal} BDT\n"
            f"🔑 Keys Bought: {kb_cnt}\n"
            f"🔄 Resets Left: {r_left}\n"
            f"👥 Referrals: {refs}\n"
            f"📅 Joined: {j_at}"
        )
        await safe_edit(query, txt, user_menu(is_admin))

    elif data == "u_ref":
        link = f"https://t.me/{context.bot.username}?start=ref_{uid}"
        bonus = get_set("ref_bonus")
        await safe_edit(
            query,
            f"👥 ━━━ REFERRAL ━━━ 👥\n\n"
            f"🎁 Bonus per invite: {bonus} BDT\n"
            f"🔗 Link:\n{link}",
            user_menu(is_admin),
  )
      async def admin_button_logic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or query.from_user.id != ADMIN_ID:
        return
    await query.answer()
    data = query.data

    if data == "adm_panel":
        cursor.execute("SELECT COUNT(*) FROM users")
        u_cnt = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM key_stock WHERE status = 'AVAILABLE'")
        avail_k = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM key_stock WHERE status = 'SOLD'")
        sold_k = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM files_vault")
        f_cnt = cursor.fetchone()[0]

        txt = (
            f"🛠️ ━━━ ADMIN DASHBOARD ━━━ 🛠️\n\n"
            f"👥 Total Users: {u_cnt}\n"
            f"🔑 Keys in Stock: {avail_k} | Sold: {sold_k}\n"
            f"📁 Vault Files: {f_cnt}\n"
            f"💳 bKash: {get_set('bkash')} | Nagad: {get_set('nagad')}\n"
            f"💎 Key Price: {get_set('pkg_price')}৳ | Reset: {get_set('reset_price')}৳\n"
            f"━━━━━━━━━━━━━━━━━━━━━━"
        )
        await safe_edit(query, txt, admin_panel_menu())

    elif data == "adm_addkeys":
        context.user_data["awaiting"] = "adm_addkeys"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")]])
        await safe_edit(query, "➕ Send keys (one per line or space separated):\nExample:\nKEY-111\nKEY-222", kb)

    elif data == "adm_buyers":
        cursor.execute("SELECT key_value, assigned_to, assigned_at FROM key_stock WHERE status = 'SOLD' ORDER BY id DESC LIMIT 15")
        rows = cursor.fetchall()
        if not rows:
            await safe_edit(query, "📊 No keys sold yet.", admin_panel_menu())
            return
        lines = ["📊 ━━━ RECENT KEY BUYERS ━━━ 📊\n"]
        for kv, buyer_id, dt in rows:
            lines.append(f"• {kv} -> User {buyer_id} ({dt})")
        await safe_edit(query, "\n".join(lines), admin_panel_menu())

    elif data == "adm_users":
        cursor.execute("SELECT user_id, first_name, username, balance, keys_bought FROM users ORDER BY user_id DESC LIMIT 15")
        rows = cursor.fetchall()
        if not rows:
            await safe_edit(query, "👥 No users found.", admin_panel_menu())
            return
        lines = ["👥 ━━━ JOINED USERS (LAST 15) ━━━ 👥\n"]
        for uid, fn, un, bal, kb_cnt in rows:
            lines.append(f"• {fn} (@{un}) | ID: {uid} | Bal: {bal}৳ | Keys: {kb_cnt}")
        await safe_edit(query, "\n".join(lines), admin_panel_menu())

    elif data == "adm_addfile_guide":
        txt = (
            "📁 ━━━ HOW TO ADD FILE ━━━ 📁\n\n"
            "Send any file/APK/ZIP to this bot, and in its caption or right after sending, reply to the file with:\n"
            "/addfile File Title Here"
        )
        await safe_edit(query, txt, admin_panel_menu())

    elif data == "adm_delfile":
        cursor.execute("SELECT id, title FROM files_vault ORDER BY id DESC LIMIT 10")
        rows = cursor.fetchall()
        if not rows:
            await safe_edit(query, "🗑️ No files to delete.", admin_panel_menu())
            return
        kb = [[InlineKeyboardButton(f"❌ Delete: {t}", callback_data=f"rmfile_{fid}")] for fid, t in rows]
        kb.append([InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")])
        await safe_edit(query, "Select a file to delete:", InlineKeyboardMarkup(kb))

    elif data.startswith("rmfile_"):
        fid = int(data.replace("rmfile_", ""))
        cursor.execute("DELETE FROM files_vault WHERE id = ?", (fid,))
        conn.commit()
        await safe_edit(query, "✅ File deleted from vault!", admin_panel_menu())

    elif data == "adm_addbal":
        context.user_data["awaiting"] = "adm_addbal"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")]])
        await safe_edit(query, "💰 Send: USER_ID AMOUNT\nExample: 7267150215 500", kb)

    elif data == "adm_settings":
        context.user_data["awaiting"] = "adm_settings"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")]])
        txt = (
            "⚙️ ━━━ UPDATE SETTINGS ━━━ ⚙️\n\n"
            "Send one line in this format:\n"
            "bkash nagad key_price reset_price ref_bonus resets_per_key\n\n"
            f"Current:\n{get_set('bkash')} {get_set('nagad')} {get_set('pkg_price')} {get_set('reset_price')} {get_set('ref_bonus')} {get_set('reset_limit_per_key')}"
        )
        await safe_edit(query, txt, kb)

    elif data == "adm_bcast":
        context.user_data["awaiting"] = "adm_bcast"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm_panel")]])
        await safe_edit(query, "📢 Send broadcast message for all users:", kb)
      async def addfile_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    if update.effective_user.id != ADMIN_ID:
        return
    rep = update.message.reply_to_message
    doc = rep.document if (rep and rep.document) else update.message.document
    if not doc:
        await update.message.reply_text("⚠️ Reply to a file with: /addfile File Name")
        return
    title = " ".join(context.args) if context.args else (doc.file_name or "VIP File")
    cursor.execute(
        "INSERT INTO files_vault (title, file_id, added_at) VALUES (?, ?, ?)",
        (title, doc.file_id, now_str()),
    )
    conn.commit()
    await update.message.reply_text(f"✅ File added to vault: {title}", reply_markup=admin_panel_menu())


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    await register_user(update.effective_user, context)
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("❌ Admin only.")
        return
    await update.message.reply_text("🛠️ Opening Admin Control Panel...", reply_markup=admin_panel_menu())


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    uid = user.id
    await register_user(user, context)
    txt = update.message.text.strip()
    mode = context.user_data.get("awaiting")
    is_admin = (uid == ADMIN_ID)

    if mode == "user_trx":
        context.user_data["awaiting"] = None
        await update.message.reply_text("✅ Payment info sent to admin!", reply_markup=user_menu(is_admin))
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"💳 ━━━ PAYMENT PROOF ━━━ 💳\n\n"
                    f"👤 User: {user.first_name} (@{user.username})\n"
                    f"🆔 ID: {uid}\n"
                    f"📝 Details: {txt}\n\n"
                    f"Tap /admin -> Add User Balance to credit {uid}."
                ),
            )
        except Exception:
            pass

    elif is_admin and mode == "adm_addkeys":
        context.user_data["awaiting"] = None
        raw_keys = txt.replace(",", "\n").split()
        added = 0
        for k in raw_keys:
            k_clean = k.strip()
            if k_clean:
                try:
                    cursor.execute("INSERT INTO key_stock (key_value, status) VALUES (?, 'AVAILABLE')", (k_clean,))
                    added += 1
                except sqlite3.IntegrityError:
                    pass
        conn.commit()
        await update.message.reply_text(f"✅ {added} new key(s) added to stock!", reply_markup=admin_panel_menu())

    elif is_admin and mode == "adm_addbal":
        context.user_data["awaiting"] = None
        try:
            parts = txt.split()
            target_id = int(parts[0])
            amt = float(parts[1])
            cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (target_id,))
            if not cursor.fetchone():
                cursor.execute(
                    "INSERT INTO users (user_id, username, first_name, joined_at) VALUES (?, 'User', 'User', ?)",
                    (target_id, now_str()),
                )
            cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amt, target_id))
            conn.commit()
            await update.message.reply_text(f"✅ Added {amt} BDT to {target_id}.", reply_markup=admin_panel_menu())
            try:
                await context.bot.send_message(chat_id=target_id, text=f"💰 +{amt} BDT added to your balance!")
            except Exception:
                pass
        except Exception:
            await update.message.reply_text("❌ Format: USER_ID AMOUNT", reply_markup=admin_panel_menu())

    elif is_admin and mode == "adm_settings":
        context.user_data["awaiting"] = None
        try:
            p = txt.split()
            set_val("bkash", p[0])
            set_val("nagad", p[1])
            set_val("pkg_price", p[2])
            set_val("reset_price", p[3])
            set_val("ref_bonus", p[4])
            set_val("reset_limit_per_key", p[5])
            await update.message.reply_text("✅ All settings updated!", reply_markup=admin_panel_menu())
        except Exception:
            await update.message.reply_text(
                "❌ Format: bkash nagad key_price reset_price ref_bonus resets_per_key",
                reply_markup=admin_panel_menu(),
            )

    elif is_admin and mode == "adm_bcast":
        context.user_data["awaiting"] = None
        cursor.execute("SELECT user_id FROM users")
        all_u = cursor.fetchall()
        sent = 0
        for (target_u,) in all_u:
            try:
                await context.bot.send_message(chat_id=target_u, text=f"📢 ━━━ ANNOUNCEMENT ━━━ 📢\n\n{txt}")
                sent += 1
            except Exception:
                pass
        await update.message.reply_text(f"✅ Broadcast sent to {sent} user(s).", reply_markup=admin_panel_menu())


async def route_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query and update.callback_query.data.startswith("adm_") or (
        update.callback_query and update.callback_query.data.startswith("rmfile_")
    ):
        await admin_button_logic(update, context)
    else:
        await user_button_logic(update, context)


if __name__ == "__main__":
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("addfile", addfile_cmd))
    app.add_handler(CallbackQueryHandler(route_callbacks))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    print("Dolphin Full Control Bot is running...")
    app.run_polling()
      
