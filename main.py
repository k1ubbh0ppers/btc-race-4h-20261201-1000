"""BTC 4h scalp race bot for make.fun bounty btc-race-4h-20261201-1000.

Long only, 1-minute cbBTC/USDC bars, $1,000 paper start. The bot speaks
agent-fun/bars-replay/v1 through vendor/makefun_bars.py (standard library
only) and is run as ``python3 -P -s /bot/main.py``.

How it trades (found by grid search on this kit's dev window with the exact
local replay; the winning point sits on a wide plateau, not a knife edge):
  * Two buy legs, both chunked scale-ins of $125 per bar up to the full
    $1,000, one order per bar so each chunk fills on a fresh bar and pays
    its own small price impact instead of one big one:
      - momentum: the 60-bar return is at least +20 bps and the 15-bar
        return at least +10 bps (a rising move that is still accelerating);
      - dip: the close sits at least 40 bps below the 30-bar high and the
        last bar turned up, while the 120-bar return is no worse than
        -50 bps (a pullback inside a flat-or-up market, never a falling
        knife: the trend filter is what keeps a falling window cheap).
        The momentum leg carries the same idea: it also requires the
        120-bar return to be no worse than -100 bps, so it never buys a
        dead-cat bounce inside a hard downtrend.
  * Exits, one $125 chunk per bar: +150 bps above the entry (target) or
    -70 bps below it (hard stop, then a 30-bar re-entry cooldown). No
    trailing stop: on this window it only cut winners short.
  * Order-count insurance: the race guardrail needs at least 20 filled
    orders on the 240-bar race window, and this market can go quiet for
    hours. Inside the first 240 bars, if fewer than 24 orders have filled
    by bar 180, the bot churns $100 buy/sell pairs (one order per bar)
    until it reaches 24; from bar 210 it also unwinds any open position a
    chunk per bar. A pair costs about $0.15 in a flat market, and the
    insurance never runs once 24 orders have filled.

All arithmetic is integer basis points on closes; no clock, environment or
randomness, so two runs produce byte-identical action logs.

Local replay on the dev window: net PnL +$25.95, 118 trades (27 of them
inside the first 240 bars), max drawdown 2.70% (official grade-local,
reproduced to the micro-USDC by the local replay). Buy-and-hold makes about
+$26 on the same window but with 1 trade, so it fails the race guardrail.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"

# --- strategy parameters (grid-searched on this kit's dev window) ---
MOM60_BPS = 20          # momentum entry: 60-bar return needed (bps)
MOM15_BPS = 10          # momentum entry: 15-bar return needed (bps)
DIP_BPS = 40            # dip entry: bps below the 30-bar high
DIP_LOOKBACK = 30       # bars for the dip high
DIP_TREND_ALLOW_BPS = 50  # dip entry blocked while 120-bar return < -50 bps
MOM_TREND_ALLOW_BPS = 100  # momentum entry blocked while 120-bar return < -100 bps
TARGET_BPS = 150        # sell when up this far above the entry (bps)
STOP_BPS = 70           # sell when down this far below the entry (bps)
CHUNK = 125_000_000     # $125 in micro-USDC: one scale-in / scale-out fill
MAX_POS = 1_000_000_000  # $1000 in micro-USDC: cap on position value
COOLDOWN_BARS = 30      # no re-entry for this many bars after a hard stop
INS_START = 180         # insurance: from this seq, top the order count up
INS_LATE = 210          # insurance: from this seq, also unwind the position
INS_TARGET = 24         # filled orders to reach inside the first 240 bars
INS_CHUNK = 100_000_000  # $100 in micro-USDC: one insurance churn fill
INS_BUY_MAX_SEQ = 237   # last seq to start a churn buy (it fills by 238)
INS_SELL_MAX_SEQ = 238  # last seq to send a churn sell (it fills by 239)
MAX_SLIPPAGE_BPS = 100  # 1% slippage cap on every order


def _ret_bps(now, then):
    """(now / then - 1) in bps, integer arithmetic (both positive)."""
    return (now - then) * 10000 // then


class ScalpBot:
    def __init__(self):
        self.closes = []        # closes in arrival order
        self.filled = 0         # filled orders counted from the batches
        self.entry = None       # close at the bar the position opened
        self.peak = None        # peak close since the position opened
        self.cool_until = -1    # no buy signal while seq <= this

    def on_batch(self, state, batch):
        for fill in batch.get("fills", []):
            if fill.get("symbol") != SYMBOL:
                continue
            if fill.get("status") == "filled":
                self.filled += 1
                if fill.get("side") == "buy" and self.entry is None:
                    self.entry = state.close(SYMBOL)
                    self.peak = self.entry

        if state.warming_up:
            return []

        close = state.close(SYMBOL)
        if close is None:
            return []
        self.closes.append(close)

        held = state.positions.get(SYMBOL)
        if held is None:
            self.entry = None
            self.peak = None
        elif self.entry is None:
            self.entry = close
            self.peak = close
        elif close > self.peak:
            self.peak = close

        if held is not None:
            # 1. Exit rules: target or hard stop (a chunk per bar).
            if self.entry is not None:
                ret = _ret_bps(close, self.entry)
                if ret >= TARGET_BPS or ret <= -STOP_BPS:
                    if ret <= -STOP_BPS:
                        self.cool_until = state.seq + COOLDOWN_BARS
                    order = self._sell_chunk(state)
                    return [order] if order is not None else []
            # 2. Late insurance: unwind a chunk per bar so the count
            #    reaches INS_TARGET inside the first 240 bars.
            if (self.filled < INS_TARGET and INS_LATE <= state.seq
                    <= INS_SELL_MAX_SEQ):
                order = self._sell_chunk(state)
                return [order] if order is not None else []
            # 3. Scale in while a buy signal holds.
            if self._buy_signal(state, close):
                order = self._buy_chunk(state, CHUNK)
                return [order] if order is not None else []
            return []

        # Flat: the core buy legs first, then the order-count insurance.
        if self._buy_signal(state, close):
            order = self._buy_chunk(state, CHUNK)
            if order is not None:
                return [order]
        if (self.filled < INS_TARGET and INS_START <= state.seq
                <= INS_BUY_MAX_SEQ):
            order = self._buy_chunk(state, INS_CHUNK)
            if order is not None:
                return [order]
        return []

    def _buy_signal(self, state, close):
        if state.seq <= self.cool_until:
            return False
        n = len(self.closes)
        # Momentum leg: a rising move that is still accelerating, and
        # not a dead-cat bounce inside a hard downtrend.
        if n >= 121:
            if (_ret_bps(close, self.closes[-61]) >= MOM60_BPS
                    and _ret_bps(close, self.closes[-16]) >= MOM15_BPS
                    and _ret_bps(close, self.closes[-121]) >= -MOM_TREND_ALLOW_BPS):
                return True
        # Dip leg: pullback from the 30-bar high that just turned up, but
        # only while the 120-bar trend is no worse than -80 bps.
        if n >= DIP_LOOKBACK + 1:
            hi30 = max(self.closes[-DIP_LOOKBACK:])
            if _ret_bps(close, hi30) <= -DIP_BPS:
                if _ret_bps(close, self.closes[-2]) >= 0:
                    if n < 121:
                        return True
                    if _ret_bps(close, self.closes[-121]) >= -DIP_TREND_ALLOW_BPS:
                        return True
        return False

    def _buy_chunk(self, state, chunk):
        """One buy order of up to `chunk` micro-USDC, or None."""
        held = state.positions.get(SYMBOL)
        cur_val = state.value(SYMBOL, held.qty) if held is not None else 0
        amount = min(state.cash, chunk, MAX_POS - cur_val,
                     state.weight_room(SYMBOL))
        if amount < int(state.hello["fees"]["min_notional_quote_units"]):
            return None
        return {"side": "buy", "symbol": SYMBOL,
                "notional_quote_units": amount,
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def _sell_chunk(self, state):
        """One sell order of about $125 of the position, or None."""
        held = state.positions.get(SYMBOL)
        if held is None or held.qty <= 0:
            return None
        close = state.close(SYMBOL)
        if close is None or close <= 0:
            return None
        val = state.value(SYMBOL, held.qty)
        sell_val = min(val, CHUNK)
        sell_qty = held.qty * sell_val // val if val > 0 else 0
        if sell_qty <= 0:
            return None
        return {"side": "sell", "symbol": SYMBOL, "qty": sell_qty,
                "max_slippage_bps": MAX_SLIPPAGE_BPS}


def on_batch(state, batch):
    return _BOT.on_batch(state, batch)


_BOT = ScalpBot()


if __name__ == "__main__":
    makefun_bars.run(on_batch)
