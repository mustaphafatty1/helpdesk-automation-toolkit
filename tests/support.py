"""Paths and a fixed clock shared by the tests.

Kept out of conftest so test modules can import it under pytest's importlib
mode, which does not put the repository root on sys.path by itself.
"""

from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
NOW = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
