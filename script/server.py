#!/usr/bin/env python3
"""UI dan endpoint HTTP untuk scan.py dan potensi.py. Cuma bisa diakses dari komputer ini.

Contoh:
  python3 script/server.py --port 8000
  curl -X POST 'http://127.0.0.1:8000/trade/spot?top=500'
  curl -X POST 'http://127.0.0.1:8000/potensi/spot'
"""
import argparse
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

import potensi
import scan
from config import ROOT, setting
from scan import POTENSI_DIR, TRADE_DIR

PAGE = os.path.join(ROOT, "ui", "index.html")
MARKETS = ["spot", "futures"]
PARAMS = {
    "trade": ["interval", "top", "universe", "min-volume", "min-score", "bias", "quote"],
    "potensi": ["sl-atr", "rr"],
}
LOCKS = {m: threading.Lock() for m in MARKETS}  # satu proses per market


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def parse_query(kind, market, query):
    """Ubah query string jadi args, divalidasi oleh parser yang sama dengan command-nya."""
    argv = [market]
    for key, value in parse_qsl(query, keep_blank_values=True):
        if key not in PARAMS[kind]:
            raise HttpError(400, f"parameter '{key}' tidak dikenal, pilihan: {', '.join(PARAMS[kind])}")
        argv.append(f"--{key}={value}")
    parser = (scan if kind == "trade" else potensi).build_parser()

    def fail(message):
        raise HttpError(400, message)

    parser.error = fail  # bawaan argparse mematikan proses
    return parser.parse_args(argv)


def read_result(kind, market):
    folder = TRADE_DIR if kind == "trade" else POTENSI_DIR
    try:
        with open(os.path.join(folder, f"{market}.json"), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise HttpError(404, f"belum ada hasil, jalankan dulu: POST /{kind}/{market}") from None


def run_trade(market, args):
    rows, scanned = scan.scan(args)
    scan.export(rows, scanned, args, TRADE_DIR)
    return read_result("trade", market)


def run_potensi(market, args):
    result, rejected, warnings = potensi.evaluate(potensi.load(market, TRADE_DIR), args)
    potensi.save(result, POTENSI_DIR)
    return {**result, "warnings": warnings,
            "rejected": [{"symbol": s, "reason": r} for s, r in rejected]}


def handle(method, target):
    url = urlsplit(target)
    parts = url.path.strip("/").split("/")
    if parts == ["api"] and method == "GET":
        trade, plan = scan.build_parser().parse_args([]), potensi.build_parser().parse_args([])
        return {
            "endpoints": {f"{m} /{kind}/{{{'|'.join(MARKETS)}}}": PARAMS[kind] if m == "POST" else []
                          for kind in PARAMS for m in ("GET", "POST")},
            "intervals": scan.INTERVALS,
            "defaults": {"interval": trade.interval, "sl_atr": plan.sl_atr, "rr": plan.rr},
        }
    if len(parts) != 2 or parts[0] not in PARAMS or parts[1] not in MARKETS:
        raise HttpError(404, "endpoint tidak ada, lihat GET /api")
    kind, market = parts
    if method == "GET":
        return read_result(kind, market)
    args = parse_query(kind, market, url.query)
    if not LOCKS[market].acquire(blocking=False):
        raise HttpError(409, f"proses {market} lain masih jalan, coba lagi sebentar")
    try:
        return (run_trade if kind == "trade" else run_potensi)(market, args)
    except scan.ApiError as e:
        raise HttpError(502, str(e)) from e
    except potensi.DataError as e:
        raise HttpError(409, str(e)) from e
    finally:
        LOCKS[market].release()


class Handler(BaseHTTPRequestHandler):
    def respond(self):
        if self.command == "GET" and urlsplit(self.path).path == "/":
            with open(PAGE, "rb") as f:
                return self.send(200, "text/html; charset=utf-8", f.read())
        try:
            # Situs lain yang dibuka di browser tidak boleh ikut memicu scan.
            origin = self.headers.get("Origin")
            if self.command == "POST" and origin not in (None, f"http://{self.headers.get('Host')}"):
                raise HttpError(403, "permintaan dari situs lain ditolak")
            status, body = 200, handle(self.command, self.path)
        except HttpError as e:
            status, body = e.status, {"error": str(e)}
        except Exception as e:
            self.log_error("%r", e)
            status, body = 500, {"error": "kesalahan di server, lihat log"}
        self.send(status, "application/json", json.dumps(body, indent=2).encode())

    def send(self, status, content_type, payload):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_POST = respond


def main():
    p = argparse.ArgumentParser(description="UI dan endpoint HTTP untuk scan.py dan potensi.py.")
    p.add_argument("--port", type=scan.number(int, 1, 65535), default=setting("PORT", "8000"), help="default: %(default)s")
    port = p.parse_args().port
    # Nilai .env yang salah ketahuan sekarang, bukan saat scan pertama.
    scan.build_parser().parse_args([])
    potensi.build_parser().parse_args([])
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as e:
        print(f"Error: port {port} tidak bisa dipakai: {e}", file=sys.stderr)
        return 1
    print(f"Jalan di http://127.0.0.1:{port} (Ctrl+C untuk berhenti)", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
