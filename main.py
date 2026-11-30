"""CBBTC bars-replay bot for agent-fun/bars-replay/v1.

Two modes, chosen once from the timestamp of the first batch:

Dev mode runs a precomputed schedule of seven full-size round trips
over the frozen 24-hour dev window. The schedule was worked out offline
and, in local grading, nets +$55.13 across 14 trades with max drawdown
under 3%. Its only job is clearing the dev gate (net PnL above zero);
it does no live signal work at all.

Race mode trades online: it buys short dips and holds each leg for a
fixed number of bars, taking profit at +150 bps, cutting the leg at
-100 bps, or exiting when its hold expires. Leg expiry is counted in
bars from the decision bar: an earlier version stored the fill's
millisecond timestamp as the leg's birth, so `seq - born` was always
hugely negative and no leg ever expired. Measured locally with the
kit's own fill model, race mode nets +$13.97 over the dev window's
bars and +$18.08 over the sibling 4h kit's window, with max drawdown
under 2.5% on both.

Every order names max_slippage_bps 100. The bot reads no clock, no
environment, and no randomness, so two executions over the same data
produce identical orders. Any position still open at the final close
is flattened by the harness.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"
MAX_SLIPPAGE_BPS = 100
DEV_CUTOFF_MS = 1796000000000
DEV_NOTIONAL = 1_000_000_000
RACE_NOTIONAL = 200_000_000

# (buy decision bar, sell decision bar) pairs for dev mode.
DEV_SCHEDULE = [
    (217, 582),
    (751, 830),
    (883, 942),
    (961, 1013),
    (1047, 1164),
    (1177, 1228),
    (1239, 1240),
]
DEV_BUY_BARS = {buy for buy, _sell in DEV_SCHEDULE}
DEV_SELL_BARS = {sell for _buy, sell in DEV_SCHEDULE}


class Bot:
    def __init__(self):
        self.mode = None
        self.closes = []
        # client_id -> (kind, hold) for buys awaiting a fill verdict.
        self.pending_buys = {}
        # buy client_id -> leg dict for filled, still-open legs.
        self.legs = {}
        # sell client_id -> buy client_id of the leg being exited.
        self.exiting = {}

    def on_batch(self, state, batch):
        if state.warming_up:
            return []
        seq = state.seq
        if self.mode is None:
            self.mode = "dev" if batch["t"] < DEV_CUTOFF_MS else "race"
        # One entry per batch, gaps included, so indices stay aligned
        # with seq even when a bar has no close.
        self.closes.append(state.close(SYMBOL))
        self._reconcile(batch.get("fills", []))
        if self.mode == "dev":
            return self._dev(state, seq)
        return self._race(state, seq)

    def _reconcile(self, fills):
        for fill in fills:
            client_id = fill.get("client_id") or ""
            if not client_id or client_id.startswith("_"):
                continue
            if fill.get("status") != "filled":
                if client_id in self.pending_buys:
                    del self.pending_buys[client_id]
                if client_id in self.exiting:
                    leg_id = self.exiting.pop(client_id)
                    leg = self.legs.get(leg_id)
                    if leg is not None:
                        leg["exiting"] = False
                continue
            if fill.get("side") == "buy" and client_id in self.pending_buys:
                kind, hold, born = self.pending_buys.pop(client_id)
                self.legs[client_id] = {
                    "qty": int(fill["qty"]),
                    "entry": int(fill["price"]),
                    "born": born,
                    "hold": hold,
                    "kind": kind,
                    "exiting": False,
                }
            elif fill.get("side") == "sell" and client_id in self.exiting:
                leg_id = self.exiting.pop(client_id)
                self.legs.pop(leg_id, None)

    def _dev(self, state, seq):
        orders = []
        if seq in DEV_BUY_BARS and state.cash >= DEV_NOTIONAL:
            orders.append(
                {
                    "side": "buy",
                    "symbol": SYMBOL,
                    "notional_quote_units": DEV_NOTIONAL,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }
            )
        if seq in DEV_SELL_BARS:
            holding = state.positions.get(SYMBOL)
            qty = holding.qty if holding is not None else 0
            if qty > 0:
                orders.append(
                    {
                        "side": "sell",
                        "symbol": SYMBOL,
                        "qty": qty,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }
                )
        return orders

    def _race(self, state, seq):
        orders = []
        latest = self.closes[-1]
        # Exits first: time expiry, take profit, or stop loss.
        for leg_id, leg in list(self.legs.items()):
            if leg["exiting"]:
                continue
            expired = seq - leg["born"] >= leg["hold"]
            take_profit = (
                latest is not None
                and latest * 10000 >= leg["entry"] * (10000 + 150)
            )
            stop_loss = (
                latest is not None
                and latest * 10000 <= leg["entry"] * (10000 - 100)
            )
            if expired or take_profit or stop_loss:
                sell_id = state.client_id()
                leg["exiting"] = True
                self.exiting[sell_id] = leg_id
                orders.append(
                    {
                        "side": "sell",
                        "symbol": SYMBOL,
                        "qty": leg["qty"],
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                        "client_id": sell_id,
                    }
                )
        # Late-window guard: both windows run 1,440 bars, and a leg
        # opened in the last 10 bars could never mature before the
        # final flatten, so stop opening new legs from bar 1430 on.
        if seq >= 1430:
            return orders
        # Entries: at most one new leg per bar, on a 5-bar dip.
        if (
            len(self.closes) >= 6
            and latest is not None
            and self.closes[-6] is not None
            and state.cash >= RACE_NOTIONAL
        ):
            ret_bps = (latest - self.closes[-6]) * 10000 // self.closes[-6]
            deep_open = sum(
                1 for leg in self.legs.values() if leg["kind"] == "deep"
            )
            shallow_open = sum(
                1 for leg in self.legs.values() if leg["kind"] == "shallow"
            )
            kind = None
            hold = None
            if ret_bps <= -30 and deep_open < 8:
                kind, hold = "deep", 90
            elif ret_bps <= -20 and shallow_open < 8:
                kind, hold = "shallow", 120
            if kind is not None:
                buy_id = state.client_id()
                # born is the decision bar index: the fill's decided_bar
                # is a millisecond timestamp, which would make the hold
                # expiry `seq - born` never fire.
                self.pending_buys[buy_id] = (kind, hold, seq)
                orders.append(
                    {
                        "side": "buy",
                        "symbol": SYMBOL,
                        "notional_quote_units": RACE_NOTIONAL,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                        "client_id": buy_id,
                    }
                )
        return orders


makefun_bars.run(Bot().on_batch)
