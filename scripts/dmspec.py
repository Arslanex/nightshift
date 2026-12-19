"""Dağıtım haritası: senaryo ve yerleşim sınıflaması.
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


def parse_spec(block) -> Spec:
    """deploy: bloğunu doğrular; hata ValueError (check bunu P9 olarak basar)."""
    if not isinstance(block, dict):
        raise ValueError("deploy bir sözlük olmalı (scenario, environments, edge, monitoring, apps)")
    unknown = set(block) - {"scenario", "environments", "edge", "monitoring", "apps"}
    if unknown:
        raise ValueError(f"bilinmeyen alan: {', '.join(sorted(map(str, unknown)))}")
    scenario = block.get("scenario")
    if not isinstance(scenario, str) or scenario not in _dm().SCENARIOS:
        raise ValueError(f"scenario şunlardan biri olmalı: {', '.join(_dm().SCENARIOS)} (verilen: {scenario!r})")
    base = _dm().SCENARIOS[scenario]
    envs = block.get("environments")
    if envs is None:
        envs = list(base)
    if not isinstance(envs, list) or not all(isinstance(e, str) for e in envs):
        raise ValueError("environments bir liste olmalı")
    allowed = set(base) | set(_dm().OPTIONAL_ENVS.get(scenario, ()))
    missing, extra = [e for e in base if e not in envs], [e for e in envs if e not in allowed]
    if missing:
        raise ValueError(f"{scenario} senaryosunda şu ortamlar zorunlu: {', '.join(missing)}")
    if extra:
        hint = " (test ayrı ortam değil: testler development servislerini kullanır)" if "test" in extra else ""
        raise ValueError(f"{scenario} senaryosunda olamayan ortam: {', '.join(extra)}{hint}")
    edge = block.get("edge") or []
    if not isinstance(edge, list) or any(e not in _dm().EDGES for e in edge):
        raise ValueError(f"edge şunlardan oluşan bir liste olmalı: {', '.join(_dm().EDGES)}")
    monitoring = block.get("monitoring") or False
    if not isinstance(monitoring, bool):
        raise ValueError("monitoring true ya da false olmalı")
    apps = block.get("apps") or []
    if not isinstance(apps, list) or any(not isinstance(a, str) or not _dm().app_dir_ok(a) or a.split("/")[0] in (_dm().ROOT, "arch", "seed") for a in apps):
        raise ValueError("apps proje köküne göre klasör adları listesi olmalı (ör. [backend, frontend])")
    order = [e for e in _dm().KNOWN_ENVS if e in envs]
    return _dm().Spec(scenario, tuple(order), tuple(e for e in _dm().EDGES if e in edge), monitoring, tuple(apps))

# ── Zorunlu ve izinli dosyalar ───────────────────────────────────────────────────────────────
def required(spec: Spec) -> list[str]:
    """Proje köküne göre zorunlu dosyalar, senaryo + ortam + kenar + izleme."""
    d = f"{_dm().ROOT}/"
    out = [d + "README.md", d + "scripts/dev/start-services.sh", d + "scripts/dev/start-dev.sh",
           d + "scripts/server/deploy-release.sh", ".github/workflows/test.yml"]
    if spec.scenario == "single":
        out.append(d + "docker/compose.yaml")
    else:
        out += [d + f"docker/compose.{e}.yaml" for e in spec.envs]
        out += [f".github/workflows/{e}.yml" for e in spec.deployed]
    if spec.scenario == "staged":
        out += [d + "docker/compose.base.yaml", ".github/workflows/deploy.yml"]
    if "nginx" in spec.edge:
        out.append(d + "edge/nginx/nginx.conf")
        out += [d + f"edge/nginx/conf.d/{e}.conf" for e in spec.deployed]
    if "cloudflare" in spec.edge:
        out += [d + f"edge/cloudflare/tunnel.{e}.yaml" for e in spec.deployed]
    if spec.monitoring:
        out.append(d + "docker/compose.monitoring.yaml")
    out += [f"{a}/Dockerfile" for a in spec.apps]
    return sorted(dict.fromkeys(out))

def purpose(rel: str) -> str:
    """Zorunlu dosyanın tek cümlelik amacı (bilinmiyorsa boş)."""
    inner = rel[len(_dm().ROOT) + 1:] if rel.startswith(_dm().ROOT + "/") else rel
    if inner in _dm().PURPOSE:
        return _dm().PURPOSE[inner]
    for pat, text in _dm().PURPOSE.items():
        rx = "^" + re.escape(pat).replace(r"\{env\}", "(?P<env>[a-z]+)").replace(r"\{app\}", "(?P<app>.+)") + "$"
        m = re.match(rx, inner)
        if m:
            return text.format(**m.groupdict())
    return ""

def is_deploy_file(rel: str) -> bool:
    """Deployer ajanının yazabileceği dosya türleri (proje köküne göre yol)."""
    name = rel.rsplit("/", 1)[-1]   # deploy alanının desenleriyle aynı: **/Dockerfile*, **/.dockerignore, **/.env.example
    if _dm().SECRET.match(name.lower()) and name != ".env.example":
        return False
    return (rel.startswith(_dm().ROOT + "/") or rel.startswith(".github/workflows/") or name == ".dockerignore"
            or name == "Dockerfile" or (name.startswith("Dockerfile.") and name.rpartition(".")[2] not in _dm().CODE_EXTS)
            or name == ".env.example")

def classify(rel: str, spec: Spec | None) -> list[tuple[str, str]]:
    """deploy/ ve .github/workflows/ altındaki tek bir dosyanın kural ihlalleri: [(kod, ileti)]. Yol proje köküne göre.
    Workflow'larda yalnız ortam adlı olanlar denetlenir; projenin başka workflow'ları (codeql, release) serbesttir."""
    if rel.startswith(_dm().WF):
        stem = _dm().ENV_ALIASES.get(rel[len(_dm().WF):].rpartition(".")[0], rel[len(_dm().WF):].rpartition(".")[0])
        if spec is None or "/" in rel[len(_dm().WF):]:
            return []
        if stem in _dm().KNOWN_ENVS and spec.scenario == "single":
            return [("P3", "single senaryosunda ortam workflow'u yok: kurulum sunucuda deploy-release.sh ile")]
        if stem in _dm().KNOWN_ENVS and stem not in spec.deployed:
            return [("P3", _dm()._not_deployed(stem, spec, "workflow'u"))]
        if stem == "deploy" and spec.scenario != "staged":
            return [("P3", "deploy.yml (ortak kurulum adımları) yalnız staged senaryosunda")]
        return []
    if not rel.startswith(_dm().ROOT + "/"):
        return []
    inner = rel[len(_dm().ROOT) + 1:]
    parts = inner.split("/")
    name = parts[-1]
    if _dm().SECRET.match(name) and not name.endswith(_dm().SECRET_OK):
        return [("P4", _dm().P4_TEXT)]
    if "seed" in parts[:-1]:
        return [("P5", "seed verisi dağıtım dosyası değil: proje kökündeki seed/ klasörüne taşı")]
    hint = _dm().suggest(inner, spec)
    move = f" → {_dm().ROOT}/{hint}" if hint and not hint.startswith("../") else (f" → {hint[3:]}" if hint else "")
    if spec is None:
        return []
    envs, top = spec.envs, parts[0]
    if name == "README.md":
        return []
    if top == "docker":
        if len(parts) != 2:
            return [("P2", f"docker/ altında yalnız compose dosyaları durur; servis yapılandırması edge/, data/ ya da monitoring/ altına{move}")]
        m = re.fullmatch(r"compose(?:\.([a-z]+))?\.yaml", name)
        if name.startswith("Dockerfile"):
            return [("P2", "Dockerfile uygulamanın yanında durur (<uygulama>/Dockerfile), deploy/docker/ altında değil")]
        if not m:
            return [("P2", "docker/ altında ad compose.yaml, compose.base.yaml, compose.<ortam>.yaml ya da compose.monitoring.yaml olmalı")]
        kind = m.group(1)
        if kind is None:
            return [] if spec.scenario == "single" else [("P2", f"compose.yaml yalnız single senaryosunda; {spec.scenario}'da compose.<ortam>.yaml dosyalarına böl")]
        if kind == "monitoring":
            return [] if spec.monitoring else [("P3", "izleme bildirilmemiş: deploy bloğunda monitoring: true yok")]
        if spec.scenario == "single":
            return [("P2", "single senaryosunda uygulama servisleri tek dosyadadır: compose.yaml (senaryo değişikliği mimari karardır: deploy bloğunu değiştir)")]
        if kind == "base":
            return [] if spec.scenario == "staged" else [("P2", "compose.base.yaml yalnız staged senaryosunda")]
        if kind in _dm().KNOWN_ENVS:
            return [] if kind in envs else [("P3", f"bildirilmemiş ortam: {kind} (deploy.environments: {', '.join(envs)})")]
        extra = " (test ayrı ortam değil: testler development servislerini kullanır)" if kind == "test" else ""
        return [("P2", f"bilinmeyen ortam adı: {kind}; ortamlar {', '.join(_dm().KNOWN_ENVS)}{extra}")]
    if top == "edge":
        if len(parts) < 3 or parts[1] not in _dm().EDGES:
            return [("P2", f"edge/ altında yalnız {', '.join(_dm().EDGES)} klasörleri durur")]
        if parts[1] not in spec.edge:
            return [("P3", f"kenar bildirilmemiş: {parts[1]} (deploy.edge: {', '.join(spec.edge) or 'boş'})")]
        if parts[1] == "nginx":
            if inner == "edge/nginx/nginx.conf":
                return []
            if len(parts) == 4 and parts[2] in ("conf.d", "snippets") and _dm().KEBAB.match(name) and name.endswith(".conf"):
                env = name[:-5]
                if parts[2] == "conf.d" and env in _dm().KNOWN_ENVS and env not in spec.deployed:
                    return [("P3", _dm()._not_deployed(env, spec, "sitesi"))]
                return []
            return [("P2", f"nginx dosyaları: edge/nginx/nginx.conf, conf.d/<ortam>.conf, snippets/<ad>.conf{move}")]
        m = re.fullmatch(r"tunnel\.([a-z]+)\.yaml", name)
        if len(parts) == 3 and m:
            return [] if m.group(1) in spec.deployed else [("P3", _dm()._not_deployed(m.group(1), spec, "tüneli"))]
        return [("P2", "cloudflare dosyaları: edge/cloudflare/tunnel.<ortam>.yaml")]
    if top == "data":
        return []
    if top == "monitoring":
        return [] if spec.monitoring else [("P3", "izleme bildirilmemiş: deploy bloğunda monitoring: true yok")]
    if top == "scripts":
        if len(parts) < 3 or parts[1] not in _dm().SCRIPT_GROUPS:
            return [("P2", f"betikler scripts/<grup>/ altında durur; gruplar: {', '.join(_dm().SCRIPT_GROUPS)}{move}")]
        bad = [p for p in parts[2:] if p != "README.md" and not (_dm().KEBAB.match(p) if p == name else re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", p))]
        if bad:
            return [("P6", f"ad küçük harf ve tireyle yazılır (ör. start-services.sh): {bad[0]}{move}")]
        if hint:
            return [("P2", f"standart ad farklı{move}")]
        return []
    if spec.scenario == "single" and re.fullmatch(r"(docker-)?compose[.-][a-z]+\.ya?ml", name):
        return [("P2", "single senaryosunda tek compose dosyası var (docker/compose.yaml): bu dosyanın farkları oraya birleştirilir, "
                       "ortam farkı .env'dedir; ayrı dosya gerekiyorsa senaryo local-prod ya da staged'dir")]
    return [("P2", f"deploy/ altında yalnız README.md, docker/, edge/, data/, monitoring/, scripts/ durur{move}")]
