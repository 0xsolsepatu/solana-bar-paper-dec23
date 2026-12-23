#!/usr/bin/env python3
"""Paper-only Solana hourly bar bot: hello/batch/orders protocol.

Strategy: rank every symbol by a blend of 12-bar and 48-bar momentum,
keep only names whose fast EMA sits above the slow EMA, hold the top
three at roughly 24% of equity each, and leave a name on trend loss,
a 6% stop from average cost, or a 5% trailing give-back from the best
close seen since entry. Cash is a position: in a broad downtrend the
bot holds mostly cash instead of mirroring buy-and-hold.
Guardrails: long only, no leverage, per-symbol weight below the 25%
cap, at most 8 orders per bar, orders only after warmup, a hard
portfolio brake that flattens everything if equity falls 18% from
its peak (inside the 25% max-drawdown guardrail), and a minimum
notional well above the harness floor. Deterministic: no randomness,
no clock, no network, sorted iteration everywhere.
"""
import json
import math
import sys

FAST = 6
SLOW = 18
TOP_N = 3
TARGET_W = 0.24
STOP = 0.06
TRAIL = 0.05
BRAKE = 0.18
REBALANCE_EVERY = 6
MIN_NOTIONAL = 5_000_000  # 5 USDC in micro units
SLIPPAGE_BPS = 55  # harness slips 5bps plus pool impact; cap total drift


def ema(values, span):
    if not values:
        return 0.0
    k = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1.0 - k)
    return out


def momentum(closes, lookback):
    if len(closes) <= lookback or closes[-lookback - 1] <= 0:
        return 0.0
    return closes[-1] / closes[-lookback - 1] - 1.0


class Bot:
    def __init__(self):
        self.scales = {}
        self.qty_scales = {}
        self.warmup = 0
        self.capital = 0
        self.closes = {}
        self.best = {}
        self.peak_equity = 0
        self.bar_count = 0
        self.cooldown = {}
        self.counter = 0

    def on_hello(self, msg):
        for s in msg.get("symbols", []):
            self.scales[s["symbol"]] = int(s.get("price_scale", 6))
            self.qty_scales[s["symbol"]] = int(s.get("qty_scale", 6))
            self.closes[s["symbol"]] = []
        self.warmup = int(msg.get("warmup_bars", 0) or 0)
        self.capital = int(msg.get("capital", {}).get("quote_units", 0) or 0)
        self.peak_equity = self.capital

    def price(self, symbol, raw):
        return int(raw) / (10 ** self.scales.get(symbol, 6))

    def score(self, symbol):
        closes = self.closes.get(symbol, [])
        if len(closes) < SLOW + 2:
            return None
        fast = ema(closes[-FAST * 3:], FAST)
        slow = ema(closes[-SLOW * 3:], SLOW)
        if fast <= slow:
            return None
        vol = 0.0
        rets = [math.log(closes[i] / closes[i - 1]) for i in range(max(1, len(closes) - 24), len(closes)) if closes[i - 1] > 0]
        if rets:
            mean = sum(rets) / len(rets)
            vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))
        raw = 0.65 * momentum(closes, 12) + 0.35 * momentum(closes, 48)
        return raw / (0.01 + vol)

    def order_id(self, symbol, side):
        self.counter += 1
        return f"a{self.bar_count}-{symbol.lower()}-{side}-{self.counter}"

    def on_batch(self, msg):
        seq = msg.get("seq", 0)
        self.bar_count += 1
        latest = {}
        for bar in msg.get("bars", []):
            sym = bar["symbol"]
            close = self.price(sym, bar["c"])
            if close > 0:
                self.closes.setdefault(sym, []).append(close)
                latest[sym] = close
        account = msg.get("account", {})
        cash = int(account.get("cash_quote_units", 0) or 0)
        equity = int(account.get("equity_quote_units", 0) or 0)
        positions = {}
        for pos in account.get("positions", []):
            qty = int(pos.get("qty", 0) or 0)
            if qty > 0:
                positions[pos["symbol"]] = {
                    "qty": qty,
                    "cost": int(pos.get("cost_quote_units", 0) or 0),
                }
        if equity > self.peak_equity:
            self.peak_equity = equity
        orders = []
        if self.bar_count <= self.warmup:
            return {"type": "reply", "seq": seq, "orders": orders}
        # Portfolio brake: flatten well before the 25% drawdown limit.
        if self.peak_equity > 0 and equity < self.peak_equity * (1.0 - BRAKE):
            for sym in sorted(positions):
                orders.append({
                    "side": "sell",
                    "client_id": self.order_id(sym, "sell"),
                    "symbol": sym,
                    "qty": str(positions[sym]["qty"]),
                    "max_slippage_bps": SLIPPAGE_BPS,
                })
            return {"type": "reply", "seq": seq, "orders": orders[:8]}
        ranked = []
        for sym in sorted(self.closes):
            value = self.score(sym)
            if value is not None and value > 0:
                ranked.append((value, sym))
        ranked.sort(key=lambda item: (-item[0], item[1]))
        wanted = [sym for _, sym in ranked[:TOP_N]]
        # Exits first: trend loss, stop, or trailing give-back.
        for sym in sorted(positions):
            closes = self.closes.get(sym, [])
            if not closes:
                continue
            close = closes[-1]
            self.best[sym] = max(self.best.get(sym, close), close)
            qty_units = positions[sym]["qty"] / (10 ** self.qty_scales.get(sym, 6))
            avg_cost = (positions[sym]["cost"] / 1_000_000.0 / qty_units) if qty_units > 0 else 0.0
            stop_hit = avg_cost > 0 and close < avg_cost * (1.0 - STOP)
            trail_hit = self.best[sym] > 0 and close < self.best[sym] * (1.0 - TRAIL) and close > avg_cost
            if sym not in wanted or stop_hit or trail_hit:
                orders.append({
                    "side": "sell",
                    "client_id": self.order_id(sym, "sell"),
                    "symbol": sym,
                    "qty": str(positions[sym]["qty"]),
                    "max_slippage_bps": SLIPPAGE_BPS,
                })
                self.best.pop(sym, None)
                self.cooldown[sym] = self.bar_count + 3
        sold = {o["symbol"] for o in orders}
        # Entries / top-ups toward the target weight, on a rebalance
        # cadence or whenever a wanted name is not held at all.
        held_value = {}
        for sym, pos in positions.items():
            if sym in latest:
                qty_units = pos["qty"] / (10 ** self.qty_scales.get(sym, 6))
                held_value[sym] = qty_units * latest[sym] * 1_000_000.0
        spendable = cash
        for sym in wanted:
            if sym in sold or self.bar_count < self.cooldown.get(sym, 0):
                continue
            target = equity * TARGET_W
            have = held_value.get(sym, 0.0)
            if have > 0 and self.bar_count % REBALANCE_EVERY != 0:
                continue
            need = int(target - have)
            if need < MIN_NOTIONAL:
                continue
            spend = min(need, int(spendable * 0.98))
            if spend < MIN_NOTIONAL:
                continue
            orders.append({
                "side": "buy",
                "client_id": self.order_id(sym, "buy"),
                "symbol": sym,
                "notional_quote_units": str(spend),
                "max_slippage_bps": SLIPPAGE_BPS,
            })
            spendable -= spend
            self.best[sym] = latest.get(sym, 0.0)
        return {"type": "reply", "seq": seq, "orders": orders[:8]}


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        kind = msg.get("type")
        if kind == "hello":
            bot.on_hello(msg)
        elif kind == "batch":
            reply = bot.on_batch(msg)
            out.write(json.dumps(reply, separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    main()
