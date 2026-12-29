#!/usr/bin/env python3
"""Pilih coin yang berpotensi naik dari hasil scan (export/trade/).

Hasilnya disimpan ke export/potensi/, lengkap dengan stop loss dan take profit.

Contoh:
  python3 potensi.py            # semua file hasil scan yang ada
  python3 potensi.py futures --detail
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from decimal import ROUND_FLOOR, Decimal

from scan import POTENSI_DIR, TRADE_DIR, fmt_price, number, pct, save_json

TESTED_INTERVAL = "1d"
MINUTES = {"m": 1, "h": 60, "d": 1440}


def reject_reason(coin):
    """Alasan coin dicoret, atau None kalau breakout 55 candle di tren naik."""
    if coin["trend_up"] is None:
        return "riwayat kurang dari 200 candle"
    if not coin["trend_up"]:
        return "tren besar tidak naik"
    if not coin["breakout_55"]:
        return "belum breakout high 55"
    return None


def notes(coin):
    """Hal yang perlu dicek sendiri. Cuma info, tidak ikut menentukan lolos atau tidak."""
    out = [f"volume {coin['rvol']:.1f}x"]
    if coin["rsi"] >= 75:
        out.append(f"RSI tinggi ({coin['rsi']:.0f})")
    if coin["change_24h"] >= 15:
        out.append("sudah naik banyak hari ini")
    if (coin.get("funding_8h") or 0) >= 0.05:
        out.append("long bayar mahal")
    return out


def levels(coin, sl_atr, rr):
    """(stop loss, take profit) untuk posisi beli di harga scan, atau None kalau tidak masuk akal.

    Jarak SL = sl_atr x ATR (rata-rata range 14 candle), jarak TP = rr x jarak SL.
    """
    price, tick = Decimal(str(coin["price"])), Decimal(coin["tick_size"])
    risk = Decimal(str(coin["atr"])) * Decimal(str(sl_atr))

    def snap(value):  # harga order harus kelipatan tick size
        return (value / tick).to_integral_value(ROUND_FLOOR) * tick

    stop, target = snap(price - risk), snap(price + risk * Decimal(str(rr)))
    return (float(stop), float(target)) if 0 < stop < price < target else None


def pick(coins, sl_atr, rr):
    """(lolos, dicoret). Yang lolos diurutkan dari volume 24 jam terbesar."""
    picked, rejected = [], []
    for coin in coins:
        reason, level = reject_reason(coin), levels(coin, sl_atr, rr)
        if reason is None and level is None:
            reason = "SL/TP tidak bisa dihitung wajar"
        if reason:
            rejected.append((coin["symbol"], reason))
        else:
            picked.append((coin, *level))
    picked.sort(key=lambda p: p[0]["volume_24h"], reverse=True)
    return picked, rejected


def show(data, args, folder=POTENSI_DIR):
    scanned_at = datetime.strptime(data["scanned_at"], "%Y-%m-%dT%H:%M:%S%z").timestamp()
    age = (time.time() - scanned_at) / 60
    coins, interval = data["coins"], data["interval"]
    print(f"\n{data['market'].upper()} | {interval} | discan {age:.0f} menit lalu | {len(coins)} coin di file\n")
    picked, rejected = pick(coins, args.sl_atr, args.rr)
    result = [{
        "symbol": c["symbol"],
        "entry": c["price"],
        "stop_loss": stop,
        "take_profit": target,
        "stop_loss_pct": round((stop / c["price"] - 1) * 100, 2),
        "take_profit_pct": round((target / c["price"] - 1) * 100, 2),
        "change_24h": c["change_24h"],
        "volume_24h": c["volume_24h"],
        "notes": notes(c),
    } for c, stop, target in picked]
    if result:
        table = [["COIN", "ENTRY", "STOP LOSS", "TAKE PROFIT", "24H", "CATATAN"]]
        table += [[r["symbol"], fmt_price(r["entry"]),
                   f"{fmt_price(r['stop_loss'])} ({pct(r['stop_loss_pct'], 1)})",
                   f"{fmt_price(r['take_profit'])} ({pct(r['take_profit_pct'], 1)})",
                   pct(r["change_24h"], 1), ", ".join(r["notes"])] for r in result]
        widths = [max(len(row[i]) for row in table) for i in range(5)]
        for row in table:
            cells = [row[0].ljust(widths[0])] + [row[i].rjust(widths[i]) for i in range(1, 5)]
            print("  ".join(cells + [row[5]]))
    else:
        print("Tidak ada coin yang memenuhi syarat.")
    if args.detail and rejected:
        print("\nDicoret:")
        for symbol, reason in rejected:
            print(f"  {symbol}: {reason}")
    seconds = int(interval[:-1]) * MINUTES[interval[-1]] * 60
    if time.time() // seconds != scanned_at // seconds:
        print(f"\nPeringatan: sudah ada candle {interval} baru sejak scan ini, jalankan ulang python3 scan.py {data['market']}")
    if interval != TESTED_INTERVAL:
        print(f"\nPeringatan: aturan ini dipilih untuk {TESTED_INTERVAL}, bukan {interval}")
    if len(coins) < data["scanned"]:
        print(f"\nCuma {len(coins)} dari {data['scanned']} coin ada di file. "
              f"Biar semua dinilai: python3 scan.py {data['market']} --top 500")
    path = save_json(os.path.join(folder, f"{data['market']}.json"), {
        "market": data["market"],
        "interval": interval,
        "scanned_at": data["scanned_at"],
        "sl_atr": args.sl_atr,
        "risk_reward": args.rr,
        "coins": result,
    })
    print(f"\nTersimpan di {path}")


def main():
    p = argparse.ArgumentParser(description="Pilih coin yang berpotensi naik dari hasil scan.")
    p.add_argument("market", nargs="?", choices=["spot", "futures"], help="default: keduanya")
    p.add_argument("--sl-atr", type=number(float, 0.1), default=2, help="jarak SL dalam ATR (default: 2)")
    p.add_argument("--rr", type=number(float, 0.1), default=2, help="jarak TP dibanding jarak SL (default: 2)")
    p.add_argument("--detail", action="store_true", help="tampilkan juga coin yang dicoret dan alasannya")
    args = p.parse_args()
    found = False
    for market in [args.market] if args.market else ["spot", "futures"]:
        path = os.path.join(TRADE_DIR, f"{market}.json")
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            print(f"export/trade/{market}.json belum ada, jalankan dulu: python3 scan.py {market}", file=sys.stderr)
            continue
        except (OSError, ValueError) as e:
            print(f"Error: gagal membaca {path}: {e}", file=sys.stderr)
            continue
        if any("trend_up" not in c for c in data["coins"]):
            print(f"export/trade/{market}.json masih format lama, jalankan ulang: python3 scan.py {market}", file=sys.stderr)
            continue
        try:
            show(data, args)
        except OSError as e:
            print(f"Error: gagal menyimpan hasil: {e}", file=sys.stderr)
            continue
        found = True
    if found:
        print("\nLolos = breakout high 55 candle di tren naik, bukan jaminan harga naik.")
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
