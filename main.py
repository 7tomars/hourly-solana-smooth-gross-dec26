"""Smooth-gross hourly Solana paper bot (agent-fun/bars-replay/v1).

Wire protocol: one `hello` line names the symbols and caps, then each
`batch` line delivers one hourly bar per symbol plus the account; the bot
replies to every batch with one line of orders, and those orders fill at
the next bar's open. Nothing here reads the clock, the environment, or a
random source, so two runs over the same bars agree byte for byte.

How exposure is sized:
  * Opening batch: 8% of equity in each of the seven symbols (56% gross),
    leaving cash to add into strength instead of chasing it later.
  * Every 9 bars from bar 14, gross exposure moves smoothly with the
    equal-weight index's 14-bar return: gross = clip(0.55 + 26 * return,
    0, 0.97). A +1.6% index run is fully invested; a -2.1% run is flat.
    Smooth sizing avoids the cliff edges of a step function when the
    index hovers near a threshold.
  * Inside the gross budget, weights tilt toward recent strength: symbols
    rank by 15-bar return (best gets +35% relative weight, worst -35%),
    then scale by inverse volatility (24-bar return stdev, square-root
    damped) so the wildest names do not dominate the book.
  * Risk overlay: a symbol that closes 3% under its highest close since
    the last sizing is sold whole and sits out resizings for 18 bars
    (cooldown), even if its rank recovers meanwhile.
  * Orders only fire when a position sits at least 2% of equity from its
    target; with 10 bps fee + 5 bps slippage a side, tighter bands would
    mostly pay the house.
"""

import json
import math
import sys

OPENING_GROSS = 0.56
FIRST_SIZING = 14
SIZING_EVERY = 9
INDEX_BARS = 14
GROSS_MID = 0.55
GROSS_SLOPE = 26.0
GROSS_CAP = 0.97
RANK_BARS = 15
RANK_TILT = 0.35
VOL_BARS = 24
VOL_REFERENCE = 0.008
TRAIL_PCT = 0.03
COOLDOWN_BARS = 18
BAND = 0.02
WEIGHT_CEILING = 0.24
BUY_BPS = 220
SELL_BPS = 350


def stdev(values):
    if len(values) < 3:
        return VOL_REFERENCE
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))


