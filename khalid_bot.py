"""
khalid_bot.py — Khalid's Pterodactyl hosting seller.
Buy a server, pay (Paystack or bank transfer), get it auto-created on the panel.

Run:  python khalid_bot.py
"""
import asyncio
import json
import logging
import secrets
import re as _re

# chars that break Telegram Markdown (bold/code). Escape user-supplied text.
_MD_ESCAPE = _re.compile(r"([_*\[\]()~`>#+\-=|{}.!])")


def khalid_md(text):
    return _MD_ESCAPE.sub(r"\\\1", str(text))
import string
import datetime

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto,
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ContextTypes, filters,
)
import khalid_config as cfg
import khalid_db as db
from khalid_ptero import khalid_create_user, khalid_find_user, khalid_create_server, khalid_gen_password, khalid_suspend_server, khalid_delete_server
from khalid_pay import khalid_paystack_init, khalid_paystack_verify

logging.basicConfig(
    filename=cfg.KHALID_LOG_PATH,
    format="%(asctime)s %(levelname)s %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
khalid_log = logging.getLogger("khalid_bot")

KHALID_PLANS = json.load(open(cfg.KHALID_DATA_DIR + "/khalid_plans.json"))["plans"]

# ---- conversation memory (in-memory; per-user pending state) ----
khalid_pending = {}
khalid_await_details = {}  # user_id -> {"oid","step","username","email"}


def khalid_uid(update):
    return update.effective_user.id


def khalid_is_owner(update):
    return khalid_uid(update) == cfg.KHALID_OWNER_ID


def khalid_plan_by_id(pid):
    for p in KHALID_PLANS:
        if p["id"] == pid:
            return p
    return None


def khalid_order_id(user_id):
    return "KH" + datetime.datetime.now().strftime("%Y%m%d") + "".join(
        secrets.choice(string.digits) for _ in range(5)
    ) + str(user_id % 1000)


# ---------------------------------------------------------------------------
# UI builders — cool buttons
# ---------------------------------------------------------------------------
def khalid_main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛒 Buy Server", callback_data="khalid_buy")],
        [InlineKeyboardButton("💳 Payment Methods", callback_data="khalid_payinfo"),
         InlineKeyboardButton("❓ How It Works", callback_data="khalid_how")],
        [InlineKeyboardButton("📞 Contact", callback_data="khalid_contact")],
    ])


def khalid_type_buttons():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🐍 Python", callback_data="khalid_type_python")],
        [InlineKeyboardButton("🟢 Node.js", callback_data="khalid_type_node")],
        [InlineKeyboardButton("🔙 Back", callback_data="khalid_home")],
    ])


def khalid_plan_buttons(plan_type=None):
    rows = []
    for p in KHALID_PLANS:
        if plan_type and p.get("type") != plan_type:
            continue
        rows.append([InlineKeyboardButton(
            f"{p['name']} — ₦{p['price']:,}", callback_data=f"khalid_plan_{p['id']}")])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="khalid_buy")])
    return InlineKeyboardMarkup(rows)


def khalid_method_buttons(order_id):
    buttons = [[
        InlineKeyboardButton("💸 Paystack", callback_data=f"khalid_pay_ps_{order_id}"),
        InlineKeyboardButton("🏦 Bank Transfer", callback_data=f"khalid_pay_bank_{order_id}"),
    ]]
    if not cfg.KHALID_PAYSTACK_ON:
        buttons = [[InlineKeyboardButton("🏦 Bank Transfer", callback_data=f"khalid_pay_bank_{order_id}")]]
    buttons.append([InlineKeyboardButton("🔙 Cancel", callback_data="khalid_home")])
    return InlineKeyboardMarkup(buttons)


# ---------------------------------------------------------------------------
# Start / home
# ---------------------------------------------------------------------------
async def khalid_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await khalid_register_user(update)
    txt = (
        f"⚡ *{cfg.KHALID_BOT_NAME}* ⚡\n\n"
        "Premium game & app servers, powered by Pterodactyl.\n"
        "Pick a plan, pay in seconds, your server is live automatically.\n\n"
        "Tap a button to begin 👇"
    )
    await khalid.reply_text(update, txt, reply_markup=khalid_main_menu())


