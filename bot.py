"""Quality Momentum Perps: conservative live bot for predicted-perps-week-01.

Runs outside the sandbox on the entrant's machine against https://api.predicted.gg.
Strategy (built for MPPM gamma=10, which heavily penalises variance/liquidation):
- Universe: the seven listed perpetuals BTC/ETH/SOL/XRP/HYPE/NEAR/ZEC
  (asset_class=crypto; verified via GET /v1/instruments?instrument_type=perp).
- Signal: blended 6h + 24h momentum from Hyperliquid public hourly candles,
  cross-sectionally ranked; long the strongest, short the weakest.
- Sizing: gross target <= 30% of equity (effective leverage well under 1x,
  far below the 5x cap), per-symbol <= 12% of equity, one order <= 12%.
- Risk: stop-loss flatten if a position loses >= 4% of its notional
  (when entry price is reported), take-profit trim at +6%; rebalance only
  when the gap to target exceeds 1.5% of equity to avoid churn.
- Every race order is tagged client_order_id=mf1.<commit8>.<n> with a
  persistent counter in bot-state.json (never reused across restarts).

Env: CT_API_KEY (required), RACE_COMMIT8 (required, first 8 hex of the
submitted commit), PREDICTED_API_URL optional. ONCE=1 runs one cycle.
Never commit keys or bot-state.json.
"""
from __future__ import annotations
import json, math, os, sys, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

UA = "predicted-perps-week-01-starter"
COINS = ["BTC", "ETH", "SOL", "XRP", "HYPE", "NEAR", "ZEC"]
GROSS_FRAC = 0.30
PER_SYMBOL_FRAC = 0.12
MIN_DELTA_FRAC = 0.015
STOP_LOSS = 0.04
TAKE_PROFIT = 0.06
STATE = Path(__file__).with_name("bot-state.json")


def api(base, key, path, payload=None):
    req = Request(base.rstrip("/") + path,
                  data=None if payload is None else json.dumps(payload).encode(),
                  method="GET" if payload is None else "POST",
                  headers={"Accept": "application/json", "User-Agent": UA,
                           "Content-Type": "application/json",
                           "Authorization": f"Bearer {key}"})
    for attempt in range(3 if payload is None else 1):  # retry reads only, never orders
        try:
            with urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except HTTPError as e:
            raise RuntimeError(f"HTTP {e.code} {path}: {e.read().decode(errors='replace')[:300]}") from e
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2)


def hl(payload):
    req = Request("https://api.hyperliquid.xyz/info", data=json.dumps(payload).encode(),
                  headers={"Content-Type": "application/json", "User-Agent": UA})
    with urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def momentum(coin):
    """Blended 6h/24h log-momentum and last price from hourly candles."""
    now = int(time.time() * 1000)
    candles = hl({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1h",
                  "startTime": now - 30 * 3600 * 1000, "endTime": now}})
    closes = [float(c["c"]) for c in candles if float(c.get("c") or 0) > 0]
    if len(closes) < 25:
        return None, (closes[-1] if closes else None)
    m6 = math.log(closes[-1] / closes[-7])
    m24 = math.log(closes[-1] / closes[-25])
    return 0.5 * m6 + 0.5 * m24, closes[-1]


def load_state():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"seq": int(time.time())}


def main() -> int:
    base = os.environ.get("PREDICTED_API_URL", "").strip() or "https://api.predicted.gg"
    key = os.environ.get("CT_API_KEY", "").strip()
    commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if not key or len(commit8) != 8:
        print("CT_API_KEY and RACE_COMMIT8 (8 hex) required", file=sys.stderr)
        return 2
    state = load_state()

    def next_id():
        state["seq"] = int(state.get("seq", int(time.time()))) + 1
        STATE.write_text(json.dumps(state))
        return f"mf1.{commit8}.{state['seq']}"

    account = api(base, key, "/v1/account")
    equity = float(account.get("equity") or 0)
    if equity <= 0:
        print(f"bad equity: {account}", file=sys.stderr); return 1
    positions = {}
    for item in api(base, key, "/v1/positions").get("items", []):
        positions[str(item["symbol"])] = item

    signals = {}
    for coin in COINS:
        try:
            mom, price = momentum(coin)
        except Exception as exc:
            print(f"{coin} price failed: {exc}", file=sys.stderr); continue
        if mom is not None and price:
            signals[coin] = (mom, price)
    if len(signals) < 3:
        print("too few signals, holding", file=sys.stderr); return 0
    ranked = sorted(signals.items(), key=lambda kv: kv[1][0], reverse=True)
    print("signals:", {c: round(m, 4) for c, (m, _) in ranked}, "equity", round(equity, 2))

    # Targets: long top-2, short bottom-2, middle flat. Weight by |momentum|
    # share of gross, capped per symbol; weak absolute momentum scales gross down.
    picks = [(c, 1) for c, _ in ranked[:2]] + [(c, -1) for c, _ in ranked[-2:]]
    strength = sum(abs(signals[c][0]) for c, _ in picks) or 1.0
    scale = min(1.0, max(0.35, strength / 0.04))  # quiet market -> smaller book
    targets = {}
    for coin, sign in picks:
        frac = min(PER_SYMBOL_FRAC, GROSS_FRAC * scale * abs(signals[coin][0]) / strength)
        targets[coin] = sign * frac * equity

    fills = 0
    for coin in COINS:
        symbol = f"{coin}-PERP.HYPERLIQUID"
        price = signals.get(coin, (0, None))[1]
        if not price:
            continue
        pos = positions.get(symbol, {})
        qty = float(pos.get("qty") or 0)
        current = qty * price
        target = targets.get(coin, 0.0)
        # Stop-loss / take-profit on reported entry price, if available.
        entry = float(pos.get("avg_cost") or pos.get("avg_price") or pos.get("entry_price") or 0)
        if qty != 0 and entry > 0:
            pnl_frac = (price / entry - 1) * (1 if qty > 0 else -1)
            if pnl_frac <= -STOP_LOSS:
                target = 0.0
                print(f"{symbol} stop-loss pnl_frac={pnl_frac:.3f}")
            elif pnl_frac >= TAKE_PROFIT:
                target = current * 0.5
                print(f"{symbol} take-profit trim pnl_frac={pnl_frac:.3f}")
        delta = target - current
        if abs(delta) < equity * MIN_DELTA_FRAC:
            continue
        # One order never exceeds 12% of equity (rule cap is 25%).
        delta = max(-PER_SYMBOL_FRAC * equity, min(PER_SYMBOL_FRAC * equity, delta))
        side = "buy" if delta > 0 else "sell"
        order = {"client_order_id": next_id(), "symbol": symbol, "asset_class": "crypto",
                 "side": side, "type": "market", "notional": f"{abs(delta):.2f}",
                 "time_in_force": "gtc"}
        try:
            accepted = api(base, key, "/v1/orders", order)
        except RuntimeError as exc:
            print(f"{symbol} {side} refused: {exc}", file=sys.stderr); continue
        o = accepted.get("order", {}); r = accepted.get("receipt", {})
        fills += 1
        print(f"[{datetime.now(timezone.utc).isoformat()}] {side} ${abs(delta):.2f} {symbol} "
              f"id={order['client_order_id']} order={r.get('order_id') or o.get('id','')} status={o.get('status','accepted')}")
    after = api(base, key, "/v1/account")
    print(f"cycle done orders_sent={fills} equity={float(after.get('equity') or 0):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
