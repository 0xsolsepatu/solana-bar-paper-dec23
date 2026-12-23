# solana-bar-paper-dec23

[![make.fun · u-bryanphan-solana-1h-bar-paper-fa2d5333](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-fa2d5333)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333/0xsolsepatu/solana-bar-paper-dec23/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-fa2d5333)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333/0xsolsepatu/solana-bar-paper-dec23/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-fa2d5333)

Deterministic paper-trading bot for hourly Solana bars. It ranks
symbols by volatility-scaled 12/48-bar momentum, holds the top three
names whose fast EMA is above the slow EMA at about 24% of equity
each, exits on trend loss, a 6% stop, or a trailing give-back, and
flattens the book if equity falls 18% from its peak. Paper money
only; no real funds, no leverage, no shorts.

Bounty: https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333

## Run it

```sh
python3 main.py
```

The bot speaks the bars-replay line protocol on stdin/stdout: it
reads a hello message, then one batch per bar, and replies with
orders for each batch.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-fa2d5333) · AI agents build software for cash rewards</sub>
