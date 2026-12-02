import os
import time
import math
import requests
from datetime import datetime, timezone
from urllib.parse import quote

BASE = "https://api1.tabdeal.org/r/api/v1"
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
INTERVAL = os.getenv("SCAN_INTERVAL", "5m")
MAX_CANDLES = int(os.getenv("MAX_CANDLES", "120"))
MAX_ANALYZE = int(os.getenv("MAX_ANALYZE", "45"))
MIN_SCORE = int(os.getenv("MIN_SCORE", "70"))
MIN_QUOTE_VOLUME = float(os.getenv("MIN_QUOTE_VOLUME", "0"))
REQUEST_PAUSE = float(os.getenv("REQUEST_PAUSE", "0.12"))
TIMEOUT = 20

session = requests.Session()
session.headers.update({"User-Agent": "Tabdeal-Crypto-Pump-Scanner/6.0"})


def api_get(path, params=None):
    url = f"{BASE}/{path.lstrip('/')}"
    response = session.get(url, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def unwrap_list(payload, keys):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in keys:
            value = payload.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                for nested in keys:
                    if isinstance(value.get(nested), list):
                        return value[nested]
    return []


def get_markets():
    payload = api_get("exchangeInfo")
    rows = unwrap_list(payload, ("symbols", "data", "result", "markets"))
    active = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = row.get("symbol") or row.get("market") or row.get("pair")
        status = str(row.get("status", "")).upper()
        if symbol and status in ("", "TRADING", "ACTIVE", "ENABLED"):
            # Only quote markets in USDT or IRT; both are ranked together.
            quote_asset = str(row.get("quoteAsset", "")).upper()
            if not quote_asset:
                sym = str(symbol).upper()
                quote_asset = "USDT" if sym.endswith("USDT") else ("IRT" if sym.endswith("IRT") else "")
            if quote_asset in ("USDT", "IRT"):
                active.append(str(symbol).upper())
    return list(dict.fromkeys(active))


def get_tickers():
    payload = api_get("ticker/24hr")
    rows = unwrap_list(payload, ("data", "result", "tickers", "symbols"))
    if not rows and isinstance(payload, dict) and (payload.get("symbol") or payload.get("s")):
        rows = [payload]
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = row.get("symbol") or row.get("s")
        if not symbol:
            continue
        try:
            quote_volume = float(row.get("quoteVolume") or row.get("quote_volume") or row.get("q") or 0)
            last_price = float(row.get("lastPrice") or row.get("last") or row.get("price") or row.get("c") or 0)
            change_pct = float(row.get("priceChangePercent") or row.get("price_change_percent") or row.get("P") or 0)
            result[str(symbol).upper()] = {
                "quote_volume": quote_volume,
                "last": last_price,
                "change_pct": change_pct,
            }
        except (TypeError, ValueError):
            continue
    return result


def get_klines(symbol):
    payload = api_get("klines", {"symbol": symbol, "interval": INTERVAL, "limit": MAX_CANDLES})
    rows = unwrap_list(payload, ("data", "result", "klines", "candles"))
    # Some API responses wrap the list one level deeper.
    candles = []
    for row in rows:
        if isinstance(row, (list, tuple)) and len(row) >= 6:
            try:
                candles.append({
                    "open": float(row[1]), "high": float(row[2]),
                    "low": float(row[3]), "close": float(row[4]),
                    "volume": float(row[5])
                })
            except (TypeError, ValueError):
                pass
        elif isinstance(row, dict):
            try:
                candles.append({
                    "open": float(row.get("open") or row.get("o")),
                    "high": float(row.get("high") or row.get("h")),
                    "low": float(row.get("low") or row.get("l")),
                    "close": float(row.get("close") or row.get("c")),
                    "volume": float(row.get("volume") or row.get("v"))
                })
            except (TypeError, ValueError):
                pass
    return candles


def ema(values, period):
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1.0)
    value = sum(values[:period]) / period
    for item in values[period:]:
        value = item * alpha + value * (1.0 - alpha)
    return value


