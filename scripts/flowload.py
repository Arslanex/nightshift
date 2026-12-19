"""Akış dosyası yolu, yükleme ve dosya boyu uyarısı.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
from pathlib import Path

FLOWS_DIR = "arch/flows"
FLOW_FILE_CAP = 12

SEGMENT = re.compile(r"[a-z][a-z0-9_]*")


def flow_file_parts(rel: str) -> tuple[str, list[str]] | None:
    """arch/flows/<feature>/<kavram yolu noktalı>.yaml -> (feature, [kavram, ...]); yerleşim dışıysa None.
    Her feature tek klasör; alt kavram dosya adında noktayla (catalog.admin.yaml = koddaki features/<f>/catalog/admin/).
    Düz feature'ın kavramı kendi adıdır (arch/flows/mail/mail.yaml).
    Kimlikten dosya: ilk parça klasör, son parça dosyadaki ad, aradakiler noktalı dosya adı."""
    if not rel.startswith(FLOWS_DIR + "/") or not rel.endswith(".yaml"):
        return None
    parts = rel[len(FLOWS_DIR) + 1:-len(".yaml")].split("/")
    if len(parts) != 2 or not all(parts):
        return None
    concept = parts[1].split(".")
    return (parts[0], concept) if all(concept) else None


def flow_file_of(ident: str) -> str:
    """Akış kimliği -> dosyası: billing.catalog.admin.create -> arch/flows/billing/catalog.admin.yaml."""
    parts = ident.split(".")
    return f"{FLOWS_DIR}/{parts[0]}/{'.'.join(parts[1:-1])}.yaml"


def load_flows(project: Path, parse) -> tuple[list[dict], list[tuple[str, str, str]]]:
    """arch/flows/<feature>/<kavram yolu>.yaml -> [{id, feature, file, name, key, spec}], şema hataları.
    Kimlik: <feature>.<kavram yolu>.<anahtar>; name = <kavram yolu>.<anahtar>; key = dosyadaki kısa ad."""
    flows, errors, seen = [], [], {}
    base = project / FLOWS_DIR
    for path in sorted(base.rglob("*.yaml")) if base.is_dir() else []:
        rel = path.relative_to(project).as_posix()
        parts = flow_file_parts(rel)
        if parts is None:
            errors.append(("F0", rel, f"akış dosyası {FLOWS_DIR}/<feature>/<kavram>.yaml yerinde olmalı; alt kavram "
                                      f"klasör değil dosya adında noktayla (<kavram>.<alt>.yaml). Eski yerleşimi "
                                      f"çevirmek için: nightshift layout flows-migrate"))
            continue
        feature, concept = parts
        bad = [s for s in [feature, *concept] if not SEGMENT.fullmatch(s)]
        if bad:
            errors.append(("F0", rel, f"klasör ve dosya adı parçaları küçük harf, rakam ve '_' olur (kod paketi gibi): {', '.join(bad)}"))
            continue
        try:
            data = parse(path.read_text(encoding="utf-8")) or {}
        except ValueError as exc:
            errors.append(("F0", rel, f"okunamadı: {exc}"))
            continue
        if not isinstance(data, dict):
            errors.append(("F0", rel, "akış adı -> tanım eşlemesi olmalı"))
            continue
        for key, spec in data.items():
            key = str(key)
            if "." in key:
                errors.append(("F0", f"{rel}#{key}", "akış adı noktasız kısa addır; kavram dosya yolundan gelir"))
                continue
            name = ".".join([*concept, key])
            if f"{feature}.{name}" in seen:
                errors.append(("F0", f"{rel}#{key}", f"akış kimliği tekil değil: {feature}.{name} ({seen[f'{feature}.{name}']} ile aynı)"))
                continue
            seen[f"{feature}.{name}"] = f"{rel}#{key}"
            flows.append({"id": f"{feature}.{name}", "feature": feature, "file": rel, "name": name, "key": key, "spec": spec})
    return flows, errors


def flow_file_warnings(flows: list[dict]) -> list[tuple[str, str, str]]:
    """FS: tek dosyada FLOW_FILE_CAP'ten çok akış (uyarı)."""
    count: dict[str, int] = {}
    for f in flows:
        count[f["file"]] = count.get(f["file"], 0) + 1
    return [("FS", rel, f"{n} akış tek dosyada (üst sınır {FLOW_FILE_CAP}): feature'ı kavram alt paketlerine böl, "
                        f"akış dosyaları onları izler (uyarı)")
            for rel, n in sorted(count.items()) if n > FLOW_FILE_CAP]
