#!/usr/bin/env python3
"""Coin scanner: cari coin yang lagi menarik dipantau di Binance spot / futures.

Contoh:
  python3 script/scan.py spot
  python3 script/scan.py futures --interval 4h --top 10
"""
import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from config import ROOT, setting

SPOT = setting("BINANCE_SPOT_URL", "https://api.binance.com/api/v3")
FUTURES = setting("BINANCE_FUTURES_URL", "https://fapi.binance.com/fapi/v1")
FUTURES_DATA = setting("BINANCE_FUTURES_DATA_URL", "https://fapi.binance.com/futures/data")

INTERVALS = ["5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d"]
EXPORT_DIR = os.path.join(ROOT, setting("EXPORT_DIR", "export"))
TRADE_DIR = os.path.join(EXPORT_DIR, "trade")  # hasil scan.py
POTENSI_DIR = os.path.join(EXPORT_DIR, "potensi")  # hasil potensi.py
MIN_CANDLES = 60  # di bawah ini indikator belum bisa dipercaya (coin baru listing)
STABLES = set(
    "USDT USDC FDUSD TUSD USDP DAI BUSD USDE USD1 XUSD BFUSD RLUSD USDS PYUSD "
    "AEUR EURI EUR GBP TRY BRL".split()
)


class ApiError(Exception):
    pass


def get(url, **params):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=15) as res:
                return json.load(res)
        except urllib.error.HTTPError as e:
            if e.code in (418, 429):
                raise ApiError("kena rate limit Binance, tunggu beberapa menit dulu") from e
            if e.code < 500:
                raise ApiError(f"Binance HTTP {e.code}: {e.read()[:200].decode(errors='replace')}") from e
            err = e
        except (OSError, ValueError) as e:
            err = e
        if attempt < 2:
            time.sleep(1 + attempt)
    raise ApiError(f"gagal akses {urllib.parse.urlsplit(url).netloc}: {err}")


# ---------- indikator ----------

def ema(values, period):
    k, out = 2 / (period + 1), sum(values[:period]) / period
    for v in values[period:]:
        out += (v - out) * k
    return out


def rsi(closes, period=14):
    diffs = [b - a for a, b in zip(closes, closes[1:])]
    gain = sum(max(d, 0) for d in diffs[:period]) / period
    loss = sum(max(-d, 0) for d in diffs[:period]) / period
    for d in diffs[period:]:
        gain = (gain * (period - 1) + max(d, 0)) / period
        loss = (loss * (period - 1) + max(-d, 0)) / period
    if gain + loss == 0:
        return 50.0
    return 100 * gain / (gain + loss)


def band_width(window):
    mean = sum(window) / len(window)
    return 4 * math.sqrt(sum((x - mean) ** 2 for x in window) / len(window)) / mean


def clamp(x):
    return max(0.0, min(1.0, x))


# ---------- analisa ----------