async def khalid_register_user(update):
    u = update.effective_user
    db.khalid_save_user(u.id, u.username or u.first_name or "user")


# helper so every reply looks the same and we always answer callback queries
async def khalid_reply(update, text, reply_markup=None, parse_mode="Markdown"):
    q = update.callback_query
    if q:
        await q.answer()
        try:
            return await q.edit_message_text(text=text, reply_markup=reply_markup, parse_mode=parse_mode)
        except Exception:
            return await update.effective_message.reply_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    return await update.effective_message.reply_text(text, reply_markup=reply_markup, parse_mode=parse_mode)


# ---------------------------------------------------------------------------
# Button router
# ---------------------------------------------------------------------------
async def khalid_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data
    if data == "khalid_home":
        await khalid_start(update, context)
    elif data == "khalid_buy":
        await khalid.reply_text(update, "🛒 *Choose your panel type:*\n🐍 Python · 🟢 Node.js", reply_markup=khalid_type_buttons())
    elif data == "khalid_type_python":
        await khalid.reply_text(update, "🐍 *Python plans:*\nPick your size:", reply_markup=khalid_plan_buttons("python"))
    elif data == "khalid_type_node":
        await khalid.reply_text(update, "🟢 *Node.js plans:*\nPick your size:", reply_markup=khalid_plan_buttons("node"))
    elif data == "khalid_how":
        await khalid_how(update, context)
    elif data == "khalid_contact":
        await khalid.reply_text(update, f"📞 Reach {cfg.KHALID_BOT_NAME}: {cfg.KHALID_CONTACT}")
    elif data == "khalid_payinfo":
        await khalid_payinfo(update, context)
    elif data.startswith("khalid_plan_"):
        pid = data.split("_")[-1]
        await khalid_begin_order(update, context, pid)
    elif data.startswith("khalid_pay_ps_"):
        oid = data.split("_")[-1]
        await khalid_paystack_start(update, context, oid)
    elif data.startswith("khalid_pay_bank_"):
        oid = data.split("_")[-1]
        await khalid_bank_start(update, context, oid)
    elif data.startswith("khalid_paid_"):
        oid = data.split("_")[-1]
        await khalid_paid(update, context, oid)
    elif data.startswith("khalid_appr_"):
        oid = data.split("_")[-1]
        await khalid_approve(update, context, oid)
    elif data.startswith("khalid_rej_"):
        oid = data.split("_")[-1]
        await khalid_reject(update, context, oid)


async def khalid_how(update, context):
    txt = (
        "🚀 *How it works*\n\n"
        "1️⃣ Pick a plan\n"
        "2️⃣ Pay with Paystack or bank transfer\n"
        "3️⃣ We auto-create your Pterodactyl server\n"
        "4️⃣ Get login details in your DM\n\n"
        "No waiting. No manual setup. Just play."
    )
    await khalid.reply_text(update, txt, reply_markup=InlineKeyboardMarkup(
        [[InlineKeyboardButton("🔙 Back", callback_data="khalid_home")]]))


async def khalid_payinfo(update, context):
    methods = f"🏦 *Bank Transfer*\n{cfg.KHALID_BANK_NAME}\nAcc: {cfg.KHALID_BANK_ACC}\nName: {cfg.KHALID_BANK_HOLDER}"
    if cfg.KHALID_PAYSTACK_ON:
        methods += "\n\n💸 *Paystack* — pay with card, instant."
    await khalid.reply_text(update, methods, reply_markup=InlineKeyboardMarkup(
        [[InlineKeyboardButton("🔙 Back", callback_data="khalid_home")]]))


