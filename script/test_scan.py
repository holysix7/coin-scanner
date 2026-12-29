import json
import os
import tempfile
import unittest

from scan import analyze, build_parser, ema, export, fmt_price, rsi


def candle(open_, close, volume=100, wick=0.5):
    return [0, open_, max(open_, close) + wick, min(open_, close) - wick, close, 0, 0, volume]


def flat(n=100):
    return [candle(100 + i % 2, 101 - i % 2) for i in range(n)]


class ScanTest(unittest.TestCase):
    def test_rsi_bounds(self):
        self.assertEqual(rsi(list(range(1, 40))), 100)
        self.assertEqual(rsi(list(range(40, 1, -1))), 0)
        self.assertEqual(rsi([5] * 40), 50)

    def test_ema_constant(self):
        self.assertAlmostEqual(ema([7.0] * 60, 20), 7)

    def test_breakout_up_and_down(self):
        base = analyze(flat())
        up = analyze(flat() + [candle(101, 110, 500)])
        down = analyze(flat() + [candle(100, 90, 500)])
        self.assertEqual((up["bias"], down["bias"]), ("naik", "turun"))
        self.assertIn("breakout high 20", up["signals"])
        self.assertIn("breakdown low 20", down["signals"])
        self.assertEqual(up["rvol"], 5)
        self.assertGreater(up["score"], base["score"] + 40)

    def test_breakout_55_and_trend(self):
        self.assertIsNone(analyze(flat())["trend_up"])
        rising = [candle(100 + i, 101 + i) for i in range(260)]
        falling = [candle(400 - i, 399 - i) for i in range(260)]
        up, down = analyze(rising), analyze(falling)
        self.assertEqual((up["trend_up"], up["breakout_55"]), (True, True))
        self.assertEqual((down["trend_up"], down["breakout_55"]), (False, False))
        self.assertEqual((down["trend_down"], down["breakdown_55"]), (True, True))
        self.assertEqual((up["trend_down"], up["breakdown_55"]), (False, False))
        # Tembus high 20 tapi belum high 55.
        partial = analyze(flat(200) + [candle(120, 120)] + flat(40) + [candle(101, 110)])
        self.assertIn("breakout high 20", partial["signals"])
        self.assertFalse(partial["breakout_55"])

    def test_futures_data(self):
        r = analyze(flat(), funding=-0.1, oi_change=30)
        self.assertIn("short bayar mahal", r["signals"])
        self.assertIn("OI +30%", r["signals"])
        self.assertLessEqual(r["score"], 100)

    def test_dead_coin_does_not_crash(self):
        analyze([candle(1, 1, 0, 0)] * 80)

    def test_tiny_price(self):
        self.assertEqual(fmt_price(0.00000412), "0.00000412")

    def test_export_overwrites_per_market(self):
        with tempfile.TemporaryDirectory() as d:
            export([{"symbol": "OLD"}], 1, build_parser().parse_args(["spot"]), d)
            export([{"symbol": "NEW"}], 1, build_parser().parse_args(["spot"]), d)
            export([{"symbol": "FUT"}], 1, build_parser().parse_args(["futures"]), d)
            self.assertEqual(sorted(os.listdir(d)), ["futures.json", "spot.json"])
            with open(os.path.join(d, "spot.json")) as f:
                self.assertEqual(json.load(f)["coins"], [{"symbol": "NEW"}])


if __name__ == "__main__":
    unittest.main()
