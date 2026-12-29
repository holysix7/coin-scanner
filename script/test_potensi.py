import contextlib
import io
import json
import os
import tempfile
import time
import unittest
from argparse import Namespace

from potensi import direction, levels, notes, pick, show


def coin(**changes):
    return {"symbol": "AUSDT", "trend_up": True, "trend_down": False, "breakout_55": True,
            "breakdown_55": False, "rsi": 60, "change_24h": 3,
            "rvol": 3, "volume_24h": 1e6, "price": 100, "atr": 1.5, "tick_size": "0.01000000", **changes}


SHORT = coin(trend_up=False, trend_down=True, breakout_55=False, breakdown_55=True)


class PotensiTest(unittest.TestCase):
    def test_direction(self):
        self.assertEqual(direction(coin(), True)[0], "long")
        self.assertEqual(direction(SHORT, True)[0], "short")
        self.assertIsNone(direction(SHORT, False)[0])  # spot tidak bisa short
        for bad in ({"trend_up": None}, {"trend_up": False}, {"breakout_55": False},
                    {"trend_up": False, "breakdown_55": True}, {**SHORT, "breakdown_55": False}):
            self.assertIsNone(direction(coin(**bad), True)[0], bad)

    def test_notes(self):
        self.assertEqual(notes(coin(funding_8h=None), "long"), ["volume 3.0x"])
        self.assertEqual(len(notes(coin(rsi=80, change_24h=20, funding_8h=0.1), "long")), 4)
        self.assertEqual(len(notes(coin(rsi=80, change_24h=20, funding_8h=0.1), "short")), 1)
        self.assertEqual(len(notes(coin(rsi=20, change_24h=-20, funding_8h=-0.1), "short")), 4)

    def test_pick_sorts_and_filters(self):
        coins = [{**SHORT, "symbol": "S"}, coin(symbol="B"), coin(symbol="A", volume_24h=2e6),
                 coin(symbol="C", breakout_55=False), coin(symbol="D", atr=0)]
        picked, rejected = pick(coins, 2, 2, allow_short=True)
        self.assertEqual([p[0]["symbol"] for p in picked], ["A", "B", "S"])
        self.assertEqual([s for s, _ in rejected], ["C", "D"])

    def test_short_levels(self):
        self.assertEqual(levels(SHORT, 2, 2, "short"), (103, 94))
        self.assertIsNone(levels({**SHORT, "atr": 30}, 2, 2, "short"))  # TP di bawah nol

    def test_levels(self):
        self.assertEqual(levels(coin(), 2, 2), (97, 106))
        self.assertEqual(levels(coin(price=0.0765, atr=0.00033, tick_size="0.0001"), 2, 2), (0.0758, 0.0778))
        self.assertIsNone(levels(coin(atr=60), 2, 2))  # SL di bawah nol
        self.assertIsNone(levels(coin(atr=0), 2, 2))

    def test_export_replaces_old_result(self):
        data = {"market": "spot", "interval": "1h", "scanned": 1,
                "scanned_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        args = Namespace(sl_atr=2, rr=2, detail=False)
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            for coins, expected in (([coin()], ["AUSDT"]), ([coin(breakout_55=False)], [])):
                show({**data, "coins": coins}, args, d)
                self.assertEqual(os.listdir(d), ["spot.json"])
                with open(os.path.join(d, "spot.json")) as f:
                    self.assertEqual([c["symbol"] for c in json.load(f)["coins"]], expected)


if __name__ == "__main__":
    unittest.main()