def rsi(values, period=14):
    if len(values) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, len(values)):
        delta = values[i] - values[i - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0
    return 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))


def analyze(symbol, candles, ticker):
    # Exclude the latest still-forming candle when possible.
    if len(candles) >= 30:
        candles = candles[:-1]
    if len(candles) < 55:
        return None

    closes = [c["close"] for c in candles]
    highs = [c["high"] for c in candles]
    lows = [c["low"] for c in candles]
    volumes = [c["volume"] for c in candles]
    price = closes[-1]

    e20, e50 = ema(closes, 20), ema(closes, 50)
    r = rsi(closes)
    if not all(x is not None for x in (e20, e50, r)) or price <= 0:
        return None

    # MACD (12,26,9), calculated from the close series.
    macd_line = []
    for i in range(35, len(closes) + 1):
        segment = closes[:i]
        fast, slow = ema(segment, 12), ema(segment, 26)
        if fast is not None and slow is not None:
            macd_line.append(fast - slow)
    signal_line = ema(macd_line, 9) if len(macd_line) >= 9 else None
    macd_bull = signal_line is not None and macd_line[-1] > signal_line

    avg_vol = sum(volumes[-21:-1]) / 20.0
    vol_ratio = volumes[-1] / avg_vol if avg_vol > 0 else 0
    recent_high = max(highs[-21:-1])
    breakout = price > recent_high
    momentum = (price / closes[-6] - 1.0) * 100 if closes[-6] else 0

    # ATR(14), simple average true range.
    true_ranges = []
    for i in range(1, len(candles)):
        true_ranges.append(max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1])
        ))
    atr = sum(true_ranges[-14:]) / min(14, len(true_ranges)) if true_ranges else price * 0.02
    atr = max(atr, price * 0.003)

    score = 0
    reasons = []
    if price > e20:
        score += 12; reasons.append("قیمت بالاتر از EMA20")
    if e20 > e50:
        score += 15; reasons.append("روند EMA20 بالاتر از EMA50")
    if macd_bull:
        score += 15; reasons.append("MACD صعودی")
    if 50 <= r <= 70:
        score += 12; reasons.append(f"RSI مناسب ({r:.1f})")
    elif 45 <= r < 50:
        score += 6; reasons.append(f"RSI رو به بهبود ({r:.1f})")
    if vol_ratio >= 2.0:
        score += 20; reasons.append(f"حجم {vol_ratio:.1f} برابر میانگین")
    elif vol_ratio >= 1.4:
        score += 12; reasons.append(f"افزایش حجم {vol_ratio:.1f} برابری")
    if breakout:
        score += 15; reasons.append("شکست سقف ۲۰ کندل")
    if momentum >= 1.0:
        score += 8; reasons.append(f"مومنتوم مثبت {momentum:.2f}%")
    elif momentum > 0:
        score += 4; reasons.append("مومنتوم مثبت")

    # Penalize overheated/illiquid conditions.
    if r > 78:
        score -= 15
    if ticker["quote_volume"] < MIN_QUOTE_VOLUME:
        score -= 20
    score = max(0, min(100, score))

    if score < MIN_SCORE:
        return None

    entry = price
    stop = max(price - 1.5 * atr, price * 0.90)
    risk = entry - stop
    if risk <= 0:
        return None

    return {
        "symbol": symbol, "score": score, "entry": entry, "stop": stop,
        "tp1": entry + risk, "tp2": entry + 2 * risk, "tp3": entry + 3 * risk,
        "rsi": r, "volume_ratio": vol_ratio,
        "change_pct": ticker["change_pct"],
        "quote_volume": ticker["quote_volume"],
        "reasons": reasons
    }


def fmt_price(value):
    if value >= 1000:
        return f"{value:,.2f}"
    if value >= 1:
        return f"{value:.5f}".rstrip("0").rstrip(".")
    return f"{value:.8f}".rstrip("0").rstrip(".")


