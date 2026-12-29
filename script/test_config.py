import os
import tempfile
import unittest

from config import read_env


class ConfigTest(unittest.TestCase):
    def test_read_env(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, ".env")
            self.assertEqual(read_env(path), {})
            with open(path, "w") as f:
                f.write("# A=1\n\nPORT=9000\nQ = 'x=y'\nKOSONG=\nngawur\n")
            self.assertEqual(read_env(path), {"PORT": "9000", "Q": "x=y", "KOSONG": ""})


if __name__ == "__main__":
    unittest.main()