# ---------------------------------------------------------------------------
# Order flow
# ---------------------------------------------------------------------------
async def khalid_begin_order(update, context, pid):
    plan = khalid_plan_by_id(pid)
    if not plan:
        await khalid.reply_text(update, "Plan not found.")
        return
    oid = khalid_order_id(khalid_uid(update))
    khalid_pending[oid] = {"user_id": khalid_uid(update),
                            "username": update.effective_user.username,
                            "plan": plan, "method": None}
    db.khalid_save_order({
        "order_id": oid, "user_id": khalid_uid(update),
        "username": update.effective_user.username or "",
        "plan_id": plan["id"], "plan_name": plan["name"],
        "amount": plan["price"], "currency": plan["currency"],
        "method": "", "paystack_ref": "", "proof_file_id": "",
        "status": "awaiting_payment", "server_id": 0, "server_pass": "",
        "created_at": datetime.datetime.now().isoformat(),
        "updated_at": datetime.datetime.now().isoformat(),
    })
    txt = (
        f"✅ *{plan['name']} selected*\n\n"
        f"💾 {plan['desc']}\n"
        f"💰 Price: ₦{plan['price']:,}\n\n"
        "Choose how to pay:"
    )
    await khalid.reply_text(update, txt, reply_markup=khalid_method_buttons(oid))


async def khalid_paystack_start(update, context, oid):
    order = db.khalid_get_order(oid)
    if not order:
        await khalid.reply_text(update, "Order expired. Start again.")
        return
    plan = khalid_plan_by_id(order["plan_id"])
    email = f"{oid.lower()}@khalidhost.temp"
    ref = oid
    res = await khalid_paystack_init(email, plan["price"] * 100, ref)
    if not res or not res.get("status"):
        await khalid.reply_text(update, "Paystack unavailable. Use bank transfer.")
        return
    db.khalid_update_order(oid, method="paystack", paystack_ref=ref)
    auth_url = res["data"]["authorization_url"]
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("🌐 Pay Now", url=auth_url),
        InlineKeyboardButton("✅ I've Paid", callback_data=f"khalid_paid_{oid}"),
    ], [InlineKeyboardButton("🔙 Cancel", callback_data="khalid_home")]])
    await khalid.reply_text(update,
        f"💸 *Paystack checkout*\n\n₦{plan['price']:,}\nOpen the link, pay, then tap *I've Paid*.",
        reply_markup=kb)


async def khalid_bank_start(update, context, oid):
    order = db.khalid_get_order(oid)
    if not order:
        await khalid.reply_text(update, "Order expired. Start again.")
        return
    db.khalid_update_order(oid, method="bank")
    txt = (
        f"🏦 *Bank Transfer*\n\n"
        f"Amount: ₦{order['amount']:,}\n"
        f"Bank: {cfg.KHALID_BANK_NAME}\n"
        f"Account: `{cfg.KHALID_BANK_ACC}`\n"
        f"Name: {cfg.KHALID_BANK_HOLDER}\n\n"
        f"Order: `{oid}`\n\n"
        "Send a screenshot of the transfer as proof 📸"
    )
    await khalid.reply_text(update, txt, parse_mode="Markdown")
    context.user_data["khalid_proof_for"] = oid


async def khalid_paid(update, context, oid):
    order = db.khalid_get_order(oid)
    if not order:
        await khalid.reply_text(update, "Order not found.")
        return
    if order["method"] == "paystack":
        res = await khalid_paystack_verify(order["paystack_ref"])
        if not res or res.get("data", {}).get("status") != "success":
            await khalid.reply_text(update, "Payment not confirmed yet. Wait a moment and tap again.")
            return
    # confirmed -> notify owner for approval (no auto-provision)
    db.khalid_update_order(oid, status="pending_review")
    await khalid.reply_text(
        update, "✅ *Payment confirmed!* Khalid will review your order and create your server shortly. ⏳")
    await khalid_notify_owner(order, context)


async def khalid_proof_handler(update, context):
    oid = context.user_data.get("khalid_proof_for")
    if not oid:
        return
    photo = update.message.photo[-1].file_id
    order = db.khalid_get_order(oid)
    db.khalid_update_order(oid, proof_file_id=photo, status="pending_review")
    await update.message.reply_text("📸 Proof received! Khalid will review it. You'll get your server once approved. ⏳")
    await khalid_notify_owner(order, context, photo=photo)


