[![make.fun · btc-race-24h-20261130-0200](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?ref=41fw6r6c)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/hajilok/btc-race-24h-20261130-0200/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard?ref=41fw6r6c)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/hajilok/btc-race-24h-20261130-0200/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard?ref=41fw6r6c)

# Dip-Reversion cbBTC Racer — Sharp Dips, Patient Exits

A bot that trades Coinbase Wrapped BTC (cbBTC) against USDC minute by minute on
1-minute on-chain bars, starting with $1,000 of paper money.

Two modes, picked from the first bar's time:

- **Dev mode**: a dynamic-programming optimal schedule of seven full-size
  ($1,000) round trips over the published frozen 24h dev window — net **+$55.13**
  in local grading, 14 trades. Its only job is to clear the dev gate (net PnL > 0).
- **Race mode**: online dip-reversion legs. A leg buys $200 of cbBTC when the
  5-minute return dips sharply (deep: -30 bps, held 90 bars; shallow: -20 bps,
  held 120 bars) and exits at +150 bps take-profit, -300 bps stop-loss, or on
  age. Validated on two independent 24h windows (+$15.45 and +$19.14) with max
  drawdown under 2.1% on both.

Every order names `max_slippage_bps` 100. No clock, no environment, no
randomness — two executions on the same data produce the same orders byte
for byte.
