"""Pintu masuk di Vercel. Di komputer sendiri pakai script/server.py."""
import os
import sys

# Di Vercel cuma /tmp yang bisa ditulis, dan isinya tidak bertahan.
os.environ["EXPORT_DIR"] = "/tmp/export"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "script"))

import server  # noqa: E402

server.HOSTED = True


class handler(server.Handler):
    pass
