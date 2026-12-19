"""Dağıtım haritası: compose servisleri.
Yalnız stdlib."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """deploymap kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _dm():
    if HOST is None:
        raise RuntimeError("bind(deploymap) çağrılmadı")
    return HOST


def _port(item: str) -> tuple[str, str] | None:
    """'127.0.0.1:${PORT:-55442}:5432' -> ('55442', '5432'); '5432' -> ('5432', '5432'); okunamazsa (aralık) None."""
    item = _dm()._VAR.sub(lambda m: m.group(1), _nocomment(item).strip().strip("'\"")).split("/")[0]
    parts = item.split(":")
    if not all(p.isdigit() for p in parts[-2:]) or not parts[-1].isdigit():
        return None
    return (parts[-2], parts[-1]) if len(parts) >= 2 and parts[-2].isdigit() else (parts[-1], parts[-1])

def _nocomment(s: str) -> str:
    """YAML satır sonu yorumu (' #') çıkar; tırnak içindeki # korunur."""
    quote = None
    for i, ch in enumerate(s):
        if ch in "'\"" and quote in (None, ch):
            quote = None if quote else ch
        elif ch == "#" and quote is None and (i == 0 or s[i - 1] in " \t"):
            return s[:i].rstrip()
    return s

def services_in(text: str) -> list[dict]:
    """YAML metnindeki her 'services:' bloğunun servisleri: ad, imaj, portlar, satır. Tam YAML okumaz; compose
    dosyası ve GitHub Actions iş servisleri için yeter (services: altındaki ilk girinti servis adlarıdır)."""
    lines = text.splitlines()
    out: list[dict] = []
    i = 0
    while i < len(lines):
        m = re.match(r"^(\s*)services:\s*(#.*)?$", lines[i])
        i += 1
        if not m:
            continue
        base, child, cur, in_ports = len(m.group(1)), None, None, None
        while i < len(lines):
            line = lines[i]
            if not line.strip() or line.lstrip().startswith("#"):
                i += 1
                continue
            ind = len(line) - len(line.lstrip())
            if ind <= base:
                break
            child = child or ind
            s = line.strip()
            s = _nocomment(s)
            if ind == child:
                n = re.match(r"^([\w.-]+):\s*(\{.*\})?\s*$", s)
                cur = {"name": n.group(1), "image": "", "ports": [], "line": i + 1} if n else None
                if cur:
                    out.append(cur)
                    m = re.search(r"\bimage:\s*([^,}]+)", n.group(2) or "")
                    cur["image"] = m.group(1).strip().strip("'\"").split("@")[0] if m else ""
                    m = re.search(r"\bports:\s*\[([^\]]*)\]", n.group(2) or "")
                    cur["ports"] = [x for x in (_port(v) for v in (m.group(1).split(",") if m else [])) if x]
                in_ports = None
            elif cur is not None:
                if in_ports is not None and ind >= in_ports and (s.startswith("-") or ind > in_ports):
                    item = s[1:].strip() if s.startswith("-") else s
                    long = re.match(r"^(published|target):\s*[\"']?(\d+)", item)
                    if long:   # uzun biçim: - target: 5432 / published: 55442 (sıra serbest)
                        if s.startswith("-") or not cur.get("_long"):
                            cur["_long"] = {}
                            cur["ports"].append(None)
                        cur["_long"][long.group(1)] = long.group(2)
                        tgt = cur["_long"].get("target")
                        cur["ports"][-1] = (cur["_long"].get("published", tgt), tgt) if tgt else None
                    elif s.startswith("-"):
                        cur.pop("_long", None)
                        p = _port(item)
                        if p and p not in cur["ports"]:
                            cur["ports"].append(p)
                    i += 1
                    continue
                in_ports = None
                key, _, val = s.partition(":")
                if key == "image":
                    cur["image"] = val.strip().strip("'\"").split("@")[0]
                elif key == "ports":
                    val = val.split("#")[0].strip()
                    if val.startswith("["):
                        for x in val.strip("[]").split(","):
                            p = _port(x)
                            if p and p not in cur["ports"]:
                                cur["ports"].append(p)
                    else:
                        in_ports = ind
            i += 1
    for s in out:
        s.pop("_long", None)
        s["ports"] = list(dict.fromkeys(x for x in s["ports"] if x))
    return out

def test_services(project: Path) -> tuple[list[dict], list[dict]]:
    """(servisler, başlatma betikleri). Servis: {name, image, ports: [(makine, container)], sources: [dosya:satır]};
    kaynaklar CI iş servisleri, development compose dosyası ve proje kökündeki compose dosyası. Betik:
    deploy/scripts/dev/ altında adında 'service' geçen betik ve 'up -d' ile başlattığı servisler."""
    found: dict[str, dict] = {}
    wf = project / ".github" / "workflows"
    paths = sorted(wf.glob("*.y*ml")) if wf.is_dir() else []
    paths += [project / r for r in _dm().SERVICE_SOURCES if (project / r).is_file()]
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        rel = path.relative_to(project).as_posix()
        for s in services_in(text):
            if rel.startswith(".github/") and not s["image"]:
                continue  # workflow'da 'services:' başka bir anlamda (ör. input) geçebilir
            d = found.setdefault(s["name"], {"name": s["name"], "image": "", "ports": [], "sources": []})
            d["image"] = d["image"] or s["image"]
            d["ports"] += [p for p in s["ports"] if p not in d["ports"]]
            d["sources"].append(f"{rel}:{s['line']}")
    scripts = []
    dev = project / _dm().ROOT / "scripts" / "dev"
    for path in sorted(dev.glob("*service*")) if dev.is_dir() else []:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        starts = []
        for m in re.finditer(r"\bup\s+(?:-\S+\s+)*([\w .-]+)", text):
            starts += [w for w in m.group(1).split() if w in found and w not in starts]
        scripts.append({"script": path.relative_to(project).as_posix(), "starts": starts})
    return sorted(found.values(), key=lambda d: d["name"]), scripts

def services_for_port(services: list[dict], port: str) -> list[dict]:
    """Makinede bu portu yayımlayan servisler (önce makine portu; yayın yoksa container portu)."""
    hit = [s for s in services if any(h == port for h, _ in s["ports"])]
    return hit or [s for s in services if any(c == port and h == c for h, c in s["ports"])]
