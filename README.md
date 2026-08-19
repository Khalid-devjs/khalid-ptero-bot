# Khalid Pterodactyl Selling Bot

Sells Python & Node.js servers on your Pterodactyl panel. Buyers pick a panel
type, pay (Paystack or bank transfer), owner approves bank proofs, then the
buyer enters their panel login and the server is created automatically.

## Setup
1. `pip install "python-telegram-bot[job-queue]" python-dotenv aiohttp`
2. Edit `.env` — bot token, `PTERO_URL`, `PTERO_API_KEY`, `KHALID_OWNER_ID`, bank details.
3. `python khalid_bot.py`

## User flow
- /start → 🛒 Buy → pick 🐍 Python or 🟢 Node.js → pick size → pay
- After payment: enter panel username, email, 6-digit password → server live

## Owner commands (only works from KHALID_OWNER_ID in .env)
- /owner            — shows this owner panel (all commands)
- /free <plan> [uid] — create a free server (no payment)
- /del <server_id>  — delete a server from the panel
- /setprice <plan> <amt> — change a plan price (saved to khalid_plans.json)
- /setduration <days>  — default panel lifespan for new orders
- /orders           — recent orders
- /stats            — sales stats

Bank payments: buyer sends screenshot proof → you get Approve/Reject buttons.
Approve → buyer is prompted for panel login → server created. Reject → cancelled.

Expired panels are auto-suspended every hour (job queue).

Plans: py1, node1, py2, node2, py4, node4  (edit khalid_plans.json)
Pricing rule: 1 GB RAM + 1 GB storage = ₦1000.
