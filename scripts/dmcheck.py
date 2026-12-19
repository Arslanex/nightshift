"""Dağıtım haritası: denetim, taşıma ve komutlar.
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


def check(project: Path, block, sql: bool = False, where: str = "arch/architecture.yaml") -> tuple[list, list]:
    """(hatalar, uyarılar): her biri (kod, yol, ileti). Blok yoksa yalnız P0 uyarısı ve P4 hatası.
    sql: projenin profili sql; blok varsa veritabanı rolleri de denetlenir (P10). Blok varsa kodla uyum da (P11)."""
    kept = _dm().tracked(project)
    errors, warns = [("P4", r, _dm().p4_text(r, kept)) for r in _dm().secret_files(project)], []
    present = _dm().files(project)
    if block is None:
        if any(r.startswith(_dm().ROOT + "/") for r in present):
            g = _dm().guess(project)
            warns.append(("P0", _dm().ROOT, f"deploy/ var ama {where}'da deploy: bloğu yok; senaryo kullanıcıyla seçilir "
                          f"(/nightshift:shape){f', dosyalardan tahmin: {g}' if g else ''}; taşıma önerileri: nightshift layout deploy (uyarı)"))
        for rel in present:   # bloksuz: sır dosyası hata; yanlış yerdeki seed yalnız uyarı (blok seçilince hata)
            for c, m in _dm().classify(rel, None):
                (errors if c == "P4" else warns).append((c, rel, m if c == "P4" else m + " (uyarı)"))
        return sorted(set(errors)), sorted(set(collapse_seed(warns)))
    try:
        spec = _dm().parse_spec(block)
    except ValueError as exc:
        return [("P9", where, f"deploy bloğu geçersiz: {exc}")], warns
    for rel in present:
        errors += [(c, rel, m) for c, m in _dm().classify(rel, spec)]
    errors = collapse_seed(errors)
    for rel in _dm().required(spec):
        p = project / rel
        if not p.is_file():
            why = _dm().purpose(rel)
            errors.append(("P1", rel, f"zorunlu dosya yok{': ' + why if why else ''} (iskelet: nightshift layout deploy-init)"))
        elif _dm().TODO in _head(p) or _dm().TODO_OLD in _head(p):
            warns.append(("P8", rel, "iskelet doldurulmamış (nightshift:todo işareti duruyor) (uyarı)"))
    for app in spec.apps:
        for p in sorted((project / app).glob("Dockerfile.*")) if (project / app).is_dir() else []:
            warns.append(("P7", p.relative_to(project).as_posix(), "tek Dockerfile kullan; ortam farkı build target ile (uyarı)"))
    walk = _dm()._walk(project)
    if sql:
        warns += _dm().db_warnings(project, present, walk)
    warns += _dm().drift_warnings(project, walk)
    return sorted(set(errors)), sorted(set(warns))

def collapse_seed(rows: list) -> list:
    """Yanlış yerdeki seed klasörü dosya dosya değil, klasör başına tek satır."""
    out, seen = [], {}
    for c, rel, m in rows:
        if c != "P5":
            out.append((c, rel, m))
            continue
        parts = rel.split("/")
        key = "/".join(parts[:parts.index("seed") + 1])
        seen[key] = (seen.get(key, (0, m))[0] + 1, m)
    tail = " (uyarı)"
    out += [("P5", key, (m[:-len(tail)] + f" ({n} dosya)" + tail) if m.endswith(tail) else f"{m} ({n} dosya)")
            for key, (n, m) in seen.items()]
    return out

def group_moves(rows: list[tuple[str, str]], present: list[str] | None = None,
                project: Path | None = None) -> list[tuple[str, str, int]]:
    """Taşımaları klasör başına toplar: (eski, yeni, dosya sayısı); tek dosyalık ad değişikliği kendi satırında.
    Klasör satırı yalnız o klasörün bütün dosyaları aynı yere gidiyorsa yazılır (present: deploy/ dosyaları)."""
    moved = dict(rows)
    present = present if present is not None else list(moved)
    groups: dict[tuple[str, str], int] = {}
    for old, new in rows:
        o, n = old.split("/"), new.split("/")
        while len(o) > 1 and len(n) > 1 and o[-1] == n[-1]:
            o2, n2 = o[:-1], n[:-1]
            if o2 == n2[:len(o2)] or n2 == o2[:len(n2)]:
                break
            po, pn = "/".join(o2) + "/", "/".join(n2) + "/"
            if any(r.startswith(po) and moved.get(r) != pn + r[len(po):] for r in present):
                break   # klasörde yerinde kalan ya da başka yere giden dosya var
            if project is not None and (project / pn).exists():
                break   # hedef klasör var: 'git mv eski yeni' eskiyi yeninin içine koyar; dosya dosya taşınır
            o, n = o2, n2
        whole = "/".join(o) == old
        key = ("/".join(o) + ("" if whole else "/"), "/".join(n) + ("" if whole else "/"))
        groups[key] = groups.get(key, 0) + 1
    return [(o, n, c) for (o, n), c in sorted(groups.items())]

def _not_deployed(env: str, spec: Spec, what: str) -> str:
    if env == "development":
        return f"development yerelde çalışır, sunucuya kurulmaz: {env} {what} gerekmez"
    return f"bildirilmemiş ortamın {what}: {env} (deploy.environments: {', '.join(spec.envs)})"

def _head(path: Path) -> str:
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            return fh.read(4000)
    except OSError:
        return ""

def _hints(project: Path, spec: Spec | None) -> list[tuple[str, str]]:
    out = []
    for rel in _dm().files(project):
        if rel.startswith(_dm().WF):
            hint = _dm().suggest_workflow(rel[len(_dm().WF):]) if "/" not in rel[len(_dm().WF):] else None
            if hint and spec is not None and _dm().classify(_dm().WF + hint, spec):
                hint = None   # taşınınca da kurala uymaz (ör. bildirilmemiş ortam): öneri yok, check söyler
            if hint:
                out.append((rel, _dm().WF + hint))
            continue
        hint = _dm().suggest(rel[len(_dm().ROOT) + 1:], spec)
        if hint:
            out.append((rel, hint[3:] if hint.startswith("../") else f"{_dm().ROOT}/{hint}"))
    return _name_lone_site(project, spec, out)

def _name_lone_site(project: Path, spec: Spec | None, out: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """<ad>.conf yanında <ad>-staging.conf varsa ek almayan dosya ortamı yazılmamış site dosyasıdır: eksik tek ortamın
    (blok yoksa production) adını alır. Yoksa deploy-init boş bir <ortam>.conf iskeleti açar, asıl yapılandırma eski adla kalır."""
    site = f"{_dm().ROOT}/edge/nginx/conf.d/"
    pairs: dict[str, set[str]] = {}
    for old, _ in out:
        m = re.fullmatch(r".*/conf\.d/([a-z0-9-]+)-(staging|production|qa)\.conf", old)
        if m:
            pairs.setdefault(m.group(1), set()).add(m.group(2))
    envs = list(spec.deployed) if spec is not None else ["staging", "production"]
    taken = {n[len(site):-5] for _, n in out if n.startswith(site)} | {r[len(site):-5] for r in _dm().files(project) if r.startswith(site)}
    for i, (old, new) in enumerate(out):
        stem = Path(old).stem
        if new.startswith(site) and "/conf.d/" in old and stem in pairs:
            missing = [e for e in envs if e not in taken and e not in pairs[stem]]
            if len(missing) == 1:
                out[i] = (old, f"{site}{missing[0]}.conf")
                taken.add(missing[0])
    return out

def moves(project: Path, spec: Spec | None = None) -> list[tuple[str, str]]:
    """Var olan deploy/ ve workflow dosyalarından taşıma önerileri: (eski yol, yeni yol), proje köküne göre."""
    out = _hints(project, spec)
    targets: dict[str, int] = {}
    for _, new in out:
        targets[new] = targets.get(new, 0) + 1
    return [(o, n) for o, n in out if targets[n] == 1 and not (project / n).exists()]

def move_conflicts(project: Path, spec: Spec | None = None) -> list[str]:
    """Önerilemeyen taşımalar: hedef zaten var ya da iki dosya aynı hedefe gidiyor (insan karar verir)."""
    out, seen = [], {}
    for rel, new in _hints(project, spec):
        seen.setdefault(new, []).append(rel)
    for new, olds in sorted(seen.items()):
        if len(olds) > 1:
            out.append(f"{', '.join(olds)} -> {new}: aynı hedef, birini seç")
        elif (project / new).exists():
            out.append(f"{olds[0]} -> {new}: hedef zaten var, birleştir")
    return out

def commands(spec: Spec) -> list[tuple[str, str]]:
    """Ortam başına nasıl çalışır ve nasıl doğrulanır (ajan ve insan için)."""
    d = f"{_dm().ROOT}/docker"
    out = [("test servisleri", f"bash {_dm().ROOT}/scripts/dev/start-services.sh"),
           ("yerelde uygulama", f"bash {_dm().ROOT}/scripts/dev/start-dev.sh")]
    if spec.scenario == "single":
        out.append(("doğrula", f"docker compose --env-file .env.example -f {d}/compose.yaml config --quiet"))
        if spec.monitoring:
            out.append(("doğrula (izleme)", f"docker compose --env-file .env.example -f {d}/compose.monitoring.yaml config --quiet"))
        return out
    for e in spec.envs:   # ortam dosyası tek başına çalışır; staged'de servisleri extends ile base'ten alır (örnek değerlerle)
        out.append((f"doğrula ({e})", f"docker compose --env-file .env.example -f {d}/compose.{e}.yaml config --quiet"))
    if "nginx" in spec.edge:   # deployer koşmaz: yapılandırma include ile başka dosya okutabilir; tester ya da kullanıcı koşar
        out.append(("doğrula (nginx, tester ya da kullanıcı)", f'nginx -t -c "$PWD/{_dm().ROOT}/edge/nginx/nginx.conf"'))
    if spec.monitoring:
        out.append(("doğrula (izleme)", f"docker compose --env-file .env.example -f {d}/compose.monitoring.yaml config --quiet"))
    if "cloudflare" in spec.edge:
        out += [(f"doğrula (tünel {e})", f"cloudflared tunnel --config {_dm().ROOT}/edge/cloudflare/tunnel.{e}.yaml ingress validate") for e in spec.deployed]
    out.append(("betikler", f"shellcheck {_dm().ROOT}/scripts/<grup>/<betik>.sh; bash -n <betik>"))
    return out
