#!/usr/bin/env python3
"""Pilih coin yang berpotensi naik dari hasil scan (export/trade/).

Hasilnya disimpan ke export/potensi/, lengkap dengan stop loss dan take profit.

Contoh:
  python3 script/potensi.py            # semua file hasil scan yang ada
  python3 script/potensi.py futures --detail
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from decimal import ROUND_FLOOR, Decimal

from config import setting
from scan import POTENSI_DIR, TRADE_DIR, fmt_price, number, pct, save_json

TESTED_INTERVAL = "1d"
MINUTES = {"m": 1, "h": 60, "d": 1440}


def direction(coin, allow_short):
    """(arah, alasan). Arah "long", "short", atau None kalau coin dicoret.

    Long: tembus high 55 candle di tren naik. Short: kebalikannya, tembus low 55 candle di tren turun.
    """
    if coin["trend_up"] is None:
        return None, "riwayat kurang dari 200 candle"
    if coin["trend_up"]:
        if coin["breakout_55"]:
            return "long", "tembus high 55 candle, tren besar naik"
        return None, "tren naik, belum tembus high 55"
    if not allow_short:
        return None, "tren besar tidak naik"
    if coin["trend_down"]:
        if coin["breakdown_55"]:
            return "short", "tembus low 55 candle, tren besar turun"
        return None, "tren turun, belum tembus low 55"
    return None, "tren besar belum jelas"


def notes(coin, side):
    """Hal yang perlu dicek sendiri. Cuma info, tidak ikut menentukan lolos atau tidak."""
    out = [f"volume {coin['rvol']:.1f}x"]
    funding = coin.get("funding_8h") or 0
    if side == "long":
        if coin["rsi"] >= 75:
            out.append(f"RSI tinggi ({coin['rsi']:.0f})")
        if coin["change_24h"] >= 15:
            out.append("sudah naik banyak hari ini")
        if funding >= 0.05:
            out.append("long bayar mahal")
    else:
        if coin["rsi"] <= 25:
            out.append(f"RSI rendah ({coin['rsi']:.0f})")
        if coin["change_24h"] <= -15:
            out.append("sudah turun banyak hari ini")
        if funding <= -0.05:
            out.append("short bayar mahal")
    return out


def levels(coin, sl_atr, rr, side="long"):
    """(stop loss, take profit) dari harga scan, atau None kalau tidak masuk akal.

    Jarak SL = sl_atr x ATR (rata-rata range 14 candle), jarak TP = rr x jarak SL.
    Long: SL di bawah dan TP di atas entry. Short: sebaliknya.
    """
    price, tick = Decimal(str(coin["price"])), Decimal(coin["tick_size"])
    risk = Decimal(str(coin["atr"])) * Decimal(str(sl_atr)) * (1 if side == "long" else -1)

    def snap(value):  # harga order harus kelipatan tick size
        return (value / tick).to_integral_value(ROUND_FLOOR) * tick

    stop, target = snap(price - risk), snap(price + risk * Decimal(str(rr)))
    low, high = min(stop, target), max(stop, target)
    return (float(stop), float(target)) if 0 < low < price < high else None


def pick(coins, sl_atr, rr, allow_short=False):
    """(lolos, dicoret). Yang lolos: long dulu lalu short, masing-masing dari volume 24 jam terbesar."""
    picked, rejected = [], []
    for coin in coins:
        side, reason = direction(coin, allow_short)
        level = levels(coin, sl_atr, rr, side) if side else None
        if side and level is None:
            reason = "SL/TP tidak bisa dihitung wajar"
        if level is None:
            rejected.append((coin["symbol"], reason))
        else:
            picked.append((coin, side, reason, *level))
    picked.sort(key=lambda p: (p[1], -p[0]["volume_24h"]))
    return picked, rejected


class DataError(Exception):
    pass


def load(market, folder=TRADE_DIR):
    """Baca hasil scan.py."""
    again = f"python3 script/scan.py {market}"
    path = os.path.join(folder, f"{market}.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise DataError(f"export/trade/{market}.json belum ada, jalankan dulu: {again}") from None
    except (OSError, ValueError) as e:
        raise DataError(f"gagal membaca {path}: {e}") from e
    return data


def evaluate(data, args):
    """(hasil untuk disimpan, coin yang dicoret, peringatan)."""
    interval, market = data["interval"], data["market"]
    if any("trend_down" not in c for c in data["coins"]):
        raise DataError(f"hasil scan {market} masih format lama, scan ulang dulu")
    picked, rejected = pick(data["coins"], args.sl_atr, args.rr, allow_short=market == "futures")
    result = {
        "market": market,
        "interval": interval,
        "scanned_at": data["scanned_at"],
        "sl_atr": args.sl_atr,
        "risk_reward": args.rr,
        "coins": [{
            "symbol": c["symbol"],
            "side": side,
            "reason": reason,
            "entry": c["price"],
            "stop_loss": stop,
            "take_profit": target,
            "stop_loss_pct": round((stop / c["price"] - 1) * 100, 2),
            "take_profit_pct": round((target / c["price"] - 1) * 100, 2),
            "change_24h": c["change_24h"],
            "volume_24h": c["volume_24h"],
            "notes": notes(c, side),
        } for c, side, reason, stop, target in picked],
    }
    warnings = []
    seconds = int(interval[:-1]) * MINUTES[interval[-1]] * 60
    if time.time() // seconds != timestamp(data) // seconds:
        warnings.append(f"sudah ada candle {interval} baru sejak scan ini, scan ulang {market}")
    if interval != TESTED_INTERVAL:
        warnings.append(f"aturan ini dipilih untuk {TESTED_INTERVAL}, bukan {interval}")
    if len(data["coins"]) < data["scanned"]:
        warnings.append(f"cuma {len(data['coins'])} dari {data['scanned']} coin ada di file, "
                        "scan dengan top 500 biar semua dinilai")
    return result, rejected, warnings


def timestamp(data):
    return datetime.strptime(data["scanned_at"], "%Y-%m-%dT%H:%M:%S%z").timestamp()


def save(result, folder=POTENSI_DIR):
    return save_json(os.path.join(folder, f"{result['market']}.json"), result)


def show(data, args, folder=POTENSI_DIR):
    result, rejected, warnings = evaluate(data, args)
    age = (time.time() - timestamp(data)) / 60
    print(f"\n{data['market'].upper()} | {data['interval']} | discan {age:.0f} menit lalu | "
          f"{len(data['coins'])} coin di file\n")
    if result["coins"]:
        table = [["COIN", "POSISI", "ENTRY", "STOP LOSS", "TAKE PROFIT", "24H", "CATATAN"]]
        table += [[r["symbol"], "BELI" if data["market"] == "spot" else r["side"].upper(), fmt_price(r["entry"]),
                   f"{fmt_price(r['stop_loss'])} ({pct(r['stop_loss_pct'], 1)})",
                   f"{fmt_price(r['take_profit'])} ({pct(r['take_profit_pct'], 1)})",
                   pct(r["change_24h"], 1), ", ".join(r["notes"])] for r in result["coins"]]
        widths = [max(len(row[i]) for row in table) for i in range(6)]
        for row in table:
            cells = [row[0].ljust(widths[0])] + [row[i].rjust(widths[i]) for i in range(1, 6)]
            print("  ".join(cells + [row[6]]))
    else:
        print("Tidak ada coin yang memenuhi syarat.")
    if args.detail and rejected:
        print("\nDicoret:")
        for symbol, reason in rejected:
            print(f"  {symbol}: {reason}")
    for warning in warnings:
        print(f"\nPeringatan: {warning}")
    print(f"\nTersimpan di {save(result, folder)}")


def build_parser():
    p = argparse.ArgumentParser(description="Pilih coin yang berpotensi naik dari hasil scan.")
    p.add_argument("market", nargs="?", choices=["spot", "futures"], help="default: keduanya")
    p.add_argument("--sl-atr", type=number(float, 0.1), default=setting("POTENSI_SL_ATR", "2"),
                   help="jarak SL dalam ATR (default: %(default)s)")
    p.add_argument("--rr", type=number(float, 0.1), default=setting("POTENSI_RISK_REWARD", "2"),
                   help="jarak TP dibanding jarak SL (default: %(default)s)")
    p.add_argument("--detail", action="store_true", help="tampilkan juga coin yang dicoret dan alasannya")
    return p


def main():
    args = build_parser().parse_args()
    found = False
    for market in [args.market] if args.market else ["spot", "futures"]:
        try:
            show(load(market), args)
            found = True
        except DataError as e:
            print(f"Error: {e}", file=sys.stderr)
        except OSError as e:
            print(f"Error: gagal menyimpan hasil: {e}", file=sys.stderr)
    if found:
        print("\nLong/beli = tembus high 55 candle di tren naik. Short = tembus low 55 candle di tren turun. Bukan jaminan untung.")
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
