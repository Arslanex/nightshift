"""layout mutate: hedef fonksiyonlara küçük mutasyon uygular, takımı koşar, yaşayanları basar.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import base64
import hashlib
import itertools
import json
import os
import re
import shlex
import signal
import subprocess
import time
from pathlib import Path

LAYOUT = None

FLIP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
        ast.Is: ast.IsNot, ast.IsNot: ast.Is, ast.In: ast.NotIn, ast.NotIn: ast.In}
LOG_CALLS = {"debug", "info", "warning", "error", "exception", "critical", "print"}   # silinmesi davranış değildir
NORMALIZERS = {"strip", "lower"}


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar: load, LayoutError, archmap, NIGHTSHIFT."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("mutate.bind(layout) çağrılmadı")
    return LAYOUT


def mutants(src: str, lines: set[int] | None = None) -> list[dict]:
    """Kaynaktaki küçük mutasyonlar (stdlib ast): karşılaştırma sınırı ve yönü, sayı sabiti, `and`/`or` teriminin düşmesi,
    `not`'un düşmesi, `raise` ve çağrı deyiminin silinmesi, metin normalleştirmenin (strip, lower) düşmesi.
    lines verilirse yalnız o satırlara değen fonksiyonlarda. Konumlar UTF-8 bayttır (ast kolonları gibi)."""
    raw = src.encode()
    starts = [0]
    for ln in raw.splitlines(keepends=True):
        starts.append(starts[-1] + len(ln))
    pos = lambda n: (starts[n.lineno - 1] + n.col_offset, starts[n.end_lineno - 1] + n.end_col_offset)
    seg = lambda n: raw[slice(*pos(n))].decode()
    out, seen = [], set()

    def add(fn, node, new):
        a, b = pos(node)
        out.append({"fn": fn, "line": node.lineno, "start": a, "end": b, "old": seg(node), "new": new})

    for fn in (n for n in ast.walk(ast.parse(src)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        if lines is not None and not lines & set(range(fn.lineno, fn.end_lineno + 1)):
            continue
        doc = fn.body[0] if fn.body and isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant) else None
        for node in ast.walk(fn):
            if id(node) in seen or node is doc or node in fn.decorator_list:
                continue
            seen.add(id(node))
            if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in FLIP:
                add(fn.name, node, ast.unparse(ast.Compare(node.left, [FLIP[type(node.ops[0])]()], node.comparators)))
                for k in node.comparators:
                    if isinstance(k, ast.Constant) and type(k.value) is int:
                        add(fn.name, k, str(k.value + 1))
            elif isinstance(node, ast.BoolOp):
                for i in range(len(node.values)):
                    rest = node.values[:i] + node.values[i + 1:]
                    add(fn.name, node, "(" + ast.unparse(rest[0] if len(rest) == 1 else ast.BoolOp(node.op, rest)) + ")")
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                add(fn.name, node, "(" + seg(node.operand) + ")")
            elif isinstance(node, ast.Raise):
                add(fn.name, node, "pass")
            elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                f = node.value.func
                if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")) not in LOG_CALLS:
                    add(fn.name, node, "pass")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in NORMALIZERS \
                    and not node.args and not node.keywords:
                add(fn.name, node, "(" + seg(node.func.value) + ")")
    return out


def changed_lines(cfg, rel: str, since: str) -> set[int] | None:
    """since'ten bu yana değişen satırlar (git diff -U0); dosya o commit'te yoksa None (hepsi)."""
    res = subprocess.run(["git", "diff", "-U0", since, "--", rel], cwd=cfg.project, capture_output=True, text=True)
    if res.returncode != 0:
        return None
    tracked = subprocess.run(["git", "cat-file", "-e", f"{since}:./{rel}"], cwd=cfg.project, capture_output=True).returncode == 0
    if not tracked:   # o commit'te yoktu (yeni ya da izlenmeyen dosya): hepsi değişmiş sayılır
        return None
    got = set()
    for m in re.finditer(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", res.stdout, re.M):
        start, count = int(m.group(1)), int(m.group(2) or 1)
        got.update(range(start, start + max(count, 1)))   # yalnız silinen satır: komşusu
    return got


def restore_mutation(cfg) -> str | None:
    """Yarıda öldürülen mutasyon koşusunun dosyasını geri yazar; yalnız dosya hâlâ mutasyonlu metinse (kullanıcı o arada
    değiştirdiyse ezmez, uyarır). Yedek: .claude/mutate-backup.json."""
    backup = cfg.project / ".claude" / "mutate-backup.json"
    if not backup.is_file():
        return None
    b = json.loads(backup.read_text(encoding="utf-8"))
    path = cfg.project / b["file"]
    now, original = path.read_bytes() if path.is_file() else b"", base64.b64decode(b["original"])
    if now == original:   # geri yazma bitmişti, yalnız yedek kalmış
        backup.unlink()
        return None
    if hashlib.sha256(now).hexdigest() != b["mutated"]:
        backup.unlink()
        return f"uyarı: yarıda kalan mutasyon yedeği atıldı: {b['file']} o arada değişmiş, geri yazılmadı"
    path.write_bytes(original)
    backup.unlink()   # önce yaz, sonra sil: yazma kesilirse yedek kalır
    return f"yarıda kalan mutasyon geri alındı: {b['file']}"


def mutate(project: Path, targets: list[str], since: str | None = None, limit: int = 20, minutes: float = 10) -> dict:
    """layout mutate: hedef dosyalardaki (ya da paketlerdeki) fonksiyonlara mutasyon uygular ve bütün takımı (tests.run)
    koşar. Takım geçerse mutasyon yaşadı: o değişikliği fark eden test yok (ya da mutasyon eşdeğer; insan karar verir).
    Dosya yerinde değişir, bayt olarak geri yazılır; yarıda öldürülen koşunun yedeği bir sonraki koşuda geri alınır.
    since verilirse yalnız o commit'ten beri değişen satırlara değen fonksiyonlar."""
    lay = _lay()
    cfg = lay.load(project)
    tpl = (cfg.manifest.get("tests") or {}).get("run")
    if cfg.ts or not tpl:
        raise lay.LayoutError("mutasyon koşamaz: " + ("frontend projesi" if cfg.ts else f"{lay.MANIFEST} tests.run tanımlı değil"))
    notes = [n for n in [restore_mutation(cfg)] if n]
    backup = cfg.project / ".claude" / "mutate-backup.json"
    src = cfg.src.relative_to(cfg.project).as_posix()
    files: list[str] = []
    for t in targets:
        t = t.strip("/")
        path = cfg.project / t if (cfg.project / t).exists() else cfg.src / t
        found = [path] if path.is_file() else sorted(path.rglob("*.py")) if path.is_dir() else []
        if not found:
            raise lay.LayoutError(f"hedef yok: {t} (proje-göreli dosya ya da katman/paket)")
        files += [f.relative_to(cfg.project).as_posix() for f in found]
    files = [f for f in dict.fromkeys(files) if f.endswith(".py") and f.startswith(src + "/")]
    full = lay.archmap().tests_root(cfg).relative_to(cfg.project).as_posix()
    line = tpl.replace("{ids}", shlex.quote(full))
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    budget, began = minutes * 60, time.monotonic()
    rc, _ = lay.NIGHTSHIFT.run_limited(line, cfg.project, budget, capture=True, env=env)
    if rc != 0:
        raise lay.LayoutError(f"mutasyon koşmadı: takım mutasyonsuz hâlde geçmiyor ({line})")
    each = max(10.0, 3 * (time.monotonic() - began))
    queues: dict[str, list[dict]] = {}
    for rel in files:
        raw = (cfg.project / rel).read_bytes()
        try:
            found = mutants(raw.decode("utf-8"), changed_lines(cfg, rel, since) if since else None)
        except (SyntaxError, UnicodeDecodeError, ValueError):   # BOM, bozuk kodlama: dosya atlanır
            notes.append(f"atlandı (okunamadı): {rel}")
            continue
        for m in found:
            queues.setdefault(f"{rel}:{m['fn']}", []).append({**m, "file": rel, "raw": raw})
    order = [m for batch in itertools.zip_longest(*queues.values()) for m in batch if m]   # fonksiyonlar arasında sırayla
    result = {"since": since, "tried": 0, "killed": 0, "survived": [], "untried": 0, "notes": notes}

    def stop(signum, _frame):
        raise KeyboardInterrupt(f"sinyal {signum}")
    old = {s: signal.signal(s, stop) for s in (signal.SIGTERM, signal.SIGHUP)}
    try:
        for m in order:
            left = budget - (time.monotonic() - began)
            if result["tried"] >= limit or left <= 0:
                result["untried"] += 1
                continue
            path, raw = cfg.project / m["file"], m["raw"]
            new = raw[:m["start"]] + m["new"].encode() + raw[m["end"]:]
            try:
                ast.parse(new)
            except SyntaxError:
                continue
            backup.parent.mkdir(exist_ok=True)
            backup.write_text(json.dumps({"file": m["file"], "original": base64.b64encode(raw).decode(),
                                          "mutated": hashlib.sha256(new).hexdigest()}), encoding="utf-8")
            try:
                path.write_bytes(new)
                for pyc in (path.parent / "__pycache__").glob(f"{path.stem}.*.pyc"):
                    pyc.unlink()
                result["tried"] += 1
                rc, _ = lay.NIGHTSHIFT.run_limited(line, cfg.project, min(each, left), capture=True, env=env)
            finally:
                blocked = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGHUP, signal.SIGINT})   # geri yazma yarıda kesilmesin
                try:
                    path.write_bytes(raw)
                    backup.unlink(missing_ok=True)
                finally:
                    signal.pthread_sigmask(signal.SIG_SETMASK, blocked)
            if rc == 0:
                result["survived"].append({"loc": f"{m['file']}:{m['line']}", "fn": m["fn"], "old": " ".join(m["old"].split())[:80],
                                           "new": " ".join(m["new"].split())[:80]})
            else:   # kalan test ya da süre aşımı (sonsuz döngü)
                result["killed"] += 1
    finally:
        for s, h in old.items():
            signal.signal(s, h)
    return result


def mutate_lines(r: dict) -> list[str]:
    head = (f"mutasyon: {r['tried']} denendi, {r['killed']} öldü, {len(r['survived'])} yaşadı"
            + (f", {r['untried']} denenmedi (sınır ya da süre)" if r["untried"] else "")
            + (f" · {r['since'][:10]}'den beri değişen fonksiyonlar" if r["since"] else ""))
    out = [head] + [f"  {n}" for n in r["notes"]]
    out += [f"  yaşadı  {s['loc']}  {s['fn']}: `{s['old']}` → `{s['new']}`" for s in r["survived"]]
    if r["survived"]:
        out.append("yaşayan mutasyon: testler bu değişikliği fark etmedi; davranışı sınayan testi ekle ya da mutasyon eşdeğerse geç")
    return out