async def khalid_notify_owner(order, context, photo=None):
    """Ping the owner (you) with Approve/Reject buttons for any order."""
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Approve", callback_data=f"khalid_appr_{order['order_id']}"),
        InlineKeyboardButton("❌ Reject", callback_data=f"khalid_rej_{order['order_id']}"),
    ]])
    cap = (f"🧾 *New order — needs approval*\n"
           f"Order: `{order['order_id']}`\n"
           f"User: {order['username']} (`{order['user_id']}`)\n"
           f"Plan: {order['plan_name']} · ₦{order['amount']:,}\n"
           f"Method: {order['method'] or 'n/a'}\n\n"
           f"Approve to create the server, or Reject to cancel.")
    try:
        if photo:
            await context.bot.send_photo(
                chat_id=cfg.KHALID_OWNER_ID, photo=photo, caption=cap,
                parse_mode="Markdown", reply_markup=kb)
        else:
            await context.bot.send_message(
                chat_id=cfg.KHALID_OWNER_ID, text=cap,
                parse_mode="Markdown", reply_markup=kb)
    except Exception as e:
        khalid_log.warning("owner notify failed: %s", e)


async def khalid_start_details(update, context, oid):
    order = db.khalid_get_order(oid)
    if not order:
        return
    khalid_await_details[khalid_uid(update)] = {"oid": oid, "step": "username", "username": "", "email": ""}
    db.khalid_update_order(oid, status="awaiting_details")
    await khalid.reply_text(
        "✅ *Payment confirmed!* Now set up your panel login.\n\n"
        "1️⃣ Send your desired **panel username** (letters/numbers, no spaces):")


async def khalid_details_handler(update, context):
    uid = khalid_uid(update)
    st = khalid_await_details.get(uid)
    if not st:
        return
    text = update.message.text.strip()
    step = st["step"]
    if step == "username":
        if not text.replace("_", "").isalnum() or len(text) < 3:
            await update.message.reply_text("❌ Username must be 3+ chars, letters/numbers only. Try again:")
            return
        st["username"] = text
        st["step"] = "email"
        await update.message.reply_text("2️⃣ Now send your **email** (for panel login):")
    elif step == "email":
        if "@" not in text or "." not in text:
            await update.message.reply_text("❌ That doesn't look like an email. Send a valid email:")
            return
        st["email"] = text
        st["step"] = "password"
        await update.message.reply_text("3️⃣ Send a **6-digit password** for your panel:")
    elif step == "password":
        if not (text.isdigit() and len(text) == 6):
            await update.message.reply_text("❌ Password must be exactly 6 digits. Try again:")
            return
        st["password"] = text
        oid = st["oid"]
        del khalid_await_details[uid]
        await khalid_provision(update, context, db.khalid_get_order(oid), panel=st)


async def khalid_approve(update, context, oid):
    """Owner taps Approve on a bank proof -> start collecting panel details from buyer."""
    if not khalid_is_owner(update):
        return
    order = db.khalid_get_order(oid)
    if not order:
        await khalid.reply_text(update, "Order not found.")
        return
    db.khalid_update_order(oid, status="approved")
    await khalid.reply_text(update, f"✅ Approved `{oid}`. Asking the buyer for panel details…")
    # tell the buyer to send their panel login details
    try:
        await context.bot.send_message(
            chat_id=order["user_id"],
            text="✅ *Payment approved!* Now set up your panel login.\n\n"
                 "1️⃣ Send your desired **panel username** (letters/numbers, no spaces):")
        khalid_await_details[order["user_id"]] = {
            "oid": oid, "step": "username", "username": "", "email": ""}
        # also mirror into owner's view so the buyer's messages route correctly
        context.dispatcher  # noop to keep linter calm
    except Exception as e:
        khalid_log.warning("notify buyer failed: %s", e)


async def khalid_reject(update, context, oid):
    """Owner taps Reject on a bank proof -> cancel the order."""
    if not khalid_is_owner(update):
        return
    order = db.khalid_get_order(oid)
    if not order:
        await khalid.reply_text(update, "Order not found.")
        return
    db.khalid_update_order(oid, status="rejected")
    await khalid.reply_text(update, f"❌ Rejected `{oid}`.")
    try:
        await context.bot.send_message(
            chat_id=order["user_id"],
            text="❌ Your payment proof was rejected. Please contact support or try again.")
    except Exception as e:
        khalid_log.warning("notify buyer failed: %s", e)


