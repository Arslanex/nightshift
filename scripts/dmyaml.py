"""Veri modeli: data.yaml okuma ve sorunlar.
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
    """datamodel kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _dmod():
    if HOST is None:
        raise RuntimeError("bind(datamodel) çağrılmadı")
    return HOST


def read(project: Path, parse) -> tuple[dict | None, str | None]:
    """(veri, okuma hatası); dosya yoksa (None, None)."""
    path = project / _dmod().FILE
    if not path.is_file():
        return None, None
    try:
        text = path.read_text(encoding="utf-8")
        if len(re.findall(r"(?m)^entities\s*:", text)) > 1:   # okuyucu yalnız sonuncuyu görür
            return None, "entities anahtarı birden çok kez yazılmış"
        data = parse(text) or {}
    except (OSError, ValueError) as exc:
        return None, f"okunamadı: {exc}"
    if not isinstance(data, dict) or not isinstance(data.get("entities") or {}, dict):
        return None, "kökte 'entities: {<varlık>: {...}}' eşlemesi olmalı"
    return data, None

def entities(data: dict | None) -> dict[str, dict]:
    return {str(k): v for k, v in ((data or {}).get("entities") or {}).items() if isinstance(v, dict)}

def entity_line(spec: dict) -> str:
    """Varlığın planı tek satırda (show --for): alan tip[→hedef on_delete][değerler] null unique pii; unique grupları."""
    fields = spec.get("fields") if isinstance(spec.get("fields"), dict) else {}
    row = []
    for name, f in fields.items():
        f = f if isinstance(f, dict) else {}
        t = str(f.get("type") or "?")
        if t == "ref":
            t += f"→{f.get('to')}" + (f" on_delete {f['on_delete']}" if f.get("on_delete") else "")
        elif t == "enum":
            vals = f.get("values")
            t += f"[{'|'.join(map(str, vals if isinstance(vals, list) else []))}]"
        row.append(f"{name} {t}" + "".join(f" {k}" for k in ("null", "unique", "pii") if f.get(k) is True))
    raw = spec.get("unique")
    groups = [g for g in (raw if isinstance(raw, list) else []) if isinstance(g, list)]
    return ("; ".join(row) or "alan planlanmadı (yalnız sahiplik)") + ("; unique " + ", ".join(f"({', '.join(map(str, g))})" for g in groups) if groups else "")

def keys_of(name: str, spec: dict) -> list[str]:
    """Varlığın sahiplik anahtarları: adı ve modules diğer adları (archmap.dep_key kökleri)."""
    mods = spec.get("modules") or []
    return [name] + [str(m) for m in (mods if isinstance(mods, list) else []) if str(m) != name]

def owns(data: dict) -> dict[str, list[str]]:
    """architecture.yaml owns biçimi: feature -> [anahtar, ...]."""
    out: dict[str, list[str]] = {}
    for name, spec in entities(data).items():
        feat = spec.get("feature")
        if isinstance(feat, str) and feat:
            out.setdefault(feat, []).extend(keys_of(name, spec))
    return out

