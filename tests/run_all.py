#!/usr/bin/env python3
"""Stdlib test runner (no pytest needed): import every tests/test_*.py and call
its test_* functions. Exit non-zero on the first failure. Used by CI and locally:
    venv/bin/python tests/run_all.py
"""
import importlib.util
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (ROOT, os.path.join(ROOT, "dashboard"), os.path.join(ROOT, "defense"), HERE):
    sys.path.insert(0, p)


def load(path):
    spec = importlib.util.spec_from_file_location(
        "t_" + os.path.basename(path)[:-3], path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    files = sorted(f for f in os.listdir(HERE)
                   if f.startswith("test_") and f.endswith(".py"))
    passed = failed = 0
    fails = []
    for f in files:
        mod = load(os.path.join(HERE, f))
        for name in sorted(dir(mod)):
            if not name.startswith("test_"):
                continue
            fn = getattr(mod, name)
            if not callable(fn):
                continue
            try:
                fn()
                passed += 1
                print("  PASS %s::%s" % (f, name))
            except Exception:  # noqa: BLE001
                failed += 1
                fails.append("%s::%s" % (f, name))
                print("  FAIL %s::%s" % (f, name))
                traceback.print_exc()
    print("\n%d passed, %d failed" % (passed, failed))
    if fails:
        print("failures:", ", ".join(fails))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