# ---------------------------------------------------------------------------
# Provisioning
# ---------------------------------------------------------------------------
async def khalid_provision(update, context, order, panel=None):
    await khalid.reply_text(update, "⏳ Creating your server on the panel…")
    try:
        plan = khalid_plan_by_id(order["plan_id"])
        duration = plan.get("duration_days", cfg.KHALID_DEFAULT_DURATION)
        if panel:
            username = panel["username"]
            email = panel["email"]
            password = panel["password"]
        else:
            username = order["order_id"].lower()
            email = f"{username}@khalidhost.temp"
            password = khalid_gen_password()
        user = await khalid_find_user(email)
        if not user:
            user = await khalid_create_user(email, username, order["username"] or username, password)
        srv = await khalid_create_server(user["id"], plan)
        expires = (datetime.datetime.now() + datetime.timedelta(days=duration)).isoformat()
        db.khalid_update_order(order["order_id"], status="active", server_id=srv["id"],
                                server_pass=password, duration_days=duration, expires_at=expires)
        panel_url = f"{cfg.KHALID_PTERO_URL}/server/{srv['uuid']}"
        exp_str = expires[:10]
        txt = (
            f"🎉 *Your server is live!*\n\n"
            f"Plan: {plan['name']}\n"
            f"Server ID: `{srv['id']}`\n"
            f"Panel: {panel_url}\n"
            f"Username: `{khalid_md(username)}`\n"
            f"Password: `{khalid_md(password)}`\n"
            f"⏳ Expires: {exp_str} ({duration} days)\n\n"
            f"Login, upload your files, and play. 🚀"
        )
        await khalid.reply_text(update, txt)
    except Exception as e:
        khalid_log.error("provision failed for %s: %s", order["order_id"], e)
        await khalid.reply_text(update, "⚠️ Server creation hit an error. Khalid will fix it manually.")


async def khalid_provision_from_order(update, context, oid):
    order = db.khalid_get_order(oid)
    if order:
        await khalid_provision(update, context, order)


# ---------------------------------------------------------------------------
# Owner commands
# ---------------------------------------------------------------------------
async def khalid_orders_cmd(update, context):
    if not khalid_is_owner(update):
        return
    orders = db.khalid_list_orders()
    if not orders:
        await update.message.reply_text("No orders yet.")
        return
    lines = ["📋 *Recent Orders*"]
    for o in orders[:15]:
        lines.append(f"`{o['order_id']}` {o['plan_name']} ₦{o['amount']} — {o['status']}")
    await update.message.reply_text("\n".join(lines))


async def khalid_stats_cmd(update, context):
    if not khalid_is_owner(update):
        return
    orders = db.khalid_list_orders()
    active = sum(1 for o in orders if o["status"] == "active")
    paid = sum(o["amount"] for o in orders if o["status"] == "active")
    await update.message.reply_text(
        f"📊 *Stats*\nOrders: {len(orders)}\nActive: {active}\nRevenue: ₦{paid:,}")


async def khalid_free_cmd(update, context):
    """Owner-only: create a free panel server for a user (or yourself)."""
    if not khalid_is_owner(update):
        return
    args = context.args
    if not args:
        await update.message.reply_text(
            "🆓 *Free Panel*\nUsage: `/free <plan_id> [user_id]`\n"
            "Plans: " + ", ".join(p["id"] for p in KHALID_PLANS) +
            "\nIf no user_id, it's created for you.")
        return
    pid = args[0]
    plan = khalid_plan_by_id(pid)
    if not plan:
        await update.message.reply_text("Unknown plan. Use: " + ", ".join(p["id"] for p in KHALID_PLANS))
        return
    target = int(args[1]) if len(args) > 1 else khalid_uid(update)
    oid = "FREE" + datetime.datetime.now().strftime("%Y%m%d") + "".join(
        secrets.choice(string.digits) for _ in range(4)) + str(target % 1000)
    db.khalid_save_order({
        "order_id": oid, "user_id": target,
        "username": update.effective_user.username or "",
        "plan_id": plan["id"], "plan_name": plan["name"],
        "amount": 0, "currency": plan["currency"],
        "method": "free", "paystack_ref": "", "proof_file_id": "",
        "status": "pending_review", "server_id": 0, "server_pass": "",
        "created_at": datetime.datetime.now().isoformat(),
        "updated_at": datetime.datetime.now().isoformat(),
    })
    order = db.khalid_get_order(oid)
    await update.message.reply_text(f"🆓 Free `{plan['name']}` order for `{target}` created — pending your approval.")
    await khalid_notify_owner(order, context)


