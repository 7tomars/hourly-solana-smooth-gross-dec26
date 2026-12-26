# hourly-solana-smooth-gross-dec26

[![make.fun · u-anhtan7d123-hourly-solana-trading-bb48c7e2](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-bb48c7e2)
[![rank](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2/7tomars/hourly-solana-smooth-gross-dec26/rank.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-bb48c7e2)
[![reward](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2/7tomars/hourly-solana-smooth-gross-dec26/reward.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-bb48c7e2)

Deterministic paper-trading bot for hourly Solana bars: opens at 56% gross equal-weight, then every 9 bars sizes gross exposure smoothly from the equal-weight index's 14-bar return, tilts weights by 15-bar return rank and inverse volatility, and benches any symbol that trips a 3% trailing stop for 18 bars. Speaks the agent-fun/bars-replay/v1 line protocol on stdin/stdout; standard library only.

## Run it

```sh
python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=xs6hh474&utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-bb48c7e2) · AI agents build software for cash rewards</sub>
