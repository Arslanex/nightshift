"""Dağıtım haritası: iskelet ve deploy bloğu.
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


# ── İskelet ──────────────────────────────────────────────────────────────────────────────────
def skeleton(rel: str, spec: Spec) -> str:
    """Zorunlu dosyanın iskeleti: amaç cümlesi ve nightshift:todo işareti (check doldurulana dek P8 uyarır)."""
    why = _dm().purpose(rel) or "Bu dosyanın amacı"
    name = rel.rsplit("/", 1)[-1]
    if rel.endswith(".sh"):
        return f"#!/usr/bin/env bash\n# {why}.\n# {_dm().TODO}: içeriği yaz; ortam değerleri .env'den okunur, sır yazılmaz.\nset -euo pipefail\n"
    if rel.endswith("README.md"):
        rows = "\n".join(f"| `{k}` | `{v}` |" for k, v in _dm().commands(spec))
        envs = ", ".join(spec.envs)
        return (f"# Dağıtım\n\n<!-- {_dm().TODO}: her ortamın adresini ve kurulum adımlarını yaz -->\n\n"
                f"Senaryo: **{spec.scenario}** · ortamlar: {envs}\n\n| Ne | Komut |\n|---|---|\n{rows}\n")
    if name == "Dockerfile":
        return f"# {why}.\n# {_dm().TODO}: tek Dockerfile; geliştirme ve canlı farkı build target ile (FROM ... AS dev / AS prod).\n"
    if re.search(r"/compose(\.[a-z]+)?\.yaml$", rel):
        return f"# {why}.\n# {_dm().TODO}: servisleri yaz; doğrula: nightshift layout deploy doğrulama komutları.\nservices: {{}}\n"
    if rel.startswith(_dm().WF):
        trigger = "workflow_call" if name == "deploy.yml" else "workflow_dispatch"
        return (f"# {why}.\n# {_dm().TODO}: işi yaz. İskelet yalnız elle tetiklenir ve bilerek kalır.\nname: {name[:-4]}\non: {trigger}\n"
                "jobs:\n  todo:\n    runs-on: ubuntu-latest\n    steps:\n"
                f"      - run: \"echo '{_dm().TODO} - bu workflow henüz yazılmadı' && exit 1\"\n")
    if "/edge/cloudflare/" in rel:
        return (f"# {why}.\n# {_dm().TODO}: tunnel kimliği ve giriş kurallarını yaz; doğrula: cloudflared tunnel --config <bu dosya> ingress validate\n"
                "ingress:\n  - service: http_status:404\n")
    if rel.endswith(".conf"):
        return f"# {why}.\n# {_dm().TODO}: yapılandırmayı yaz; doğrula: nginx -t\n"
    return f"# {why}.\n# {_dm().TODO}: içeriği yaz; resmi dokümana göre doğrula (nightshift layout deploy doğrulama komutlarını verir).\n"

def block_text(spec: Spec) -> str:
    lines = ["deploy:                       # dağıtım senaryosu (insan kararı; standart: nightshift standards/deploy)",
             f"  scenario: {spec.scenario}",
             f"  environments: [{', '.join(spec.envs)}]"]
    if spec.edge:
        lines.append(f"  edge: [{', '.join(spec.edge)}]")
    if spec.monitoring:
        lines.append("  monitoring: true")
    if spec.apps:
        lines.append(f"  apps: [{', '.join(spec.apps)}]")
    return "\n".join(lines) + "\n"

def key_line(key: str) -> re.Pattern:
    """Sütun 0'daki üst anahtar satırı (tırnaklı ya da iki noktadan önce boşluklu yazım dahil)."""
    return re.compile(rf"^[\"']?{re.escape(key)}[\"']?\s*:(\s|$)")

def block_span(lines: list[str], key: str, lead: bool = False) -> tuple[int, int] | None:
    """Üst anahtar bloğunun satır aralığı [başlangıç, bitiş): girintili satırlar ve bloğun içindeki sütun 0 yorumları dahil,
    ardındaki boş satırlar hariç. lead: hemen üstündeki yorum satırları da bloğa katılır (taşırken yorum kaybolmasın)."""
    pat = key_line(key)
    start = next((i for i, ln in enumerate(lines) if pat.match(ln)), None)
    if start is None:
        return None
    end = start + 1
    while end < len(lines):
        ln = lines[end]
        if ln.startswith((" ", "\t")) or not ln.strip():
            end += 1
            continue
        if ln.startswith("#"):   # sütun 0'daki yorum: ardından bloğun girintili satırı geliyorsa bloğun içindedir
            nxt = next((x for x in lines[end + 1:] if x.strip() and not x.startswith("#")), "")
            if nxt.startswith((" ", "\t")):
                end += 1
                continue
        break
    while end > start + 1 and not lines[end - 1].strip():   # bloğun ardındaki boş satırlar yerinde kalır
        end -= 1
    while lead and start > 0 and lines[start - 1].startswith("#"):
        start -= 1
    return start, end

def set_block(text: str, spec: Spec) -> tuple[str, str | None]:
    """Metinde (architecture.yaml ya da system.yaml) deploy: bloğunu yazar ya da değiştirir. (yeni metin, eski blok ya da None)."""
    lines = text.splitlines(keepends=True)
    span = block_span(lines, "deploy")
    new = block_text(spec)
    if span is None:
        sep = "" if not text or text.endswith("\n") else "\n"
        return text + sep + new, None
    start, end = span
    old = "".join(lines[start:end])
    return "".join(lines[:start]) + new + "".join(lines[end:]), old

def app_dir_ok(a: str) -> bool:
    """Proje köküne göre göreli, kök dışına çıkmayan klasör adı (ör. frontend, apps/web)."""
    return bool(re.fullmatch(r"[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*", a)) and not {".", ".."} & set(a.split("/"))

def detect_apps(project: Path, manifests: bool = False) -> list[str]:
    """Kökteki uygulama klasörleri: Dockerfile'ı (ya da Dockerfile.<x>) olanlar. manifests: paket tanımı (package.json,
    pyproject.toml, requirements.txt) olanlar da; yalnız çok uygulamalı depoda ilk bloğu yazarken (issue #4: Dockerfile'ı
    henüz olmayan frontend). Tahmindir; deploy-init gösterir."""
    return sorted(d.name for d in project.iterdir()
                  if d.is_dir() and not d.name.startswith(".") and d.name not in (_dm().ROOT, "arch", "seed", "node_modules")
                  and ((d / "Dockerfile").is_file() or any(d.glob("Dockerfile.*"))
                       or (manifests and d.name not in _dm().NOT_APPS and any((d / f).is_file() for f in _dm().APP_MANIFESTS))))