async def khalid_del_cmd(update, context):
    """Owner-only: delete a server by its Pterodactyl server id."""
    if not khalid_is_owner(update):
        return
    if not context.args:
        await update.message.reply_text("🗑 *Delete Server*\nUsage: `/del <server_id>`")
        return
    try:
        sid = int(context.args[0])
    except ValueError:
        await update.message.reply_text("Server id must be a number.")
        return
    await update.message.reply_text(f"🗑 Deleting server `{sid}`…")
    try:
        await khalid_delete_server(sid)
        db.khalid_update_order_by_server(sid, status="deleted")
        await update.message.reply_text(f"✅ Server `{sid}` deleted from the panel.")
    except Exception as e:
        await update.message.reply_text("⚠️ Delete failed: " + str(e)[:200])


async def khalid_setprice_cmd(update, context):
    """Owner-only: change a plan's price and persist it."""
    if not khalid_is_owner(update):
        return
    if len(context.args) < 2:
        await update.message.reply_text("💰 *Set Price*\nUsage: `/setprice <plan_id> <amount>`\nPlans: " +
                                        ", ".join(p["id"] for p in KHALID_PLANS))
        return
    pid = context.args[0]
    try:
        amount = int(context.args[1])
    except ValueError:
        await update.message.reply_text("Amount must be a number.")
        return
    plan = khalid_plan_by_id(pid)
    if not plan:
        await update.message.reply_text("Unknown plan. Use: " + ", ".join(p["id"] for p in KHALID_PLANS))
        return
    # update in-memory + persist to khalid_plans.json
    plan["price"] = amount
    khalid_save_plans()
    await update.message.reply_text(f"✅ `{plan['name']}` price set to ₦{amount:,}")


async def khalid_owner_cmd(update, context):
    """Owner-only: shows every owner command."""
    if not khalid_is_owner(update):
        return
    txt = (
        "👑 *Khalid Owner Panel*\n\n"
        "`/addplan <python|node> <name> <ram_gb> <price>` — add a plan\n"
        "`/editplan <id> <field> <value>` — edit a plan (name/price/ram/disk/cpu/duration)\n"
        "`/free <plan_id> [user_id]` — create a free server\n"
        "`/del <server_id>` — delete a server\n"
        "`/setprice <plan_id> <amount>` — change a plan price\n"
        "`/setduration <days>` — default panel lifespan\n"
        "`/orders` — recent orders\n"
        "`/stats` — sales stats\n\n"
        f"Owner ID: `{cfg.KHALID_OWNER_ID}`\n"
        f"Default duration: {cfg.KHALID_DEFAULT_DURATION} days"
    )
    await update.message.reply_text(txt)


async def khalid_setduration_cmd(update, context):
    """Owner-only: set the default panel lifespan in days."""
    if not khalid_is_owner(update):
        return
    if not context.args:
        await update.message.reply_text(
            f"⏳ *Set Duration*\nUsage: `/setduration <days>`\nCurrent: {cfg.KHALID_DEFAULT_DURATION} days")
        return
    try:
        days = int(context.args[0])
    except ValueError:
        await update.message.reply_text("Days must be a number.")
        return
    # update in-memory config so new orders pick it up
    cfg.KHALID_DEFAULT_DURATION = days
    await update.message.reply_text(f"✅ Default panel duration set to {days} days.")


