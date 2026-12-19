"""Dağıtım haritası: öneri, tahmin ve sır dosyaları.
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


def kebab(name: str) -> str:
    """Deploy_Prod.sh -> deploy-prod.sh"""
    stem, dot, ext = name.rpartition(".") if "." in name else (name, "", "")
    stem = stem.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU"))
    stem = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", stem)
    stem = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
    return stem + dot + ext.lower()

def suggest(inner: str, spec: "Spec | None" = None) -> str | None:
    """deploy/ köküne göre bir yolun standarttaki yeri (bilinen eski yerlerden); yoksa None. Doğru yerdeki dosyaya
    öneri yapılmaz; ad değişikliği (site-staging.conf -> staging.conf) yalnız eski yerden taşınırken önerilir.
    spec verilirse compose adı senaryoya göre seçilir (single: compose.yaml; öbürleri: compose.<ortam>.yaml)."""
    new, moved = inner, False
    for old, dst in _dm().MOVES:
        if old.endswith("/") and new.startswith(old):
            new, moved = dst + new[len(old):], True
            break
        if new == old:
            new, moved = dst, True
            break
    parts = new.split("/")
    if parts[0] == "docker" and len(parts) > 2:
        if parts[1] in _dm().MONITORING_TOOLS:
            new, moved = "monitoring/" + "/".join(parts[1:]), True
        elif parts[1] in ("postgres", "db", "database"):
            new, moved = "data/" + "/".join(parts[2:]), True
        elif parts[1] in ("nginx", "cloudflare", "cloudflared"):
            new, moved = "edge/" + ("nginx" if parts[1] == "nginx" else "cloudflare") + "/" + "/".join(parts[2:]), True
    m = re.fullmatch(r"(?:docker/)?(docker-)?compose(?:[.-]([a-z]+))?\.(ya?ml)", new)
    if m:
        env = _dm().ENV_ALIASES.get(m.group(2) or "", m.group(2))
        legacy = bool(m.group(1)) or not new.startswith("docker/")
        if env is None:
            # eski tek dosya: single'da compose.yaml; öbür senaryolarda yerel servisler (sunucu dosyası ayrıca yazılır).
            # Yerindeki docker/compose.yaml senaryo büyürken taşınmaz: bölünür (deploy-init söyler).
            target = "docker/compose.yaml" if spec is None or spec.scenario == "single" else (
                "docker/compose.development.yaml" if legacy else new)
        elif spec is not None and spec.scenario == "single" and env not in ("monitoring",):
            target = new   # single'da ortam dosyası olmaz: compose.yaml'a birleştirilir (insan kararı)
        else:
            target = f"docker/compose.{env}.yaml"
        new = target
    parts = new.split("/")
    if parts[0] == "scripts" and parts[-1] != "README.md":
        if len(parts) == 2:
            group = next((g for g, keys in _dm().SCRIPT_HINTS if any(k in kebab(parts[1]).split("-") or kebab(parts[1]).startswith(k) for k in keys)), None)
            if group and not kebab(parts[1]).startswith("."):
                new, moved = f"scripts/{group}/{kebab(parts[1])}", True
        elif parts[1] in _dm().SCRIPT_GROUPS and not _dm().KEBAB.match(parts[-1]) and _dm().KEBAB.match(kebab(parts[-1])):
            new, moved = "/".join(parts[:-1] + [kebab(parts[-1])]), True
    m = re.fullmatch(r"edge/nginx/conf\.d/[a-z0-9-]*?-(staging|production|qa)\.conf", new)
    if m and moved:
        new = f"edge/nginx/conf.d/{m.group(1)}.conf"
    return new if new != inner else None

def suggest_workflow(name: str) -> str | None:
    """Eski workflow adı -> standart adı (ci.yml -> test.yml, prod.yaml -> production.yml); yoksa None."""
    stem, _, ext = name.rpartition(".")
    if ext not in ("yml", "yaml"):
        return None
    stem = _dm().ENV_ALIASES.get(stem, stem)
    if stem in ("ci", "tests", "test"):
        stem = "test"
    elif stem not in _dm().KNOWN_ENVS and stem != "deploy":
        return None
    target = f"{stem}.yml"
    return target if target != name else None

# ── Proje okuma ──────────────────────────────────────────────────────────────────────────────
def files(project: Path) -> list[str]:
    """deploy/ ve .github/workflows/ altındaki dosyalar (git'in yok saydıkları hariç), proje köküne göre."""
    base = project / _dm().ROOT
    if not base.is_dir() and not (project / _dm().WF).is_dir():
        return []
    try:
        out = subprocess.run(["git", "-C", str(project), "ls-files", "-z", "-co", "--exclude-standard", "--", _dm().ROOT, _dm().WF],
                             capture_output=True, text=True, timeout=30)
        if out.returncode == 0:
            rows = [r for r in out.stdout.split("\0") if r and (project / r).is_file()]
            return sorted(r for r in rows if not _dm().SKIP_PARTS & set(r.split("/")) and r.rsplit("/", 1)[-1] not in _dm().JUNK)
    except (OSError, subprocess.SubprocessError):
        pass
    wf = project / _dm().WF
    extra = [p for p in wf.iterdir() if p.is_file()] if wf.is_dir() else []
    return sorted(p.relative_to(project).as_posix() for p in [*base.rglob("*"), *extra]
                  if p.is_file() and not _dm().SKIP_PARTS & set(p.relative_to(project).parts) and not p.name.endswith(".pyc")
                  and p.name not in _dm().JUNK)

def guess(project: Path) -> str | None:
    """deploy bloğu yokken var olan dosyalardan senaryo tahmini (yalnız öneri)."""
    names = {Path(suggest(r[len(_dm().ROOT) + 1:]) or r).name for r in files(project) if r.startswith(_dm().ROOT + "/")}
    if "compose.staging.yaml" in names or "compose.staging.yml" in names:
        return "staged"
    if {"compose.production.yaml", "compose.production.yml"} & names:
        return "local-prod"
    if {"compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"} & names:
        return "single"
    return None

def tracked(project: Path) -> set[str]:
    try:
        out = subprocess.run(["git", "-C", str(project), "ls-files", "-z"], capture_output=True, text=True, timeout=30)
        return set(out.stdout.split("\0")) if out.returncode == 0 else set()
    except (OSError, subprocess.SubprocessError):
        return set()

def p4_text(rel: str, kept: set[str]) -> str:
    if rel in kept:
        return ("sır dosyası depoya kayıtlı: git rm --cached " + rel + " ve .gitignore'a ekle; sır git geçmişinde kalır, "
                "değerleri değiştir (rotate)")
    return _dm().P4_TEXT

def secret_files(project: Path) -> list[str]:
    """Depoya girebilecek sır dosyaları (.env, .env.<ad>; örnekler hariç): git'in yok saymadığı her yerde."""
    try:
        out = subprocess.run(["git", "-C", str(project), "ls-files", "-z", "-co", "--exclude-standard"],
                             capture_output=True, text=True, timeout=30)
        rows = out.stdout.split("\0") if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        rows = None
    if rows is None:
        rows = [p.name for p in project.glob(".env*")]
    return sorted(r for r in rows if r and _dm().SECRET.match(r.rsplit("/", 1)[-1]) and not r.endswith(_dm().SECRET_OK)
                  and not _dm().SKIP_PARTS & set(r.split("/")))
