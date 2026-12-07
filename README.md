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

## Demo video
**[media/tailscout-demo.mp4](media/tailscout-demo.mp4)** — 2-minute narrated walkthrough: live 600-token scan, the signal battery, and real Solana onchain enrichment.

## Screenshots
<p>
  <img src="media/s1-scan.png" alt="TailScout live scan - anomaly battery output" width="600"/>
</p>
<p>
  <img src="media/s3-signals.png" alt="TailScout signal battery" width="600"/>
</p>
<p>
  <img src="media/s2-solana.png" alt="TailScout Solana onchain enrichment (real CoinGecko onchain data)" width="600"/>
</p>

## Run
```
pip install -r requirements.txt
python3 scout.py --once --top 20     # single scan
python3 scout.py --loop --every 900  # autonomous loop (15-min cycles)
```
Alerts land in `alerts/scan-<timestamp>.jsonl` — a real sample alert lives at `examples/sample-alert.jsonl`.

## How CoinGecko API is used
All market data (prices, 24h change, volume, market cap, rank, symbol mapping) comes from CoinGecko: the `coins/markets` endpoint paginated across the long-tail band. With `CG_API_KEY` set (Analyst tier) it runs on the Pro API with higher limits; without a key it falls back to the public API, rate-limited.

## How Solana is used
Every flagged token is resolved to its Solana mint (via the CoinGecko coin platform mapping) and enriched live from CoinGecko's onchain endpoints (network `solana`):

- `onchain_liquidity_usd` — total DEX reserve across Solana pools (the real, on-chain liquidity behind the token)
- `top_pool_liquidity_usd` + `top_pool_age_days` — the token's largest pool, its depth and how old it is

Two Solana-specific risk signals fire on top of the price battery:
- `THIN-SOLANA-LIQ` — token is pumping/moving but its entire on-chain liquidity is under $15k (exit-ramp risk)
- `FRESH-POOL-BIG-LIQ` — pool created within the last 3 days already holding $100k+ (new-pair snipe surface)

Alerts thus distinguish a real liquidity event from thin-pool noise before you act on one.

## Attribution
Market data by [CoinGecko](https://www.coingecko.com/en/api).

## License
MIT
