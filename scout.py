#!/usr/bin/env python3
"""TailScout v2 - long-tail token risk-scout agent with Solana onchain enrichment.
Superteam x CoinGecko "Long Tail" Hackathon — AI Agents track.

Data: CoinGecko PRO API (Analyst tier, key via .env CG_API_KEY — never commit).
Loop: multi-band long-tail scan -> anomaly battery -> composite risk-score -> JSONL alerts.

Signals (v1):
  PUMP+VOL-SPIKE   : 24h gain  >= +25% with volume/mcap >= 0.5
  DUMP+VOL-SPIKE   : 24h drop  <= -25% with volume/mcap >= 0.5
  LIQUIDITY-EVENT  : volume/mcap >= 2.0 regardless of direction (rotation in/out)
  STABLE-DEPEG     : *usd/*usdt named asset trading >3% off $1.00 (long-tail stables often neglected)
  MICROCAP-FUNNEL  : mcap < $5M with volume/mcap >= 3.0 (classic pump-funnel shape)

Risk score (0-100, explainable): weighted |chg|, vol/mcap, rank-depth, signal count.
"""
import argparse, json, os, time, urllib.request, urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent        # src/
ROOT = HERE.parent                            # tailscout/
BASE = "https://pro-api.coingecko.com/api/v3"
PUBLIC = "https://api.coingecko.com/api/v3"

def load_key():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("CG_API_KEY="):
                return line.split("=", 1)[1].strip()
    return os.environ.get("CG_API_KEY", "")

KEY = load_key()
HDRS = {"User-Agent": "TailScout/1.0", "Accept": "application/json"}
if KEY:
    HDRS["x-cg-pro-api-key"] = KEY

def get(path, params="", base=None):
    url = (base or (BASE if KEY else PUBLIC)) + path
    if params:
        url += "?" + params
    req = urllib.request.Request(url, headers=HDRS)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())

def risk_score(chg, vmr, rank, n_signals):
    s = min(abs(chg) / 60 * 40, 40)          # price dislocation (max 40)
    s += min(vmr / 4 * 30, 30)               # liquidity event weight (max 30)
    # rank-depth: DEEPER rank (bigger number) = more exotic = MORE risk (max 10)
    s += 10 if not rank else min(rank / 600 * 10, 10)
    s += min(n_signals * 10, 20)             # stacked signals (max 20)
    return round(min(s, 100), 1)

def scan(pages=(2, 3, 4, 5, 6, 7), per_page=100):
    out = {"ts": int(time.time()), "scanned": 0, "signals": []}
    sig_by_id = {}
    by_symbol = {}   # v2: collision detector across the whole scanned band
    for pg in pages:
        try:
            mk = get("/coins/markets",
                     "vs_currency=usd&order=market_cap_desc&per_page={}&page={}&price_change_percentage=24h".format(per_page, pg))
        except Exception as e:
            out.setdefault("errors", []).append("page {}: {}".format(pg, str(e)[:70]))
            continue
        out["scanned"] += len(mk)
        for c in mk:
            chg = c.get("price_change_percentage_24h") or 0
            vol = c.get("total_volume") or 0
            mcap = c.get("market_cap") or 0
            rank = c.get("market_cap_rank") or 999999
            sym = (c.get("symbol") or "").upper()
            cid = c.get("id") or ""
            if not mcap:
                continue
            vmr = vol / mcap
            sigs = []
            by_symbol.setdefault(sym, []).append({"id": cid, "price": c.get("current_price"),
                                                  "chg": round(chg, 1), "rank": rank, "mcap": mcap})
            if chg >= 25 and vmr >= 0.5:
                sigs.append("PUMP+VOL-SPIKE")
            if chg <= -25 and vmr >= 0.5:
                sigs.append("DUMP+VOL-SPIKE")
            if vmr >= 2.0:
                sigs.append("LIQUIDITY-EVENT")
            px = c.get("current_price") or 0
            if (sym.endswith("USD") or sym in ("USDT", "USDC", "USDD", "DAI", "FDUSD")) and px > 0:
                dev = px - 1.0
                if abs(dev) / 1.0 >= 0.03:
                    note = " (clone-or-glitch)" if abs(dev) > 0.5 else ""
                    sigs.append("STABLE-DEPEG:{:+.1f}%{}".format(max(min(dev * 100, 50), -50), note))
            if mcap < 5_000_000 and vmr >= 3.0:
                sigs.append("MICROCAP-FUNNEL")
            if sigs:
                sig_by_id.setdefault(cid, {"symbol": sym, "price": c.get("current_price"),
                                           "chg24h": round(chg, 1), "vol_mcap": round(vmr, 2),
                                           "rank": rank, "mcap": mcap, "vol": vol,
                                           "signals": []})
                sig_by_id[cid]["signals"] += sigs
    # v2: SYMBOL-COLLISIONS (same ticker, different tokens in scanned band)
    for sym, lst in by_symbol.items():
        if sym and len(lst) > 1:
            ids = ", ".join("{}(@${})".format(x["id"][:22], x["price"]) for x in lst)
            deepest = max(x["rank"] for x in lst)
            maxchg = max(abs(x["chg"]) for x in lst)
            sig_by_id.setdefault("collision:{}".format(sym), {
                "symbol": sym, "price": lst[0]["price"], "chg24h": maxchg,
                "vol_mcap": 0.0, "rank": deepest, "mcap": 0, "vol": 0, "signals": []})
            sig_by_id["collision:{}".format(sym)]["signals"].append(
                "SYMBOL-COLLISION x{}: {}".format(len(lst), ids))
    for cid, d in sig_by_id.items():
        d["id"] = cid
        d["risk"] = risk_score(d["chg24h"], d["vol_mcap"], d["rank"], len(d["signals"]))
        why_extra = "" if d["vol_mcap"] else " | cross-check before trading: same ticker, different tokens"
        d["why"] = "; ".join(d["signals"]) + " | 24h {:+.1f}%, rank {}".format(d["chg24h"], d["rank"]) + why_extra
        out["signals"].append(d)
    out["signals"].sort(key=lambda x: -x["risk"])
    return out

