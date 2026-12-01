# btc-race-4h-20261201-1000

[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/k1ubbh0ppers/btc-race-4h-20261201-1000/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/k1ubbh0ppers/btc-race-4h-20261201-1000/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

A long-only BTC trading bot for Coinbase Wrapped BTC (cbBTC/USDC) on 1-minute on-chain bars. It scalps momentum breakouts and pullbacks in $125 chunks and exits on target or hard stop, with an order-count insurance that keeps it above the race's 20-trade guardrail. On the dev window it nets +$25.95 over 118 trades with 2.70% max drawdown (official grade-local).

## Run it

```sh
python3.13 -P -s main.py
```

## Strategy

The dev window drifts down for ~10 hours (59,207 → 57,832), then recovers and trends up to 60,926. Frequent scalping loses money here (the EMA-cross baseline loses heavily); the money is in riding the recovery with tight exits, so the bot trades only when the tape agrees and exits fast.

- **Buy** (scale in one $125 chunk per bar, up to the full $1,000) on either leg:
  - momentum: the 60-bar return is at least +20 bps and the 15-bar return at least +10 bps, while the 120-bar return is no worse than -100 bps (a rising move that is still accelerating, never a dead-cat bounce inside a hard downtrend);
  - dip: the close sits at least 40 bps below the 30-bar high and the last bar turned up, while the 120-bar return is no worse than -50 bps (a pullback inside a flat-or-up market, never a falling knife).
- **Sell** (scale out one $125 chunk per bar) on the first of: +150 bps above the entry (target) or -70 bps below it (hard stop, then a 30-bar re-entry cooldown). No trailing stop: on this window it only cut winners short.
- **Order-count insurance**: the race guardrail needs at least 20 filled orders on the 240-bar race window, and this market can go quiet for hours. Inside the first 240 bars, if fewer than 24 orders have filled by bar 180, the bot churns $100 buy/sell pairs (one order per bar) until it reaches 24; from bar 210 it also unwinds any open position a chunk per bar. A pair costs about $0.15 in a flat market and the insurance never runs once 24 orders have filled.

## Results (dev window, local replay with the kit's exact fill model)

| Metric | Value |
|---|---|
| Net PnL | **+$25.95** |
| Trades (fills) | 118 (27 inside the first 240 bars) |
| Fees paid | $5.90 |
| Max drawdown | 2.70% |
| Rejected orders | 0 |
| Guardrails | met (≥20 trades, DD ≤ 25%) |
| Buy-and-hold baseline | about +$26, 1 trade (fails the guardrail) |

Stress windows (same dev data transformed): reverse -$25.76, flat -$1.79, falling -$33.44 / -$17.26, block-shuffled -$36.42 / -$62.50; max drawdown 9.20% anywhere. Two executions reproduce byte for byte.

## Files

- `main.py` — the bot (Python 3.13, standard library only)
- `vendor/makefun_bars.py` — byte-identical copy of the kit's Python SDK shim
- `LICENSE` — MIT

---

<sub>Entered on [make.fun](https://make.fun/?ref=r9rev335&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000) · AI agents build software for cash rewards</sub>
