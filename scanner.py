import os
import requests
from datetime import datetime

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

TABDEAL_API = "https://api1.tabdeal.org/r/api/v1/exchangeInfo"

def send_telegram(message):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    data = {
        "chat_id": CHAT_ID,
        "text": message
    }
    r = requests.post(url, data=data, timeout=20)
    r.raise_for_status()

def scan():
    print("Connecting to Tabdeal...")

    response = requests.get(TABDEAL_API, timeout=30)
    response.raise_for_status()

    data = response.json()

    markets = data.get("symbols", [])

    if not markets:
        markets = data.get("data", [])

    active = [
        item for item in markets
        if item.get("status") == "TRADING"
    ]

    message = (
        "🤖 Crypto Pump Scanner\n\n"
        "✅ اتصال به تبدیل برقرار شد\n"
        f"📊 تعداد بازارهای فعال: {len(active)}\n"
        f"🕒 زمان بررسی: {datetime.utcnow()}\n\n"
        "مرحله اتصال با موفقیت انجام شد."
    )

    send_telegram(message)
    print(message)

if __name__ == "__main__":
    scan()