PLAN_TYPES = {
    "python": {"egg_id": 15, "docker_image": "ghcr.io/pterodactyl/yolks:python_3.9",
               "startup": "if [[ -d .git ]] && [[ \"{{AUTO_UPDATE}}\" == \"1\" ]]; then git pull; fi; if [[ ! -z {{PIP_INSTALL}} ]] && [[ {{PIP_INSTALL}} == \"1\" ]]; then if [[ -f requirements.txt ]]; then pip install -U -r requirements.txt; fi; fi; python {{STARTUP_FILE}}"},
    "node": {"egg_id": 16, "docker_image": "ghcr.io/pterodactyl/yolks:nodejs_20",
             "startup": "if [[ -d .git ]] && [[ \"{{AUTO_UPDATE}}\" == \"1\" ]]; then git pull; fi; if [[ ! -z {{NPM_INSTALL}} ]] && [[ {{NPM_INSTALL}} == \"1\" ]]; then npm install; fi; node {{STARTUP_FILE}}"},
}


async def khalid_addplan_cmd(update, context):
    """Owner-only: add a plan. /addplan <python|node> <name> <ram_gb> <price>"""
    if not khalid_is_owner(update):
        return
    args = context.args
    if len(args) < 4:
        await update.message.reply_text(
            "➕ *Add Plan*\nUsage: `/addplan <python|node> <name> <ram_gb> <price>`\n"
            "Example: `/addplan python MyPlan 2 2000`")
        return
    ptype = args[0].lower()
    if ptype not in PLAN_TYPES:
        await update.message.reply_text("Type must be `python` or `node`.")
        return
    name = args[1]
    try:
        ram = int(args[2])
        price = int(args[3])
    except ValueError:
        await update.message.reply_text("RAM and price must be numbers.")
        return
    pid = (ptype + str(ram))
    if khalid_plan_by_id(pid):
        await update.message.reply_text(f"Plan id `{pid}` already exists. Use /editplan.")
        return
    meta = PLAN_TYPES[ptype]
    # storage = ram (your rule: 1gb ram = 1gb storage). cpu scales with ram.
    disk = ram * 1024
    mem = ram * 1024
    cpu = ram * 100
    plan = {
        "id": pid, "name": name, "type": ptype,
        "price": price, "currency": "NGN",
        "desc": f"{name} · {ram} GB RAM · {ram} GB SSD",
        "egg_id": meta["egg_id"], "docker_image": meta["docker_image"],
        "startup": meta["startup"],
        "memory": mem, "disk": disk, "cpu": cpu, "duration_days": cfg.KHALID_DEFAULT_DURATION,
    }
    KHALID_PLANS.append(plan)
    khalid_save_plans()
    await update.message.reply_text(
        f"✅ Added plan `{pid}`: {name} · {ram}GB · ₦{price:,}\n"
        f"Storage auto-set to {ram}GB (1GB ram = 1GB storage).")


async def khalid_editplan_cmd(update, context):
    """Owner-only: edit a plan field. /editplan <id> <field> <value>"""
    if not khalid_is_owner(update):
        return
    args = context.args
    if len(args) < 3:
        await update.message.reply_text(
            "✏️ *Edit Plan*\nUsage: `/editplan <id> <field> <value>`\n"
            "Fields: name, price, ram, disk, cpu, duration\n"
            "Example: `/editplan py2 price 2500`")
        return
    pid = args[0]
    field = args[1].lower()
    val = args[2]
    plan = khalid_plan_by_id(pid)
    if not plan:
        await update.message.reply_text("Unknown plan id. Use /owner or /stats to see plans.")
        return
    if field == "name":
        plan["name"] = val
        plan["desc"] = f"{val} · {plan['memory']//1024} GB RAM · {plan['disk']//1024} GB SSD"
    elif field == "price":
        try:
            plan["price"] = int(val)
        except ValueError:
            await update.message.reply_text("Price must be a number.")
            return
    elif field == "ram":
        try:
            ram = int(val)
        except ValueError:
            await update.message.reply_text("RAM must be a number.")
            return
        plan["memory"] = ram * 1024
        plan["disk"] = ram * 1024
        plan["cpu"] = ram * 100
        plan["desc"] = f"{plan['name']} · {ram} GB RAM · {ram} GB SSD"
    elif field == "disk":
        try:
            plan["disk"] = int(val) * 1024
        except ValueError:
            await update.message.reply_text("Disk must be a number (GB).")
            return
    elif field == "cpu":
        try:
            plan["cpu"] = int(val)
        except ValueError:
            await update.message.reply_text("CPU must be a number.")
            return
    elif field == "duration":
        try:
            plan["duration_days"] = int(val)
        except ValueError:
            await update.message.reply_text("Duration must be a number (days).")
            return
    else:
        await update.message.reply_text("Unknown field. Use: name, price, ram, disk, cpu, duration")
        return
    khalid_save_plans()
    await update.message.reply_text(f"✅ Updated `{pid}`: {plan['name']} · ₦{plan['price']:,}")