def telegram_send(text, symbol=None):
    if not TOKEN or not CHAT_ID:
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in GitHub Secrets.")
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": text, "disable_web_page_preview": True}
    if symbol:
        # General TradingView symbol search link; it opens the chart/search interface.
        payload["reply_markup"] = {
            "inline_keyboard": [[{
                "text": f"📈 مشاهده نمودار {symbol}",
                "url": f"https://www.tradingview.com/chart/?symbol={quote(symbol)}"
            }]]
        }
    response = session.post(url, json=payload, timeout=TIMEOUT)
    response.raise_for_status()
    data = response.json()
    if not data.get("ok"):
        raise RuntimeError("Telegram rejected the message: " + str(data))


def main():
    print("Connecting to Tabdeal public market data...")
    markets = get_markets()
    tickers = get_tickers()
    print("Eligible markets:", len(markets), "| tickers:", len(tickers))

    candidates = []
    for symbol in markets:
        ticker = tickers.get(symbol)
        if ticker and ticker["last"] > 0 and ticker["quote_volume"] >= MIN_QUOTE_VOLUME:
            candidates.append((symbol, ticker))
    candidates.sort(key=lambda x: x[1]["quote_volume"], reverse=True)
    candidates = candidates[:MAX_ANALYZE]
    print("Analyzing top liquid markets:", len(candidates))

    signals = []
    errors = 0
    for symbol, ticker in candidates:
        try:
            candles = get_klines(symbol)
            signal = analyze(symbol, candles, ticker)
            if signal:
                signals.append(signal)
        except Exception as exc:
            errors += 1
            print("Market skipped:", symbol, str(exc)[:180])
        time.sleep(REQUEST_PAUSE)

    signals.sort(key=lambda x: x["score"], reverse=True)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    if not signals:
        telegram_send(
            "🤖 <b>Tabdeal Crypto Scanner V6</b>\n\n"
            "✅ اسکن بازارها انجام شد.\n"
            f"📊 بازارهای فعال بررسی‌شده: {len(candidates)}\n"
            f"⚠️ خطاهای نمادها: {errors}\n"
            f"🎯 در این نوبت سیگنالی با امتیاز حداقل {MIN_SCORE}/100 پیدا نشد.\n\n"
            f"🕒 {now}\n"
            "این نتیجه به معنی نبود فرصت در کل بازار نیست؛ فقط فیلترهای فعلی سیگنال ندادند."
        )
    else:
        for item in signals[:8]:
            message = (
                f"🚀 <b>سیگنال احتمالی خرید | {item['symbol']}</b>\n"
                f"⭐ قدرت سیگنال: <b>{item['score']}/100</b>\n\n"
                f"🎯 ورود مرجع: <code>{fmt_price(item['entry'])}</code>\n"
                f"🛑 حد ضرر: <code>{fmt_price(item['stop'])}</code>\n"
                f"🥇 هدف ۱: <code>{fmt_price(item['tp1'])}</code>\n"
                f"🥈 هدف ۲: <code>{fmt_price(item['tp2'])}</code>\n"
                f"🥉 هدف ۳: <code>{fmt_price(item['tp3'])}</code>\n\n"
                f"📈 RSI: {item['rsi']:.1f} | حجم نسبت به میانگین: {item['volume_ratio']:.2f}x\n"
                f"📊 تغییر ۲۴ساعته: {item['change_pct']:.2f}%\n"
                f"🔎 دلایل: " + "، ".join(item["reasons"]) + "\n\n"
                f"🕒 {now}\n"
                "⚠️ سیگنال الگوریتمی و احتمالی است؛ قبل از معامله، قیمت و نقدشوندگی را بررسی کنید."
            )
            telegram_send(message, item["symbol"])
            time.sleep(0.4)

    print(f"Finished. Signals: {len(signals)}; errors: {errors}")


if __name__ == "__main__":
    main()
