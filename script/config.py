"""Pengaturan dari file .env di folder project. Environment variable asli lebih diutamakan."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_env(path):
    values = {}
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return values
    for line in lines:
        key, sep, value = line.partition("=")
        if sep and not key.lstrip().startswith("#"):
            values[key.strip()] = value.strip().strip("\"'")
    return values


ENV = {**read_env(os.path.join(ROOT, ".env")), **os.environ}


def setting(name, default):
    return ENV.get(name) or default