def analyze(candles, funding=None, oi_change=None):
    """Skor 0-100 seberapa 'tidak biasa' sebuah coin. candles = candle yang sudah close.

    funding: % per 8 jam. oi_change: % perubahan open interest 24 jam. None = tidak ada data.
    """
    highs = [float(c[2]) for c in candles]
    lows = [float(c[3]) for c in candles]
    closes = [float(c[4]) for c in candles]
    volumes = [float(c[7]) for c in candles]  # dalam quote asset (USDT)
    price = closes[-1]
    parts, signals, bias = [], [], 0

    avg_volume = sum(volumes[-21:-1]) / 20
    rvol = volumes[-1] / avg_volume if avg_volume else 0.0
    parts.append((30, clamp((rvol - 1) / 3)))
    if rvol >= 2:
        signals.append(f"volume {rvol:.1f}x")

    broke_up, broke_down = price > max(highs[-21:-1]), price < min(lows[-21:-1])
    parts.append((25, float(broke_up or broke_down)))
    if broke_up:
        signals.append("breakout high 20")
        bias += 2
    elif broke_down:
        signals.append("breakdown low 20")
        bias -= 2

    # Gerakan candle terakhir dibanding range rata-rata 14 candle sebelumnya.
    avg_range = sum(
        max(highs[i], closes[i - 1]) - min(lows[i], closes[i - 1]) for i in range(-15, -1)
    ) / 14
    thrust = (closes[-1] - closes[-2]) / avg_range if avg_range else 0.0
    parts.append((20, clamp((abs(thrust) - 0.5) / 1.5)))
    if abs(thrust) >= 1.5:
        signals.append(f"candle {'naik' if thrust > 0 else 'turun'} kuat")

    strength = rsi(closes)
    parts.append((10, clamp((abs(strength - 50) - 15) / 15)))
    if strength >= 70:
        signals.append("overbought")
    elif strength <= 30:
        signals.append("oversold")

    widths = [band_width(closes[i - 20:i]) for i in range(20, len(closes) + 1)][-100:]
    squeeze = sum(w < widths[-1] for w in widths) / len(widths) <= 0.05
    parts.append((15, float(squeeze)))
    if squeeze:
        signals.append("squeeze")

    fast, slow = ema(closes, 20), ema(closes, 50)
    if price > fast > slow:
        bias += 1
    elif price < fast < slow:
        bias -= 1

    if oi_change is not None:
        parts.append((20, clamp((abs(oi_change) - 5) / 25)))
        if abs(oi_change) >= 10:
            signals.append(f"OI {oi_change:+.0f}%")
    if funding is not None:
        parts.append((10, clamp((abs(funding) - 0.02) / 0.08)))
        if abs(funding) >= 0.05:
            signals.append("long bayar mahal" if funding > 0 else "short bayar mahal")

    # Dipakai potensi.py, tidak ikut skor. None = riwayat belum cukup untuk EMA 200.
    trend_up = trend_down = None
    if len(closes) > 200:
        slowest = ema(closes, 200)
        trend_up = price > slowest and slow > slowest
        trend_down = price < slowest and slow < slowest

    score = 100 * sum(w * v for w, v in parts) / sum(w for w, _ in parts)
    return {
        "score": round(score, 1),
        "bias": "naik" if bias > 0 else "turun" if bias < 0 else "netral",
        "price": price,
        "atr": avg_range,
        "breakout_55": price > max(highs[-56:-1]),
        "breakdown_55": price < min(lows[-56:-1]),
        "trend_up": trend_up,
        "trend_down": trend_down,
        "rvol": round(rvol, 2),
        "rsi": round(strength, 1),
        "signals": signals,
    }


# ---------- ambil data ----------

def tradable(market, quote):
    """Coin yang bisa ditradingkan: {symbol: tick size (kelipatan harga terkecil)}."""
    base = SPOT if market == "spot" else FUTURES
    out = {}
    for s in get(f"{base}/exchangeInfo")["symbols"]:
        if s["status"] != "TRADING" or s["quoteAsset"] != quote or s["baseAsset"] in STABLES:
            continue
        # Futures juga berisi saham/komoditas dan kontrak berjangka waktu; ambil perpetual coin saja.
        if market == "futures" and (s["contractType"] != "PERPETUAL" or s.get("underlyingType") != "COIN"):
            continue
        out[s["symbol"]] = next(f["tickSize"] for f in s["filters"] if f["filterType"] == "PRICE_FILTER")
    return out


def funding_rates():
    """Funding semua kontrak, disamakan ke % per 8 jam (interval tiap coin beda-beda)."""
    hours = {f["symbol"]: f["fundingIntervalHours"] for f in get(f"{FUTURES}/fundingInfo")}
    return {
        p["symbol"]: float(p["lastFundingRate"] or 0) * 100 * 8 / hours.get(p["symbol"], 8)
        for p in get(f"{FUTURES}/premiumIndex")
    }


