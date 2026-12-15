"""pytest yerine: 'dosya::test' kimliklerini koşar (yalnız bu örnek için)."""

import importlib.util
import sys
import traceback
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
failed = 0
for ident in sys.argv[1:]:
    path, _, name = ident.partition("::")
    files = [Path(path)] if path.endswith(".py") else sorted(Path(path).rglob("test_*.py"))
    for f in files:
        spec = importlib.util.spec_from_file_location(f.stem + str(abs(hash(f))), f)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for test in [name] if name else [n for n in dir(mod) if n.startswith("test_")]:
            try:
                getattr(mod, test)()
                print(f"ok   {f}::{test}")
            except unittest.SkipTest as exc:
                print(f"skip {f}::{test} ({exc})")
            except Exception:
                failed += 1
                print(f"FAIL {f}::{test}")
                traceback.print_exc()
sys.exit(1 if failed else 0)
