#!/usr/bin/env python3
"""nightshift discover: var olan projenin mimarisini script'le çıkarır. LLM dosya okumaz; yalnız açık soruları cevaplar.

Aşamalar (her biri bir önceki aşamanın notunu okur, kodu yeniden okumaz):
  S0 kök      roots.json     manifestlerden uygulamalar, çatılar, kaynak/test/göç kökleri
  S1 envanter files.jsonl    her dosya bir kez ast ile okunur: tanımlar, import'lar, sinyaller (özetle önbelleklenir)
  S2 graf     graph.json     dosya import grafı (yeniden dışa aktarım izlenir), tablolar, uçlar, servis çağrıları, testler
  S3 rol      files.jsonl    her dosyaya kanıtlı rol (giriş, servis, depo, model, istemci, şema, ...)
  S4 grup     groups.json    alanlar (dikey) ve bileşenler (yatay); çelişen sinyal tahmin edilmez, soru olur
  S5 mimari   asis.json      projenin kendi mimarisi: katmanlar, yön, döngüler, sızıntılar, veri sahipliği, akışlar
  S6 eşleme   mapping.json   nightshift standardına göre fark ve taslak arch/architecture.yaml

Geçici: <proje>/.claude/discover/ (gitignore; finalize siler). Kalıcı (finalize, açık soru kalmayınca): arch/ altında
architecture.yaml, flows/<feature>/<kavram>.yaml, decisions.yaml (cevaplar ve gerekçeleri), baseline.json ve koddan türetilen
entries.yaml, auth.yaml, tests.yaml, runtime.yaml. Yeniden keşif decisions.yaml'ı önceki cevaplar olarak okur.
Yalnız stdlib.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

WORK = Path(".claude") / "discover"
PARSER = 2   # ayrıştırıcı değişince önbellek geçersiz
SKIP = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", ".mypy_cache", ".ruff_cache",
        ".pytest_cache", ".tox", ".idea", ".vscode", "site-packages", ".next", "coverage", ".claude"}
DATA_DIRS = {"repos", "models", "collections"}   # archmap.dep_key ile aynı: nightshift sahiplik anahtarı
WEB = {"fastapi", "django", "flask", "starlette", "aiohttp", "litestar", "sanic", "tornado", "falcon", "quart"}
PY_FRAMEWORKS = WEB | {"sqlalchemy", "alembic", "celery", "arq", "dramatiq", "rq", "typer", "click", "pydantic",
                       "asyncpg", "psycopg", "psycopg2", "redis", "pymongo", "motor", "beanie", "tortoise"}
UI = {"react", "vue", "svelte", "next", "nuxt", "@angular/core", "solid-js", "preact"}
SDK = {"stripe", "boto3", "botocore", "openai", "anthropic", "redis", "httpx", "requests", "aiohttp", "google",
       "googleapiclient", "sendgrid", "twilio", "pymongo", "motor", "elasticsearch", "minio", "jwt", "argon2",
       "prometheus_client", "sentry_sdk", "pika", "kafka", "aiokafka", "smtplib", "aiosmtplib", "qdrant_client",
       "pinecone", "weaviate", "chromadb", "tiktoken", "defusedxml"}
DB = {"sqlalchemy", "asyncpg", "psycopg", "psycopg2", "pymongo", "motor", "sqlite3", "tortoise", "peewee", "beanie"}
VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "websocket", "api_route", "route"}
# Ad parçası olarak alan anlamı taşımayan sözcükler (alan sözlüğüne girmez)
GENERIC = {"init", "base", "main", "app", "api", "core", "common", "shared", "utils", "util", "helpers", "helper",
           "models", "model", "schema", "schemas", "service", "services", "errors", "error", "deps", "routes",
           "router", "routers", "repos", "repo", "repositories", "repository", "config", "settings", "types",
           "constants", "enums", "tests", "test", "conftest", "interface", "infra", "lib", "features", "worker",
           "http", "cli", "commands", "middleware", "database", "db", "migrations", "fake", "runner", "wiring",
           "adapters", "engine", "client", "clients", "manage", "server", "lifespan", "logging", "logger", "jobs",
           "tasks", "kinds", "schedule", "schedules", "loop", "v1", "v2", "internal", "public", "views", "urls",
           "src", "pkg", "domain", "modules", "apps", "endpoints", "controllers", "handlers", "dto", "entities"}
SUFFIX = {"engine", "service", "services", "client", "api", "core", "lib", "admin", "repo", "routes", "router"}
ROLE_TR = {"facade": "yüzey (__init__)", "entry-http": "HTTP girişi", "entry-cli": "komut girişi",
           "entry-job": "iş/zamanlama girişi", "model": "tablo modeli", "config": "ayar", "repo": "veri erişimi",
           "client": "dış servis istemcisi", "errors": "hata tanımı", "schema": "veri şekli", "service": "servis",
           "wiring": "bağlama", "middleware": "ara katman", "logic": "saf mantık", "other": "diğer",
           "test": "test", "migration": "göç"}

WARNED: set[str] = set()


_SUBS: dict = {}


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _SUBS:
        import importlib.machinery
        import importlib.util
        path = Path(__file__).with_name(f"{name}.py")
        loader = importlib.machinery.SourceFileLoader(f"nightshift_discover_{name}", str(path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        mod = importlib.util.module_from_spec(spec)
        mod.HOST = _HOST
        loader.exec_module(mod)
        _SUBS[name] = mod
    return _SUBS[name]


def _take(name: str, *attrs: str) -> None:
    mod = _sub(name)
    g = globals()
    for attr in attrs:
        g[attr] = getattr(mod, attr)


class _LiveHost:
    def __getattribute__(self, name: str):
        if name in {"__doc__", "__file__", "__name__"}:
            try:
                return globals()[name]
            except KeyError as exc:
                raise AttributeError(name) from exc
        return object.__getattribute__(self, name)

    def __getattr__(self, name: str):
        try:
            return globals()[name]
        except KeyError as exc:
            raise AttributeError(name) from exc


_HOST = _LiveHost()
for _name in ('discoio', 'discodec', 'discoroots', 'discoinv', 'discograph', 'discoroles', 'discogroups', 'discoasis', 'discomap', 'discoreport', 'discocli'):
    _sub(_name).bind(_HOST)
_take('discoio', 'wdir', 'save', 'load', 'repo_files', 'norm', 'first_line')
_take('discodec', 'DECISIONS', 'JSTR', '_layout', 'decision_rows', 'load_answers', 'DecisionsError', 'write_decisions')
_take('discoroots', 'deps_of', 'stage_roots', 'code_only_roots', 'python_source_root')
_take('discoinv', 'ann', 'params', 'body_facts', 'module_name', 'parse_file', 'stage_inventory')
_take('discograph', 'Index', 'type_name', 'stage_graph')
_take('discoroles', 'DATA_BASES', 'data_classes', 'role_of', 'stage_roles')
_take('discogroups', 'stage_groups')
_take('discoasis', 'scc', 'stage_asis')
_take('discomap', 'ALIASES', 'ROLE_PLACE', 'NO_DOMAIN', 'build_map', '_test_command', 'stage_mapping', 'layout_check', 'write_flows')
_take('discoreport', 'route_flow', 'stage_report')
_take('discocli', 'STAGES', 'run', 'status', 'stale_after_answers', 'main')

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
