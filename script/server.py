#!/usr/bin/env python3
"""UI dan endpoint HTTP untuk scan.py dan potensi.py. Cuma bisa diakses dari komputer ini.

Di Vercel, Handler di sini dipakai lewat api/index.py dengan HOSTED = True.

Contoh:
  python3 script/server.py --port 8000
  curl -X POST 'http://127.0.0.1:8000/trade/spot?top=500'
  curl -X POST 'http://127.0.0.1:8000/potensi/spot'
"""
import argparse
import base64
import hmac
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlencode, urlsplit

import potensi
import scan
from config import ROOT, setting
from scan import POTENSI_DIR, TRADE_DIR

PAGE = os.path.join(ROOT, "ui", "index.html")
# Ikon Home Screen. Tanpa password, karena HP mengambilnya tanpa login. Di Vercel dilayani langsung dari public/.
PUBLIC = {
    "/apple-touch-icon.png": "image/png",
    "/icon-192.png": "image/png",
    "/icon-512.png": "image/png",
    "/manifest.webmanifest": "application/manifest+json",
}
MARKETS = ["spot", "futures"]
PARAMS = {
    "trade": ["interval", "top", "universe", "min-volume", "min-score", "bias", "quote"],
    "potensi": ["sl-atr", "rr"],
}
PASSWORD = setting("APP_PASSWORD", "")
HOSTED = False  # True: file hasil tidak bertahan, jadi browser yang menyimpan dan mengirim balik hasil scan
MAX_BODY = 2_000_000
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


def run_trade(market, args, body):
    rows, scanned = scan.scan(args)
    scan.export(rows, scanned, args, TRADE_DIR)
    return read_result("trade", market)


def run_potensi(market, args, body):
    if body:  # hasil scan dikirim langsung, bukan dibaca dari file
        try:
            data = json.loads(body)
            if data["market"] != market:
                raise ValueError("market tidak cocok")
            result, rejected, warnings = potensi.evaluate(data, args)
        except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as e:
            raise HttpError(400, "isi permintaan bukan hasil scan yang valid") from e
    else:
        result, rejected, warnings = potensi.evaluate(potensi.load(market, TRADE_DIR), args)
    potensi.save(result, POTENSI_DIR)
    return {**result, "warnings": warnings,
            "rejected": [{"symbol": s, "reason": r} for s, r in rejected]}


def original_target(target):
    """Alamat asli sebelum rewrite di vercel.json (dititipkan di parameter __path)."""
    url = urlsplit(target)
    query = parse_qsl(url.query, keep_blank_values=True)
    path = dict(query).get("__path", url.path)
    return path + "?" + urlencode([(k, v) for k, v in query if k != "__path"])


def handle(method, target, body=b""):
    url = urlsplit(target)
    parts = url.path.strip("/").split("/")
    if parts == ["api"] and method == "GET":
        trade, plan = scan.build_parser().parse_args([]), potensi.build_parser().parse_args([])
        return {
            "endpoints": {f"{m} /{kind}/{{{'|'.join(MARKETS)}}}": PARAMS[kind] if m == "POST" else []
                          for kind in PARAMS for m in ("GET", "POST")},
            "persistent": not HOSTED,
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
        return (run_trade if kind == "trade" else run_potensi)(market, args, body)
    except scan.ApiError as e:
        raise HttpError(502, str(e)) from e
    except potensi.DataError as e:
        raise HttpError(409, str(e)) from e
    finally:
        LOCKS[market].release()


class Handler(BaseHTTPRequestHandler):
    def respond(self):
        target = original_target(self.path) if HOSTED else self.path
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 <= length <= MAX_BODY:
                raise HttpError(413, "isi permintaan terlalu besar")
            content = self.rfile.read(length)
            path = urlsplit(target).path
            if self.command == "GET" and path in PUBLIC:
                with open(os.path.join(ROOT, "public", path[1:]), "rb") as f:
                    return self.send(200, PUBLIC[path], f.read())
            self.check_password()
            if self.command == "GET" and path == "/":
                with open(PAGE, "rb") as f:
                    return self.send(200, "text/html; charset=utf-8", f.read())
            # Situs lain yang dibuka di browser tidak boleh ikut memicu scan.
            origin = self.headers.get("Origin")
            hosts = (self.headers.get("Host"), self.headers.get("X-Forwarded-Host"))
            if self.command == "POST" and origin and urlsplit(origin).netloc not in hosts:
                raise HttpError(403, "permintaan dari situs lain ditolak")
            status, body = 200, handle(self.command, target, content)
        except HttpError as e:
            status, body = e.status, {"error": str(e)}
        except Exception as e:
            self.log_error("%r", e)
            status, body = 500, {"error": "kesalahan di server, lihat log"}
        self.send(status, "application/json", json.dumps(body, indent=2).encode())

    def check_password(self):
        if not PASSWORD:
            if HOSTED:
                raise HttpError(503, "isi APP_PASSWORD di Environment Variables Vercel, lalu redeploy")
            return
        scheme, _, token = (self.headers.get("Authorization") or "").partition(" ")
        try:
            given = base64.b64decode(token).partition(b":")[2] if scheme.lower() == "basic" else b""
        except ValueError:
            given = b""
        if not hmac.compare_digest(given, PASSWORD.encode()):
            raise HttpError(401, "password salah atau belum diisi")

    def send(self, status, content_type, payload):
        self.send_response(status)
        if status == 401:
            self.send_header("WWW-Authenticate", 'Basic realm="Coin Scanner", charset="UTF-8"')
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