def problems(data: dict, features: list[str] | None) -> list[str]:
    """data.yaml biçim hataları (DM, hata); features None ise (manifest yok) özellik adı denetlenmez."""
    out: list[str] = []
    extra = sorted(set(data) - {"entities"})
    if extra:
        out.append(f"bilinmeyen kök anahtar: {', '.join(extra)} (yalnız entities)")
    ents = data.get("entities") or {}
    names = set(str(k) for k in ents)
    for name, spec in ents.items():
        name = str(name)
        if not _dmod().NAME.match(name):
            out.append(f"{name}: varlık adı küçük harf, rakam ve _ olmalı")
        if not isinstance(spec, dict):
            out.append(f"{name}: eşleme olmalı (feature, fields, ...)")
            continue
        bad = sorted(set(spec) - _dmod().ENTITY_KEYS)
        if bad:
            out.append(f"{name}: bilinmeyen anahtar: {', '.join(bad)} (olanlar: {', '.join(sorted(_dmod().ENTITY_KEYS))})")
        feat = spec.get("feature")
        if not feat:
            out.append(f"{name}: feature yok (sahip özellik ya da shared)")
        elif feat != "shared" and features is not None and feat not in features:
            out.append(f"{name}: feature '{feat}' envanterde ya da planned'da yok (architecture.yaml planned.features'a ekle)")
        mods = spec.get("modules")
        if mods is not None and (not isinstance(mods, list) or not all(isinstance(m, str) and _dmod().NAME.match(m) for m in mods)):
            out.append(f"{name}: modules modül adları listesi olmalı ([application_repo, ...])")
        if spec.get("table") is not None and not isinstance(spec.get("table"), str):
            out.append(f"{name}: table metin olmalı")
        fields = spec.get("fields")
        if fields is None:
            continue
        if not isinstance(fields, dict):
            out.append(f"{name}: fields 'alan: {{type: ..}}' eşlemesi olmalı")
            continue
        for fname, f in fields.items():
            where = f"{name}.{fname}"
            if not isinstance(f, dict):
                out.append(f"{where}: {{type: ..}} eşlemesi olmalı")
                continue
            bad = sorted(set(f) - _dmod().FIELD_KEYS)
            if bad:
                out.append(f"{where}: bilinmeyen anahtar: {', '.join(bad)} (olanlar: {', '.join(sorted(_dmod().FIELD_KEYS))})")
            t = f.get("type")
            if t not in _dmod().TYPES:
                out.append(f"{where}: type {t!r} geçersiz (olanlar: {', '.join(_dmod().TYPES)})")
            for b in ("null", "unique", "pii"):
                if b in f and not isinstance(f[b], bool):
                    out.append(f"{where}: {b} true ya da false olmalı")
            if t == "ref":
                if not isinstance(f.get("to"), str) or f["to"] not in names:
                    out.append(f"{where}: ref hedefi '{f.get('to')}' data.yaml'da varlık değil")
                if "on_delete" in f and f["on_delete"] not in _dmod().ON_DELETE:
                    out.append(f"{where}: on_delete {f['on_delete']!r} geçersiz (olanlar: {', '.join(_dmod().ON_DELETE)})")
            else:
                for k in ("to", "on_delete"):
                    if k in f:
                        out.append(f"{where}: {k} yalnız ref alanında")
            if t == "enum":
                vals = f.get("values")
                if not isinstance(vals, list) or not vals:
                    out.append(f"{where}: enum alanı values listesi ister")
            elif "values" in f:
                out.append(f"{where}: values yalnız enum alanında")
        uniq = spec.get("unique")
        if uniq is not None:
            if not isinstance(uniq, list) or not all(isinstance(g, list) and g for g in uniq):
                out.append(f"{name}: unique alan grupları listesi olmalı ([[a, b]])")
            else:
                for g in uniq:
                    miss = [str(x) for x in g if str(x) not in fields and str(x) not in _dmod().IMPLICIT]   # kiracı kapsamlı unique
                    if miss:
                        out.append(f"{name}: unique içinde fields'ta olmayan alan: {', '.join(miss)}")
    seen: dict[str, str] = {}
    for name, spec in entities(data).items():
        for k in keys_of(name, spec):
            if k in seen and seen[k] != name:
                out.append(f"'{k}' iki varlıkta: {seen[k]} ve {name} (ad ya da modules)")
            seen.setdefault(k, name)
    tables: dict[str, str] = {}
    for name, spec in entities(data).items():   # aynı tabloya iki varlık bağlanmasın
        t = str(spec.get("table") or name)
        if t in tables:
            out.append(f"'{t}' tablosu iki varlıkta: {tables[t]} ve {name} (ad ya da table)")
        tables.setdefault(t, name)
    return out
