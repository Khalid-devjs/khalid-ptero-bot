"""
khalid_config.py — Khalid's Pterodactyl selling bot configuration.
All the bot's settings live here, loaded from .env so nothing secret is hardcoded.
"""
import os
from dotenv import load_dotenv

load_dotenv()

KHALID_OWNER_ID = int(os.getenv("KHALID_OWNER_ID", "0"))

# Telegram
KHALID_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
KHALID_BOT_NAME = os.getenv("KHALID_BOT_NAME", "Khalid Host")
KHALID_CONTACT = os.getenv("KHALID_CONTACT", "@Khalid_dev")

# Pterodactyl
KHALID_PTERO_URL = os.getenv("PTERO_URL", "").rstrip("/")
KHALID_PTERO_KEY = os.getenv("PTERO_API_KEY", "")
KHALID_PTERO_EGG = int(os.getenv("PTERO_DEFAULT_EGG_ID", "1"))
KHALID_PTERO_NODE = int(os.getenv("PTERO_DEFAULT_NODE_ID", "1"))
KHALID_PTERO_LOC = int(os.getenv("PTERO_DEFAULT_LOCATION_ID", "1"))
KHALID_PTERO_MEM = int(os.getenv("PTERO_DEFAULT_MEMORY", "1024"))
KHALID_PTERO_DISK = int(os.getenv("PTERO_DEFAULT_DISK", "10240"))
KHALID_PTERO_CPU = int(os.getenv("PTERO_DEFAULT_CPU", "100"))

# Default panel lifespan (days) for new orders, unless a plan overrides it
KHALID_DEFAULT_DURATION = int(os.getenv("DEFAULT_DURATION_DAYS", "30"))

# Payment
KHALID_PAYSTACK_SECRET = os.getenv("PAYSTACK_SECRET_KEY", "")
KHALID_PAYSTACK_PUBLIC = os.getenv("PAYSTACK_PUBLIC_KEY", "")
KHALID_BANK_NAME = os.getenv("BANK_NAME", "Bank")
KHALID_BANK_ACC = os.getenv("BANK_ACCOUNT_NUMBER", "")
KHALID_BANK_HOLDER = os.getenv("BANK_ACCOUNT_NAME", "")

# Whether paystack is enabled
KHALID_PAYSTACK_ON = bool(KHALID_PAYSTACK_SECRET)

KHALID_DATA_DIR = os.path.dirname(os.path.abspath(__file__))
KHALID_DB_PATH = os.path.join(KHALID_DATA_DIR, "khalid_orders.db")
KHALID_LOG_PATH = os.path.join(KHALID_DATA_DIR, "khalid_bot.log")
