"""Make project packages importable under pytest (paths added for plain runs too)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "dashboard"), os.path.join(ROOT, "defense")):
    if p not in sys.path:
        sys.path.insert(0, p)
