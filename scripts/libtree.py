"""Planlı lib ağacı (arch/libs.yaml): tür, dosyalar, aşamalar. Plan kapısı ve layout check aynı kaydı okur.

Dosya yoksa planlama kapısı lib görevi varken durur; layout check eski projeyi bozmamak için susar.
Kısa dosya tek başına kusur değildir. Kusur bağlaşıklıktır: derin klasör, saf pakette alt paket, aynı kavramın
bölünmesi, boş aşama, torba ad.
"""
from __future__ import annotations

import re
from pathlib import Path

FILE = "arch/libs.yaml"
BAGS = frozenset({"utils", "common", "helpers", "misc", "util", "shared"})
ENGINE_NEED = ("engine.py", "ports.py", "config.py", "types.py", "testing.py")
PURE_FORBID = frozenset({"ports.py", "engine.py", "testing.py"})
NAME = re.compile(r"^[a-z][a-z0-9_]*$")
KEYS = frozenset({"kind", "purpose", "files", "stages"})


def read(project: Path, parse) -> tuple[dict | None, str | None]:
    """(veri, okuma hatası); dosya yoksa (None, None)."""
    path = project / FILE
    if not path.is_file():
        return None, None
    try:
        text = path.read_text(encoding="utf-8")
        if len(re.findall(r"(?m)^libs\s*:", text)) > 1:
            return None, "libs anahtarı birden çok kez yazılmış"
        data = parse(text) or {}
    except (OSError, ValueError) as exc:
        return None, f"okunamadı: {exc}"
    if not isinstance(data, dict):
        return None, "kök bir eşleme olmalı"
    libs = data.get("libs")
    if libs is None:
        return None, "libs yok"
    if not isinstance(libs, dict):
        return None, "libs bir eşleme olmalı"
    return data, None


def rows(data: dict | None) -> dict[str, dict]:
    if not data:
        return {}
    libs = data.get("libs") or {}
    return {str(k): v for k, v in libs.items() if isinstance(v, dict)}


def _files(spec: dict) -> list[str]:
    raw = spec.get("files") or []
    if isinstance(raw, str):
        raw = [raw]
    return [str(x).strip().lstrip("./") for x in raw if str(x).strip()]


def _stages(spec: dict) -> list[str]:
    raw = spec.get("stages") or []
    if isinstance(raw, str):
        raw = [raw]
    return [str(x).strip() for x in raw if str(x).strip()]


def _folder(rel: str) -> str:
    return rel.rpartition("/")[0]


def _stem(rel: str) -> str:
    name = rel.rpartition("/")[2]
    return name[:-3] if name.endswith(".py") else name


