"""Test iddiası, atlama ve gövde karşılaştırması.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re
import subprocess

CLAIM_CALLS = ("raises", "warns", "expect", "fail")


def tests_root(cfg):
    return cfg.project / str((cfg.manifest.get("tests") or {}).get("root") or "tests")
CONDITIONAL_SKIPS = ("skipif", "skipIf", "skipUnless", "xfail")


def _call_name(call: ast.Call) -> str:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _skips(marks: list[ast.expr]) -> bool:
    """Koşulsuz atlama işareti: skip/skipTest; koşulu yazılmamış ya da sabit olan skipif/skipIf/skipUnless/xfail. Koşulu ifade
    olan (platforma bağlı) işaret atlama sayılmaz."""
    for m in marks:
        name = _call_name(m) if isinstance(m, ast.Call) else m.attr if isinstance(m, ast.Attribute) else m.id if isinstance(m, ast.Name) else ""
        cond = next(iter([*m.args, *(k.value for k in m.keywords if k.arg == "condition")]), None) if isinstance(m, ast.Call) else None
        fixed = cond is None or isinstance(cond, ast.Constant) and not isinstance(cond.value, str)   # dize koşul pytest'te ifadedir
        if name in ("skip", "skipTest") or name in CONDITIONAL_SKIPS and fixed:
            return True
    return False


def _claim_helpers(trees: list[ast.AST]) -> set[str]:
    """İddia taşıyan yardımcı adları (test olmayan işlevler; yardımcıyı çağıran yardımcı da, sabit noktaya kadar)."""
    fns = [n for t in trees for n in ast.walk(t) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("test_")]
    found: set[str] = set()
    while True:
        more = {f.name for f in fns if f.name not in found and _claims(f, found)}
        if not more:
            return found
        found |= more


def _claims(fn, helpers: set[str]) -> int:
    """İddia sayısı: sabit olmayan assert, assert* çağrısı (self.assertEqual, mock.assert_called_once), raises/warns/expect/fail,
    iddialı yardımcı (düz ad ya da self./cls. ile; svc.register gibi başka nesnenin metodu yardımcı sayılmaz). Koşulsuz
    atlanan test (işaret ya da gövdede doğrudan pytest.skip()/self.skipTest()) iddiasızdır."""
    direct = [x.value for x in fn.body if isinstance(x, ast.Expr) and isinstance(x.value, ast.Call)]
    if _skips(getattr(fn, "decorator_list", [])) or any(_call_name(c) in ("skip", "skipTest") for c in direct):
        return 0
    def helper(call: ast.Call) -> bool:
        f = call.func
        return (isinstance(f, ast.Name) or isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
                and f.value.id in ("self", "cls")) and _call_name(call) in helpers
    return sum(1 for x in ast.walk(fn) if (isinstance(x, ast.Assert) and not isinstance(x.test, ast.Constant))
               or (isinstance(x, ast.Call) and ((n := _call_name(x)).startswith("assert") or n in CLAIM_CALLS or helper(x))))


def _test_claims(text: str, shared: set[str] = frozenset()) -> dict[str, tuple[int, str]]:
    """Test kimliği (`test_x` ya da `Sınıf::test_x`) -> (iddia sayısı, gövde dökümü). Yalnız modül ve sınıf gövdesi taranır
    (iç içe işlev test değildir); modülde ya da sınıfta koşulsuz atlama (işaret ya da pytestmark) içindeki testleri iddiasız yapar."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    helpers = _claim_helpers([tree]) | shared
    def marked(body) -> bool:   # pytestmark = pytest.mark.skip ya da [..., pytest.mark.skip]
        return any(isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in n.targets)
                   and _skips(n.value.elts if isinstance(n.value, (ast.List, ast.Tuple)) else [n.value]) for n in body)
    out: dict[str, tuple[int, str]] = {}
    def scan(body, prefix: str, skipped: bool) -> None:
        for n in body:
            if isinstance(n, ast.ClassDef):
                scan(n.body, f"{prefix}{n.name}::", skipped or _skips(n.decorator_list) or marked(n.body))
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_"):
                out[prefix + n.name] = (0 if skipped else _claims(n, helpers), ast.dump(ast.Module(n.body, [])))   # gövde: ad değişse de aynı
    scan(tree.body, "", marked(tree.body))
    return out


def test_changes(cfg, base: str, files: list[str]) -> tuple[list[str], list[str]]:
    """İşin değiştirdiği Python test dosyaları (pytest'in topladığı adlar): (sorunlar, onay gerekçeleri). Yeni ya da değişen test
    iddiasızsa sorun (yazar düzeltir); tabandaki testler toplamda azaldıysa ya da iddiaları düştüyse gerekçe (kapıyı yeşile
    boyamanın yolu; ad değişikliği ve taşıma toplamı düşürmez)."""
    troot = tests_root(cfg).relative_to(cfg.project).as_posix() + "/"
    collected = lambda f: f.startswith(troot) and re.fullmatch(r"test_.*\.py|.*_test\.py", f.rsplit("/", 1)[-1])
    tests = [f for f in files if collected(f)]
    if not tests:
        return [], []
    trees = []
    for f in tests_root(cfg).rglob("*.py"):   # conftest ve yardımcı modüllerdeki iddialı yardımcılar
        if not collected(f.relative_to(cfg.project).as_posix()):
            try:
                trees.append(ast.parse(f.read_text(encoding="utf-8")))
            except (SyntaxError, OSError, UnicodeDecodeError):
                pass
    shared = _claim_helpers(trees)
    before: dict[str, tuple[int, str]] = {}
    after: dict[str, tuple[int, str]] = {}
    for f in tests:
        old = subprocess.run(["git", "show", f"{base}:./{f}"], cwd=cfg.project, capture_output=True, text=True)
        if old.returncode == 0:
            before |= {f"{f}::{n}": v for n, v in _test_claims(old.stdout, shared).items()}
        if (cfg.project / f).exists():
            after |= {f"{f}::{n}": v for n, v in _test_claims((cfg.project / f).read_text(encoding="utf-8"), shared).items()}
    problems = [f"iddiasız test: {k} (iddia yok: assert, assert*, raises ya da iddialı yardımcı; atlanan test de iddiasızdır)"
                for k, (n, dump) in after.items() if n == 0 and before.get(k, (0, ""))[1] != dump]
    had, has = sum(n for n, _ in before.values()), sum(n for n, _ in after.values())
    if len(after) >= len(before) and has >= had:
        return problems, []
    moved = {dump for _, dump in after.values()}
    gone = [k for k, (_, dump) in before.items() if k not in after and dump not in moved]   # gövdesi başka adla duran taşınmıştır
    weaker = [f"{k} ({n}→{after[k][0]})" for k, (n, _) in before.items() if k in after and after[k][0] < n]
    return problems, [f"testler zayıfladı (test {len(before)}→{len(after)}, iddia {had}→{has}): "
                      + ", ".join([*(f"silindi {x}" for x in gone[:5]), *(f"iddia azaldı {x}" for x in weaker[:5])])]


def _test_bodies(text: str) -> dict[str, str]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    return {n.name: ast.dump(n) for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")}
