"""Akış ve sözleşme değişikliği kapıları.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
import json
import subprocess
from pathlib import Path

HOST = None


def bind(mod) -> None:
    """archmap.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _am():
    if HOST is None:
        raise RuntimeError("bind(archmap) çağrılmadı")
    return HOST


# ── Taban listesi ve sözleşme değişiklikleri ──────────────────────────────────────────────────





def flow_changes(cfg, base: str, files: list[str]) -> list[tuple[str, str, str]]:
    """Değişen akış dosyalarındaki her akış: (dosya, anahtar, tür). Tür: describe, sync, intent (eklendi/silindi dahil)."""
    af = _archfacts()
    out = []
    for f in files:
        if not (f.startswith(_am().FLOWS_DIR + "/") and f.endswith(".yaml")):
            continue
        old_text = _am().subprocess.run(["git", "show", f"{base}:./{f}"], cwd=cfg.project, capture_output=True, text=True)
        path = cfg.project / f
        try:
            old = (cfg.parse_yaml(old_text.stdout) or {}) if old_text.returncode == 0 else {}
            new = (cfg.parse_yaml(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}
        except ValueError:
            out.append((f, "*", "intent"))
            continue
        old, new = (old if isinstance(old, dict) else {}), (new if isinstance(new, dict) else {})
        for key in sorted(set(old) | set(new)):
            if key not in old or key not in new:
                out.append((f, key, "intent"))
            elif old[key] != new[key]:
                kind = af.change_kind(old[key], new[key])
                if kind != "intent" and af.rebound_tests(old[key], new[key]):
                    # dolu bağı çevirmek niyet düzeyindedir; yalnız bağlar değiştiyse özgül tür (test görevi plan onayıyla kapatır)
                    kind = "rebind" if af.tests_only(old[key], new[key]) else "intent"
                elif kind == "describe" and af.bound_only(old[key], new[key]):
                    kind = "bind"   # yalnız bağsız dallar teste bağlandı
                elif kind in ("sync", "describe") and newly_bound(af, old[key], new[key]):
                    kind = "mixed"   # eşitlemeyle birlikte dal bağlandı: bağlama eşitlemenin arkasına saklanmaz (katı sınıfta insana)
                out.append((f, key, kind))
    return out


_AF = None


def _archfacts():
    global _AF
    if _AF is not None:
        return _AF
    import importlib.util
    spec = importlib.util.spec_from_file_location("nightshift_archfacts", _am().Path(__file__).with_name("archfacts.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _AF = mod
    return mod


def newly_bound(af, old, new) -> bool:
    """Bağsız bir dal (boş, eksik, TODO) bu değişiklikte teste bağlandı."""
    was, now = old.get("outcomes") or {}, new.get("outcomes") or {}
    return isinstance(was, dict) and isinstance(now, dict) and any(
        isinstance(oc, dict) and not af._bound(oc) and af._bound(now.get(n) or {}) for n, oc in was.items())


def contract_changes(cfg, p: _am().Project, base: str, strict: bool = False) -> list[str]:
    """Onay gerektiren değişiklikler: akış niyeti (dal, hata kodu, giriş, test bağı, yeni paket), taban listesinin büyümesi,
    akış testinin değişmesi ya da silinmesi. Yalnız açıklama ya da adımları koda eşitleme onay istemez (inceleyici görür);
    strict (yüksek risk) her akış dosyası değişikliğinde onay ister."""
    out = []
    files = _am().changed_files(cfg, base)
    src_prefix = cfg.src.relative_to(cfg.project).as_posix() + "/"
    def test_reason(f: str, key: str, kind: str) -> str:   # hangi akış olduğu gerekçede (test görevi kendi akışında plan onayıyla kapanır)
        verb = "bağı değişti" if kind == "rebind" else "bağlandı"
        return f"akış testi {verb}: {f}::{key} ({f[len(_am().FLOWS_DIR) + 1:-len('.yaml')].replace('/', '.')}.{key})"
    rebind = lambda f, key: test_reason(f, key, "rebind")
    changes = flow_changes(cfg, base, files)
    if strict:   # yüksek risk: her akış dosyası değişikliği onay ister; yalnız test bağları değiştiyse gerekçe bunu söyler
        for f in files:
            if not f.startswith(_am().FLOWS_DIR + "/"):
                continue
            mine = [(key, kind) for g, key, kind in changes if g == f]
            if mine and all(kind in ("rebind", "bind") for _, kind in mine):
                out += [test_reason(f, key, kind) for key, kind in mine]
            elif mine and all(kind in ("sync", "describe") for _, kind in mine):   # hangi akışlar: plan onayı işin kendi akışlarını kapsar
                stem = f.removeprefix(f"{_am().FLOWS_DIR}/").removesuffix(".yaml").replace("/", ".")
                ids = ", ".join(f"{stem}.{key}" for key, _ in mine)
                out.append(f"akış adımları koda eşitlendi: {f} ({ids})")
            else:
                out.append(f"akış sözleşmesi değişti: {f}")
    else:
        for f, key, kind in changes:
            if kind == "intent":
                out.append(f"akış niyeti değişti: {f} {key}")
            elif kind == "rebind":
                out.append(rebind(f, key))
    for f in files:   # dış sözleşme: *Out'tan alan çıkmaz/tip değişmez, *In'e zorunlu alan eklenmez (istemci kırılır)
        if f.startswith(src_prefix + "features/") and f.endswith("/schema.py"):
            old = _am().subprocess.run(["git", "show", f"{base}:./{f}"], cwd=cfg.project, capture_output=True, text=True)
            now = cfg.project / f
            breaks = _am().schema_breaks(old.stdout if old.returncode == 0 else "", now.read_text(encoding="utf-8") if now.exists() else "")
            out += [f"API sözleşmesi kırıldı: {f} {x}" for x in breaks if _am().published(cfg, base, f, _am().re.split(r"[ .]", x, maxsplit=1)[0])]
    if _am().BASELINE in files:
        old = _am().subprocess.run(["git", "show", f"{base}:./{_am().BASELINE}"], cwd=cfg.project, capture_output=True, text=True)
        key = _am().baseline_key
        before = {key(x) for x in _am().json.loads(old.stdout)} if old.returncode == 0 and old.stdout.strip() else set()
        grown = {key(x) for x in _am().load_baseline(cfg)} - before
        if grown:
            out.append(f"taban listesi {len(grown)} ihlal büyüdü")
    # Tabandaki akışların sonuç testleri değişti ya da silindi mi
    old_flows: dict[str, list[str]] = {}   # akış testi adı -> onu bağlayan akış kimlikleri
    flows_at = _am().FLOWS_DIR + "/"
    for path in _am().subprocess.run(["git", "ls-tree", "-r", "--name-only", base, flows_at], cwd=cfg.project,
                               capture_output=True, text=True).stdout.split():
        if path.endswith(".yaml"):
            text = _am().subprocess.run(["git", "show", f"{base}:./{path}"], cwd=cfg.project, capture_output=True, text=True).stdout
            try:
                data = cfg.parse_yaml(text) or {}
            except ValueError:
                continue
            prefix = path[len(flows_at):-len(".yaml")].replace("/", ".")
            for key, spec in data.items():
                if isinstance(spec, dict):
                    for oc in (spec.get("outcomes") or {}).values():
                        if isinstance(oc, dict) and oc.get("test"):
                            ids = old_flows.setdefault(str(oc["test"]), [])
                            if f"{prefix}.{key}" not in ids:
                                ids.append(f"{prefix}.{key}")
    if not old_flows:
        return out
    troot = _am().tests_root(cfg).relative_to(cfg.project).as_posix() + "/"
    changed_tests = [f for f in files if f.startswith(troot) and f.endswith(".py")]
    for f in changed_tests:
        old = _am().subprocess.run(["git", "show", f"{base}:./{f}"], cwd=cfg.project, capture_output=True, text=True)
        if old.returncode != 0:
            continue
        before = _am()._test_bodies(old.stdout)
        after = _am()._test_bodies((cfg.project / f).read_text(encoding="utf-8")) if (cfg.project / f).exists() else {}
        for name in old_flows:
            if name in before and before[name] != after.get(name):
                out.append(f"akış testi {'silindi' if name not in after else 'değişti'}: {f}::{name} ({', '.join(old_flows[name])})")
    return out