def oi_change_24h(symbol):
    hist = get(f"{FUTURES_DATA}/openInterestHist", symbol=symbol, period="1h", limit=25)
    if len(hist) < 25 or not float(hist[0]["sumOpenInterest"]):
        return None
    return (float(hist[-1]["sumOpenInterest"]) / float(hist[0]["sumOpenInterest"]) - 1) * 100


def scan(args):
    base = SPOT if args.market == "spot" else FUTURES
    symbols = tradable(args.market, args.quote)
    tickers = [
        t for t in get(f"{base}/ticker/24hr")
        if t["symbol"] in symbols
        and float(t["quoteVolume"]) >= args.min_volume
        # Range 24 jam di bawah 0.3% hampir pasti stablecoin yang belum ada di STABLES.
        and float(t["highPrice"]) > float(t["lowPrice"]) * 1.003
    ]
    tickers.sort(key=lambda t: float(t["quoteVolume"]), reverse=True)
    tickers = tickers[:args.universe]
    funding = funding_rates() if args.market == "futures" else {}

    def one(t):
        symbol = t["symbol"]
        raw = get(f"{base}/klines", symbol=symbol, interval=args.interval, limit=499)  # cukup untuk EMA 200
        now = time.time() * 1000
        candles = [c for c in raw if c[6] < now]  # candle berjalan dibuang
        if len(candles) < MIN_CANDLES:
            return None
        oi = oi_change_24h(symbol) if args.market == "futures" else None
        row = {
            "symbol": symbol,
            "change_24h": float(t["priceChangePercent"]),
            "volume_24h": float(t["quoteVolume"]),
            **analyze(candles, funding.get(symbol), oi),
        }
        row["price"] = float(t["lastPrice"])
        row["tick_size"] = symbols[symbol]
        if args.market == "futures":
            row["funding_8h"] = funding.get(symbol)
            row["oi_change_24h"] = oi
        return row

    rows, too_new, errors = [], 0, []
    with ThreadPoolExecutor(8) as pool:
        for future in [pool.submit(one, t) for t in tickers]:
            try:
                row = future.result()
            except ApiError as e:
                errors.append(str(e))
                continue
            if row is None:
                too_new += 1
            else:
                rows.append(row)
    if errors and not rows:
        raise ApiError(errors[0])
    if errors:
        print(f"Peringatan: {len(errors)} coin gagal diambil ({errors[0]})", file=sys.stderr)
    if too_new:
        print(f"{too_new} coin dilewati karena datanya kurang dari {MIN_CANDLES} candle", file=sys.stderr)

    scanned = len(rows)
    rows = [r for r in rows if r["score"] >= args.min_score and args.bias in (None, r["bias"])]
    rows.sort(key=lambda r: r["score"], reverse=True)
    return rows[:args.top], scanned


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Tulis ke file sementara dulu supaya file lama tidak rusak kalau prosesnya terputus.
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(path + ".tmp", path)
    return path


def export(rows, scanned, args, folder=TRADE_DIR):
    """Simpan hasil ke export/trade/{spot,futures}.json, menimpa hasil scan sebelumnya."""
    return save_json(os.path.join(folder, f"{args.market}.json"), {
        "market": args.market,
        "interval": args.interval,
        "scanned_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "scanned": scanned,
        "coins": rows,
    })


# ---------- tampilan ----------

def human(n):
    for size, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= size:
            return f"{n / size:.1f}{suffix}"
    return f"{n:.0f}"


def fmt_price(p):
    if p >= 1:
        return f"{p:,.2f}"
    return f"{p:.10f}".rstrip("0") if p else "0"


def pct(v, digits):
    return "-" if v is None else f"{v:+.{digits}f}%"