def khalid_save_plans():
    with open(cfg.KHALID_DATA_DIR + "/khalid_plans.json", "w") as f:
        json.dump({"plans": KHALID_PLANS}, f, indent=2)


def khalid_main():
    db.khalid_init_db()
    app = Application.builder().token(cfg.KHALID_BOT_TOKEN).build()
    # make a friendly "khalid" object for replies
    global khalid
    khalid = _KhalidReply(app)
    app.add_handler(CommandHandler("start", khalid_start))
    app.add_handler(CommandHandler("owner", khalid_owner_cmd))
    app.add_handler(CommandHandler("orders", khalid_orders_cmd))
    app.add_handler(CommandHandler("stats", khalid_stats_cmd))
    app.add_handler(CommandHandler("free", khalid_free_cmd))
    app.add_handler(CommandHandler("del", khalid_del_cmd))
    app.add_handler(CommandHandler("setprice", khalid_setprice_cmd))
    app.add_handler(CommandHandler("setduration", khalid_setduration_cmd))
    app.add_handler(CommandHandler("addplan", khalid_addplan_cmd))
    app.add_handler(CommandHandler("editplan", khalid_editplan_cmd))
    app.add_handler(CallbackQueryHandler(khalid_button))
    app.add_handler(MessageHandler(filters.PHOTO & ~filters.COMMAND, khalid_proof_handler))
    # panel-detail collection (plain text, only while a user is mid-flow)
    class _KhalidAwaitFilter(filters.BaseFilter):
        async def filter(self, update):
            return update.effective_user and update.effective_user.id in khalid_await_details
    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE & _KhalidAwaitFilter(),
        khalid_details_handler))
    khalid_log.info("Khalid's bot started")
    app.add_error_handler(khalid_error_handler)
    # check for expired panels every hour
    app.job_queue.run_repeating(khalid_expiry_job, interval=3600, first=60)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


async def khalid_error_handler(update, context):
    khalid_log.warning("update error: %s", context.error)


async def khalid_expiry_job(context):
    """Suspend panels whose duration has elapsed."""
    for o in db.khalid_expired():
        sid = o.get("server_id")
        if not sid:
            continue
        try:
            await khalid_suspend_server(sid)
            db.khalid_update_order(o["order_id"], status="expired")
            khalid_log.info("suspended expired server %s (order %s)", sid, o["order_id"])
            try:
                await context.bot.send_message(
                    chat_id=o["user_id"],
                    text=f"⏳ Your `{o['plan_name']}` server has expired. Renew to keep playing!")
            except Exception:
                pass
        except Exception as e:
            khalid_log.warning("expiry suspend failed %s: %s", sid, e)


class _KhalidReply:
    """Wraps replies so calls read like `khalid.reply_text(...)` / `khalid.send_message(...)`."""
    def __init__(self, app):
        self.app = app

    async def reply_text(self, update, text, reply_markup=None, parse_mode="Markdown"):
        q = update.callback_query
        meth = None
        if q:
            await q.answer()
            meth = q.edit_message_text
        else:
            meth = update.effective_message.reply_text
        try:
            return await meth(text=text, reply_markup=reply_markup, parse_mode=parse_mode)
        except Exception:
            # Markdown parse failure (user input with special chars) -> plain text
            try:
                return await meth(text=text, reply_markup=reply_markup, parse_mode=None)
            except Exception as e:
                khalid_log.warning("reply failed: %s", e)

    async def send_message(self, chat_id, text, reply_markup=None, parse_mode="Markdown"):
        try:
            return await self.app.bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup, parse_mode=parse_mode)
        except Exception:
            return await self.app.bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup, parse_mode=None)


if __name__ == "__main__":
    khalid_main()
