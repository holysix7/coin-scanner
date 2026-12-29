import base64
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

import server
from scan import ApiError
from test_potensi import coin


class QuietHandler(server.Handler):
    def log_message(self, *args):
        pass


class ServerTest(unittest.TestCase):
    def setUp(self):
        password = mock.patch.object(server, "PASSWORD", "")  # jangan ikut .env asli
        password.start()
        self.addCleanup(password.stop)
        for name in ("TRADE_DIR", "POTENSI_DIR"):
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            patch = mock.patch.object(server, name, folder.name)
            patch.start()
            self.addCleanup(patch.stop)
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        threading.Thread(target=self.http.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def call(self, method, path):
        url = f"http://127.0.0.1:{self.http.server_port}{path}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=5) as res:
                return res.status, json.load(res)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def test_scan_then_potensi(self):
        self.assertEqual(self.call("GET", "/trade/spot")[0], 404)
        self.assertEqual(self.call("POST", "/potensi/spot")[0], 409)
        rows = [coin(), coin(symbol="BUSDT", breakout_55=False)]
        with mock.patch("scan.scan", return_value=(rows, 2)) as run:
            status, body = self.call("POST", "/trade/spot?top=500&interval=4h")
        self.assertEqual((status, body["interval"], len(body["coins"])), (200, "4h", 2))
        self.assertEqual(run.call_args[0][0].top, 500)
        self.assertEqual(self.call("GET", "/trade/spot"), (200, body))
        status, body = self.call("POST", "/potensi/spot?rr=3")
        self.assertEqual((status, body["coins"][0]["take_profit"]), (200, 109))
        self.assertEqual(body["rejected"][0]["symbol"], "BUSDT")
        self.assertEqual(self.call("GET", "/potensi/spot")[1]["coins"], body["coins"])

    def test_bad_requests(self):
        for path, status in (("/trade/spot?interval=7h", 400), ("/trade/spot?top=0", 400),
                             ("/trade/spot?watch=1", 400), ("/potensi/spot?rr=x", 400),
                             ("/trade/saham", 404), ("/trade/../x", 404)):
            code, body = self.call("POST", path)
            self.assertEqual(code, status, path)
            self.assertIn("error", body)
        self.assertIn("1d", self.call("GET", "/api")[1]["intervals"])

    def test_page_and_foreign_origin(self):
        url = f"http://127.0.0.1:{self.http.server_port}"
        with urllib.request.urlopen(url + "/?market=futures", timeout=5) as res:
            self.assertIn("text/html", res.headers["Content-Type"])
        for origin, status in (("http://jahat.example", 403), (url, 409)):  # 409: belum ada scan
            request = urllib.request.Request(url + "/potensi/spot", method="POST", headers={"Origin": origin})
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(request, timeout=5)
            caught.exception.close()
            self.assertEqual(caught.exception.code, status)

    def test_password(self):
        with mock.patch.object(server, "PASSWORD", "rahasia"):
            for path, kind in server.PUBLIC.items():  # ikon tetap bisa diambil tanpa login
                with urllib.request.urlopen(f"http://127.0.0.1:{self.http.server_port}{path}", timeout=5) as res:
                    self.assertEqual(res.headers["Content-Type"], kind)
            for auth, status in ((None, 401), ("Basic " + base64.b64encode(b"x:salah").decode(), 401),
                                 ("Basic @@@", 401), ("Basic " + base64.b64encode(b"x:rahasia").decode(), 200)):
                request = urllib.request.Request(f"http://127.0.0.1:{self.http.server_port}/",
                                                 headers={"Authorization": auth} if auth else {})
                try:
                    with urllib.request.urlopen(request, timeout=5) as res:
                        code = res.status
                except urllib.error.HTTPError as e:
                    e.close()
                    code = e.code
                self.assertEqual(code, status, auth)

    def test_hosted(self):
        with mock.patch.object(server, "HOSTED", True):
            self.assertEqual(self.call("GET", "/")[0], 503)  # wajib password
            self.assertEqual(server.original_target("/api/index?__path=/trade/spot&top=5"), "/trade/spot?top=5")
            self.assertEqual(server.original_target("/trade/spot?top=5"), "/trade/spot?top=5")
            self.assertFalse(server.handle("GET", "/api")["persistent"])

    def test_potensi_from_body(self):
        data = {"market": "spot", "interval": "1d", "scanned": 1, "scanned_at": "2026-12-29T11:00:00+0700",
                "coins": [coin()]}
        self.assertEqual(server.handle("POST", "/potensi/spot", json.dumps(data).encode())["coins"][0]["symbol"], "AUSDT")
        for bad in (b"[]", b"{", b'{"market": "spot"}', json.dumps({**data, "market": "futures"}).encode()):
            with self.assertRaises(server.HttpError) as caught:
                server.handle("POST", "/potensi/spot", bad)
            self.assertEqual(caught.exception.status, 400)

    def test_busy_and_upstream_error(self):
        with server.LOCKS["spot"]:
            self.assertEqual(self.call("POST", "/trade/spot")[0], 409)
        with mock.patch("scan.scan", side_effect=ApiError("rate limit")):
            self.assertEqual(self.call("POST", "/trade/spot"), (502, {"error": "rate limit"}))
        self.assertFalse(server.LOCKS["spot"].locked())


if __name__ == "__main__":
    unittest.main()