def print_table(rows, args):
    futures = args.market == "futures"
    head = ["COIN", "SKOR", "ARAH", "HARGA", "24H", "VOL 24H", "RVOL", "RSI"]
    head += ["FUNDING/8H", "OI 24H"] if futures else []
    table = [head + ["SINYAL"]]
    for r in rows:
        line = [r["symbol"], f"{r['score']:.0f}", r["bias"], fmt_price(r["price"]),
                pct(r["change_24h"], 1), human(r["volume_24h"]), f"{r['rvol']:.1f}x", f"{r['rsi']:.0f}"]
        if futures:
            line += [pct(r["funding_8h"], 3), pct(r["oi_change_24h"], 1)]
        table.append(line + [", ".join(r["signals"]) or "-"])
    widths = [max(len(row[i]) for row in table) for i in range(len(head))]
    left = {0, 2}
    for row in table:
        cells = [c.ljust(w) if i in left else c.rjust(w) for i, (c, w) in enumerate(zip(row, widths))]
        print("  ".join(cells + [row[-1]]))


def number(kind, low, high=math.inf):
    def parse(text):
        value = kind(text)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"harus antara {low} dan {high}")
        return value
    parse.__name__ = "angka"
    return parse


def build_parser():
    p = argparse.ArgumentParser(description="Scan coin yang menarik dipantau di Binance.")
    p.add_argument("market", nargs="?", choices=["spot", "futures"], default="spot", help="default: spot")
    p.add_argument("-i", "--interval", choices=INTERVALS, default=setting("SCAN_INTERVAL", "1d"),
                   help="timeframe candle (default: %(default)s)")
    p.add_argument("-n", "--top", type=number(int, 1), default=setting("SCAN_TOP", "15"),
                   help="jumlah coin ditampilkan (default: %(default)s)")
    p.add_argument("-u", "--universe", type=number(int, 1, 500), default=setting("SCAN_UNIVERSE", "100"),
                   help="scan N coin dengan volume terbesar (default: %(default)s)")
    p.add_argument("--min-volume", type=number(float, 0), default=setting("SCAN_MIN_VOLUME", "1000000"),
                   help="volume 24 jam minimum dalam quote asset (default: %(default)s)")
    p.add_argument("--min-score", type=number(float, 0, 100), default=0, help="skor minimum 0-100")
    p.add_argument("--bias", choices=["naik", "turun", "netral"], help="tampilkan satu arah saja")
    p.add_argument("--quote", type=str.upper, default=setting("SCAN_QUOTE", "USDT"),
                   help="pasangan quote (default: %(default)s)")
    p.add_argument("--watch", type=number(float, 1), metavar="MENIT", help="scan ulang tiap N menit")
    p.add_argument("--json", action="store_true", help="tampilkan JSON di terminal, bukan tabel")
    if p.get_default("interval") not in INTERVALS:  # argparse tidak mengecek choices untuk default
        p.error(f"SCAN_INTERVAL di .env harus salah satu dari: {', '.join(INTERVALS)}")
    return p


def main():
    args = build_parser().parse_args()
    while True:
        try:
            rows, scanned = scan(args)
            if args.json:
                print(json.dumps(rows, indent=None if args.watch else 2), flush=True)
            else:
                print(f"\nBinance {args.market} | {args.interval} | {scanned} coin discan | "
                      f"{time.strftime('%d %b %Y %H:%M')}\n")
                if rows:
                    print_table(rows, args)
                else:
                    print("Tidak ada coin yang lolos filter.")
                print("\nSkor = seberapa tidak biasa pergerakannya, bukan sinyal beli/jual.", flush=True)
            try:
                print(f"Tersimpan di {export(rows, scanned, args)}", file=sys.stderr)
            except OSError as e:
                print(f"Error: gagal menyimpan JSON: {e}", file=sys.stderr)
                if not args.watch:
                    return 1
        except ApiError as e:
            print(f"Error: {e}", file=sys.stderr)
            if not args.watch:
                return 1
        if not args.watch:
            return 0
        time.sleep(args.watch * 60)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
