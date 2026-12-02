# Tabdeal Crypto Pump Scanner V6

A read-only market scanner for Tabdeal spot markets. It ranks both USDT and IRT markets by 24-hour quote volume, analyzes the most liquid candidates, and sends high-scoring setups to Telegram.

## Features
- Public Tabdeal market data only; no trading or withdrawal permissions.
- USDT and IRT spot markets ranked together.
- 5-minute candles, EMA20/EMA50, RSI(14), MACD(12,26,9), volume expansion, breakout and short-term momentum.
- Entry reference, ATR-based stop and 3 risk/reward targets.
- Telegram chart button using TradingView's symbol search.
- GitHub Actions schedule every 5 minutes.

## GitHub Secrets
In repository Settings → Secrets and variables → Actions → New repository secret, add:
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Never put the bot token in source code or commit it to this public repository.

## Install / run locally
```bash
pip install requests
export TELEGRAM_BOT_TOKEN="..."
export TELEGRAM_CHAT_ID="..."
python scanner.py
```

## Configuration
Edit the environment values in `.github/workflows/scan.yml`:
- `MAX_ANALYZE`: number of liquid markets to analyze (default 45).
- `MIN_SCORE`: minimum score to send a signal (default 70).
- `SCAN_INTERVAL`: candle timeframe (default 5m).
- `MAX_CANDLES`: candle history requested per market (default 120).

## Important
- Signals are technical screening results, not guaranteed predictions or financial advice.
- Entry is the last completed candle close at scan time, not an order execution.
- Targets are calculated from ATR-based risk multiples; fees, slippage and spread are not included.
- The scanner analyzes the top markets by quote volume rather than fetching candles for all 1,000+ markets. This reduces API load and favors liquidity.
- Public API response formats can change. Check the GitHub Actions log if the exchange changes its endpoints or response shape.