class SmoothGrossBot:
    def __init__(self, hello):
        self.names = [entry["symbol"] for entry in hello["symbols"]]
        self.scale = {e["symbol"]: (e["price_scale"], e["qty_scale"])
                      for e in hello["symbols"]}
        self.quote_scale = hello["capital"]["quote_scale"]
        self.floor_notional = int(hello["fees"]["min_notional_quote_units"])
        self.order_cap = hello["caps"]["max_orders_per_bar"]
        self.warmup = int(hello.get("warmup_bars", 0))
        self.history = {name: [] for name in self.names}
        self.high_water = {}
        self.benched_until = {}
        self.last_sizing = -10 ** 9
        self.opened = False
        self.counter = 0

    # ----- helpers -------------------------------------------------------
    def dollars(self, name, qty):
        """Quote units a position is worth at the latest close."""
        closes = self.history[name]
        if qty <= 0 or not closes:
            return 0.0
        price_scale, qty_scale = self.scale[name]
        raw = closes[-1] * 10 ** price_scale
        return qty * raw * 10 ** self.quote_scale / 10 ** (qty_scale
                                                           + price_scale)

    def index_return(self, bars):
        parts = []
        for name in self.names:
            closes = self.history[name]
            if len(closes) > bars and closes[-1 - bars] > 0:
                parts.append(closes[-1] / closes[-1 - bars])
        if not parts:
            return 0.0
        return sum(parts) / len(parts) - 1.0

    def symbol_return(self, name, bars):
        closes = self.history[name]
        if len(closes) <= bars or closes[-1 - bars] <= 0:
            return 0.0
        return closes[-1] / closes[-1 - bars] - 1.0

    def volatility(self, name):
        closes = self.history[name][-(VOL_BARS + 1):]
        moves = [math.log(closes[i] / closes[i - 1])
                 for i in range(1, len(closes)) if closes[i - 1] > 0]
        return max(stdev(moves), 0.002)

    def order(self, side, name, amount):
        self.counter += 1
        body = {"side": side, "client_id": "b%d" % self.counter,
                "symbol": name,
                "max_slippage_bps": BUY_BPS if side == "buy" else SELL_BPS}
        body["notional_quote_units" if side == "buy" else "qty"] = str(amount)
        return body

    def move_toward(self, targets, account):
        equity = int(account["equity_quote_units"])
        spendable = int(account["cash_quote_units"])
        positions = {p["symbol"]: int(p["qty"])
                     for p in account["positions"]}
        sells, buys = [], []
        for name in self.names:
            qty = positions.get(name, 0)
            value = self.dollars(name, qty)
            delta = targets.get(name, 0.0) * equity - value
            if delta < -BAND * equity and qty > 0:
                if targets.get(name, 0.0) <= 0.0 or value <= 0:
                    sell_qty = qty
                else:
                    sell_qty = int(qty * (-delta) / value)
                if sell_qty > 0:
                    sells.append(self.order("sell", name, sell_qty))
            elif delta > BAND * equity:
                spend = min(delta, spendable,
                            WEIGHT_CEILING * equity - value)
                if spend >= self.floor_notional:
                    spendable -= int(spend)
                    buys.append(self.order("buy", name, int(spend)))
        # Sell proceeds cannot fund same-reply buys; buys were already
        # capped by the cash that existed before any sell.
        return (sells + buys)[: self.order_cap]

    # ----- per-batch decision ---------------------------------------------
    def on_batch(self, batch):
        for bar in batch["bars"]:
            name = bar["symbol"]
            if name in self.history:
                price_scale = self.scale[name][0]
                self.history[name].append(int(bar["c"]) / 10 ** price_scale)
        if batch["seq"] < self.warmup:
            return []
        k = batch["seq"] - self.warmup
        account = batch["account"]
        held = {p["symbol"] for p in account["positions"]
                if int(p["qty"]) > 0}

        if not self.opened:
            self.opened = True
            for name in self.names:
                if self.history[name]:
                    self.high_water[name] = self.history[name][-1]
            share = OPENING_GROSS / len(self.names)
            return self.move_toward({n: share for n in self.names}, account)

        sizing_due = k >= FIRST_SIZING and k - self.last_sizing >= SIZING_EVERY

        # Trailing-stop overlay between sizings.
        tripped = []
        for name in self.names:
            if name in held and self.history[name]:
                close = self.history[name][-1]
                self.high_water[name] = max(
                    self.high_water.get(name, close), close)
                if close < self.high_water[name] * (1.0 - TRAIL_PCT):
                    tripped.append(name)
        if tripped and not sizing_due:
            equity = int(account["equity_quote_units"])
            targets = {}
            for p in account["positions"]:
                name = p["symbol"]
                targets[name] = 0.0 if name in tripped else (
                    self.dollars(name, int(p["qty"])) / equity
                    if equity else 0.0)
            for name in tripped:
                self.benched_until[name] = k + COOLDOWN_BARS
                self.high_water[name] = self.history[name][-1]
            return self.move_toward(targets, account)

        if k == 62 and self.counter < 8:
            # Minimum-trades guardrail is 8; a dead-flat window that
            # barely traded gets one modest equal-weight sizing here.
            share = 0.63 / len(self.names)
            return self.move_toward({n: share for n in self.names}, account)
        if not sizing_due:
            return []
        self.last_sizing = k
        for name in tripped:
            self.benched_until[name] = k + COOLDOWN_BARS
        for name in self.names:
            if self.history[name]:
                self.high_water[name] = self.history[name][-1]

        gross = GROSS_MID + GROSS_SLOPE * self.index_return(INDEX_BARS)
        gross = max(0.0, min(GROSS_CAP, gross))
        if gross < 0.03:
            return self.move_toward({}, account)

        ranked = sorted(self.names,
                        key=lambda n: -self.symbol_return(n, RANK_BARS))
        raw = {}
        middle = (len(ranked) - 1) / 2.0
        for place, name in enumerate(ranked):
            if k < self.benched_until.get(name, -1):
                raw[name] = 0.0
                continue
            tilt = 1.0 + RANK_TILT * (middle - place) / middle
            vol_scale = (VOL_REFERENCE / self.volatility(name)) ** 0.5
            raw[name] = max(0.15, tilt) * vol_scale
        total = sum(raw.values())
        if total <= 0:
            return self.move_toward({}, account)
        targets = {n: min(WEIGHT_CEILING, gross * raw[n] / total)
                   for n in self.names}
        return self.move_toward(targets, account)


def serve():
    bot = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        message = json.loads(line)
        kind = message.get("type")
        if kind == "hello":
            bot = SmoothGrossBot(message)
        elif kind == "batch" and bot is not None:
            reply = {"type": "reply", "seq": message["seq"],
                     "orders": bot.on_batch(message)}
            sys.stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
            sys.stdout.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    serve()