def plan_gaps(pkg: str, spec: dict | None) -> list[str]:
    """Planlanan ağacın kusurları. pkg `lib/<ad>` ya da yalnız addır."""
    name = pkg.split("/")[-1]
    label = f"lib/{name}"
    if spec is None:
        return [f"{label}: ağaç yok"]
    out = []
    extra = sorted(set(spec) - KEYS)
    if extra:
        out.append(f"{label}: bilinmeyen alan {', '.join(extra)}")
    kind = str(spec.get("kind") or "").strip()
    if kind not in ("pure", "engine"):
        out.append(f"{label}: tür pure ya da engine olmalı")
        return out
    if not str(spec.get("purpose") or "").strip():
        out.append(f"{label}: amaç yok")
    if name in BAGS:
        out.append(f"{label}: torba ad; işin adını kullan")
    files = _files(spec)
    stages = _stages(spec)
    if not files:
        out.append(f"{label}: dosya listesi yok")
        return out
    seen: set[str] = set()
    folders: dict[str, list[str]] = {}
    for rel in files:
        if rel in seen:
            out.append(f"{label}: {rel} iki kez yazılmış")
            continue
        seen.add(rel)
        if rel.startswith("/") or ".." in rel.split("/") or rel.endswith("/"):
            out.append(f"{label}: {rel} geçersiz yol")
            continue
        if rel == "__init__.py" or rel.endswith("/__init__.py"):
            continue
        depth = rel.count("/")
        if depth > 1:
            out.append(f"{label}: {rel} derin klasör")
            continue
        if kind == "pure" and depth:
            out.append(f"{label}: saf pakette alt klasör ({rel})")
            continue
        if kind == "pure" and rel in PURE_FORBID:
            out.append(f"{label}: saf pakette {rel} olmaz; motor gerekir")
        folders.setdefault(_folder(rel), []).append(rel)
        if depth == 1:
            stage = rel.split("/")[0]
            if stage in BAGS:
                out.append(f"{label}: {stage} torba ad")
            if stages and stage not in stages:
                out.append(f"{label}: {stage} aşaması stages listesinde yok")
    if kind == "engine":
        missing = [f for f in ENGINE_NEED if f not in seen]
        if missing:
            out.append(f"{label}: iskelet dosyası yok: {', '.join(missing)}")
        for stage in stages:
            if not NAME.match(stage):
                out.append(f"{label}: aşama adı bozuk: {stage}")
            kids = [f for f in files if f.startswith(stage + "/") and not f.endswith("/__init__.py")]
            if not kids:
                out.append(f"{label}: {stage} aşaması boş")
        listed = {f.split("/")[0] for f in files if "/" in f}
        for stage in sorted(listed - set(stages)):
            out.append(f"{label}: {stage} klasörü stages listesinde yok")
    elif stages:
        out.append(f"{label}: saf pakette aşama yok")
    for folder, group in folders.items():
        stems = [_stem(f) for f in group]
        for i, a in enumerate(stems):
            for b in stems[i + 1:]:
                if _same_concept(a, b):
                    left, right = sorted((a, b))
                    where = f"{folder}/" if folder else ""
                    out.append(f"{label}: {where}{left}.py ile {where}{right}.py aynı kavram; birleşir")
    return list(dict.fromkeys(out))


def _same_concept(a: str, b: str) -> bool:
    if a == b:
        return False
    if b.startswith(a + "_") or a.startswith(b + "_"):
        return True
    if "_" in a and "_" in b:
        pa, pb = a.split("_", 1)[0], b.split("_", 1)[0]
        return pa == pb and len(pa) >= 4
    return False


def code_gaps(project: Path, src: Path, name: str, spec: dict) -> list[str]:
    """Yazılmış paketin ağacı planla uyuşmuyorsa kusurlar. Paket klasörü yoksa boş (iskelet henüz açılmamış)."""
    pkg = src / "lib" / name
    label = f"lib/{name}"
    if not pkg.is_dir():
        return []
    planned = {f for f in _files(spec) if f != "__init__.py" and not f.endswith("/__init__.py")}
    actual = set()
    for path in pkg.rglob("*"):
        if not path.is_file() or path.name == "__init__.py" or "__pycache__" in path.parts:
            continue
        actual.add(path.relative_to(pkg).as_posix())
    out = []
    for rel in sorted(planned - actual):
        out.append(f"{label}: {rel} planda var, kodda yok")
    for rel in sorted(actual - planned):
        out.append(f"{label}: {rel} kodda var, planda yok")
    kind = str(spec.get("kind") or "")
    stages = _stages(spec)
    if kind == "engine":
        for stage in stages:
            gate = pkg / stage / "__init__.py"
            if (pkg / stage).is_dir() and not gate.is_file():
                out.append(f"{label}: {stage} kapısı yok")
        for child in pkg.iterdir():
            if child.is_dir() and child.name != "__pycache__" and child.name not in stages:
                out.append(f"{label}: {child.name} klasörü planda yok")
    elif kind == "pure":
        for child in pkg.iterdir():
            if child.is_dir() and child.name != "__pycache__":
                out.append(f"{label}: saf pakette alt klasör ({child.name})")
    return out


def preview_lines(pkg: str, spec: dict | None) -> list[str]:
    """Önizleme modül satırının altı: tür, aşama, dosyalar."""
    if spec is None:
        return ["          ağaç yok"]
    kind = str(spec.get("kind") or "?")
    stages = _stages(spec)
    files = [f for f in _files(spec) if f != "__init__.py" and not f.endswith("/__init__.py")]
    head = f"          {kind}" + (f"  aşama: {', '.join(stages)}" if stages else "")
    body = "          " + "  ".join(files) if files else "          dosya yok"
    return [head, body]
