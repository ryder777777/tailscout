# TailScout 🐕‍🦺

Long-tail token **risk-scout agent** — built for the *Long Tail: AI Agents with CoinGecko Data* hackathon (Superteam × CoinGecko, AI Agents track).

TailScout continuously scans CoinGecko's long tail (thousands of low/mid-cap tokens), runs an anomaly battery on every asset, computes an explainable risk score (0–100), and writes JSONL alert files — fully autonomous, read-only.

## Signals (v1)
| Signal | Trigger |
|---|---|
| `PUMP+VOL-SPIKE` | 24h ≥ +25% with volume/mcap ≥ 0.5 |
| `DUMP+VOL-SPIKE` | 24h ≤ −25% with volume/mcap ≥ 0.5 |
| `LIQUIDITY-EVENT` | volume/mcap ≥ 2.0 (rotation in/out) |
| `STABLE-DEPEG` | stable-named asset >3% off $1.00 |
| `MICROCAP-FUNNEL` | mcap < $5M with volume/mcap ≥ 3.0 |
| `SYMBOL-COLLISION` | same ticker mapped to multiple live assets (clone/scam surface) |

Risk score: weighted |24h change|, volume/mcap, rank-depth and signal count — every alert carries a human-readable `why`.

## Run
```
pip install -r requirements.txt
python3 scout.py --once --top 20     # single scan
python3 scout.py --loop --every 900  # autonomous loop (15-min cycles)
```
Alerts land in `alerts/scan-<timestamp>.jsonl`.

## How CoinGecko API is used
All market data (prices, 24h change, volume, market cap, rank, symbol mapping) comes from CoinGecko: the `coins/markets` endpoint paginated across the long-tail band. With `CG_API_KEY` set (Analyst tier) it runs on the Pro API with higher limits; without a key it falls back to the public API, rate-limited.

## How Solana is used
*(in progress — submission target)*: every flagged token resolves to its Solana mint address via CoinGecko onchain endpoints (network `solana`), enriched with DEX pool liquidity and pool age so alerts distinguish real liquidity events from thin-pool noise.

## Attribution
Market data by [CoinGecko](https://www.coingecko.com/en/api).

## License
MIT
