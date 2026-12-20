"""Shared entry point for the public Vercel functions."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "实验室"))
from server import Handler


class handler(Handler):
    online = True
