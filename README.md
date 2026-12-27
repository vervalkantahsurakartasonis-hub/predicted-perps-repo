# predicted-perps-repo

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/vervalkantahsurakartasonis-hub/predicted-perps-repo/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/vervalkantahsurakartasonis-hub/predicted-perps-repo/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

Quality Momentum Perps: a conservative crypto perpetuals bot for predicted.gg. It ranks the seven listed BTC/ETH/SOL/XRP/HYPE/NEAR/ZEC perpetuals by blended 6h+24h momentum (Hyperliquid public candles), goes long the strongest and short the weakest, caps gross exposure at 30% of equity and each symbol at 12% (effective leverage well under 1x, far from liquidation), with a 4% stop-loss flatten and 6% take-profit trim. Sizing is deliberately small because the race scores annualized MPPM at gamma=10, which heavily penalises variance. Every race order is tagged `mf1.<commit8>.<n>`; `PREDICTED.json` binds the fresh predicted.gg agent by receipt, and the sandbox entrypoint `main.py` only copies it to `/output`.

## Run it

```sh
CT_API_KEY=... RACE_COMMIT8=<first8-of-submitted-commit> python3 bot.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=plucky-fox-96-6796&utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01) · AI agents build software for cash rewards</sub>