def enrich_solana(signals, max_n=8):
    """v2: resolve flagged coins to Solana mints and enrich with onchain data
    (CoinGecko onchain endpoints, network 'solana'): token reserve (liquidity),
    top-pool liquidity and pool age. Adds solana_* fields + extra signals.
    Skips collision:* synthetic ids and coins without a solana mapping."""
    targets = [s for s in signals if not s["id"].startswith("collision:")][:max_n]
    if not targets:
        return 0
    try:
        mints = {}
        for s in targets:
            try:
                c = get("/coins/{}".format(s["id"]), "localization=false&tickers=false&market_data=false&community_data=false&developer_data=false&status_updates=false")
                calls += 1
                mints[s["id"]] = ((c or {}).get("platforms") or {}).get("solana")
            except Exception:
                mints[s["id"]] = None
    except Exception:
        return 0
    calls = 0
    for s in targets:
        mint = mints.get(s["id"])
        if not mint:
            continue
        s["solana_mint"] = mint
        try:
            t = (get("/onchain/networks/solana/tokens/{}".format(mint)) or {}).get("data", {}).get("attributes", {})
            calls += 1
            reserve = t.get("total_reserve_in_usd")
            s["onchain_liquidity_usd"] = float(reserve) if reserve else 0.0
            s["onchain_fdv_usd"] = float(t.get("fdv_usd")) if t.get("fdv_usd") else None
            pools = get("/onchain/networks/solana/tokens/{}/pools".format(mint), "?page=1") or {}
            calls += 1
            pl = (pools.get("data") or [{}])[0].get("attributes", {})
            created = pl.get("pool_created_at")
            if created:
                age_days = max(0.0, (time.time() - time.mktime(time.strptime(created[:19], "%Y-%m-%dT%H:%M:%S"))) / 86400.0)
                s["top_pool_age_days"] = round(age_days, 1)
            s["top_pool_liquidity_usd"] = float(pl.get("reserve_in_usd")) if pl.get("reserve_in_usd") else None
            extra = []
            liq = s.get("onchain_liquidity_usd") or 0.0
            if liq and liq < 15000:
                extra.append("THIN-SOLANA-LIQ")
            if s.get("top_pool_age_days") is not None and s["top_pool_age_days"] < 3 and (s.get("top_pool_liquidity_usd") or 0) > 100000:
                extra.append("FRESH-POOL-BIG-LIQ")
            if extra:
                s["signals"] = s["signals"] + extra
                s["risk"] = risk_score(s["chg24h"], s["vol_mcap"], s["rank"], len(s["signals"]))
                s["why"] = "; ".join(s["signals"]) + " | 24h {:+.1f}%, rank {}, sol-liq ${:,.0f}, pool-age {}d".format(
                    s["chg24h"], s["rank"], liq, s.get("top_pool_age_days", "?"))
        except Exception:
            continue
    return calls

def save_alerts(r):
    adir = ROOT / "alerts"
    adir.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(r["ts"]))
    path = adir / "scan-{}.jsonl".format(stamp)
    with open(path, "w") as f:
        for s in r["signals"]:
            f.write(json.dumps(s) + "\n")
    return path

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--every", type=int, default=1800)  # quota-safe: 48 scans/day x 5 calls = 240/day (Analyst ~10k/mo cap, 9d window)
    ap.add_argument("--top", type=int, default=10)
    a = ap.parse_args()
    while True:
        try:
            r = scan()
            ecalls = enrich_solana(r["signals"])
        except Exception as e:
            print("SCAN-ERR", str(e)[:120])
            r = {"ts": int(time.time()), "scanned": 0, "signals": []}
        path = save_alerts(r)
        print("== TailScout v2 | scanned={} | signals={} | key={} | solana-calls={}".format(
            r["scanned"], len(r["signals"]), "PRO" if KEY else "public", ecalls))
        for s in r["signals"][:a.top]:
            print("  [{:>3.0f}] {:<10s} ${:<10g} 24h {:+6.1f}%  vm {:>5.2f}  {}".format(
                s["risk"], s["symbol"], s["price"] or 0, s["chg24h"], s["vol_mcap"], ";".join(s["signals"])[:60]))
        print("  saved:", path.name)
        if a.once or not a.loop:
            break
        time.sleep(a.every)

if __name__ == "__main__":
    main()
