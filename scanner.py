import os
import requests
from datetime import datetime, timezone

# Telegram Settings
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

# Tabdeal API
TABDEAL_API = "https://api1.tabdeal.org/r/api/v1/exchangeInfo"

TIMEOUT = 30


def send_telegram(message):
    if not TOKEN or not CHAT_ID:
        raise ValueError("Telegram secrets are missing!")

    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    response = requests.post(
        url,
        data={
            "chat_id": CHAT_ID,
            "text": message
        },
        timeout=20
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError("Telegram message failed")


def get_markets():
    print("Connecting to Tabdeal...")

    response = requests.get(
        TABDEAL_API,
        timeout=TIMEOUT,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    response.raise_for_status()

    data = response.json()

    # Fix: API may return a list or dictionary
    if isinstance(data, list):
        markets = data

    elif isinstance(data, dict):
        markets = (
            data.get("symbols")
            or data.get("data")
            or data.get("result")
            or []
        )

    else:
        raise ValueError("Unexpected API response format")

    # Handle nested market data
    if isinstance(markets, dict):
        markets = markets.get("symbols", [])

    if not isinstance(markets, list):
        raise ValueError("Markets data is not a list")

    return markets


def scan():

    markets = get_markets()

    active = []

    for item in markets:

        if not isinstance(item, dict):
            continue

        status = str(item.get("status", "")).upper()

        symbol = (
            item.get("symbol")
            or item.get("market")
            or item.get("pair")
        )

        if not symbol:
            continue

        if status in ("TRADING", "ACTIVE", "ENABLED", ""):
            active.append(item)

    print("Markets found:", len(markets))
    print("Active markets:", len(active))

    if not active:
        raise RuntimeError("No active markets found")

    # Show market names
    names = []

    for item in active[:30]:

        symbol = (
            item.get("symbol")
            or item.get("market")
            or item.get("pair")
        )

        names.append(str(symbol))

    message = (
        "🤖 ربات تحلیل ارز دیجیتال\n\n"
        "✅ اتصال به صرافی تبدیل موفق بود\n\n"
        f"📊 تعداد کل بازارها: {len(markets)}\n"
        f"🟢 بازارهای فعال: {len(active)}\n\n"
        "📌 تعدادی از بازارهای فعال:\n"
        + "\n".join(names)
        + "\n\n"
        f"🕒 زمان بررسی: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC\n\n"
        "✅ مرحله دریافت بازارها با موفقیت انجام شد."
    )

    send_telegram(message)

    print(message)


if __name__ == "__main__":

    try:
        scan()

    except Exception as error:

        print("ERROR:", str(error))

        try:
            send_telegram(
                "⚠️ خطا در ربات تحلیل ارز دیجیتال:\n\n"
                + str(error)
            )
        except Exception as telegram_error:
            print("Telegram Error:", str(telegram_error))

        raise
