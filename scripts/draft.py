"""Girişler ve akış taslağı.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re
import json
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
























WRITE_VERBS = ("add", "create", "insert", "save", "update", "delete", "remove", "upsert", "put", "set", "mark",
               "record", "store", "append", "write", "bump", "increment", "touch", "revoke", "replace", "clear", "purge")














NEGATIVE = re.compile(r"(^|_)(rejects?|rejected|errors?|fails?|failed|invalid|denied|denies|forbidden|unauthori[sz]ed|conflicts?|"
                      r"missing|not_found|unknown|raises|refuses?|blocked|expired|too_|"
                      r"flood(ed|s)?|throttled?|rate_limit(ed)?|limited|locked|exceed(s|ed)?|[45]\d\d)(_|$)")

# Çalışan sunucu ya da yük isteyen test grupları: akış dalının testi olamaz (olağan koşuda çalışmazlar).
LIVE_GROUPS = {"smoke", "load", "perf", "performance", "bench", "benchmark", "stress"}




SILENT = re.compile(r"(^|_)(skips?|skipped|ignores?|noop|nothing|without|already|existing|unchanged|idempotent|again|twice)(_|$)")

_SUBS: dict = {}


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _SUBS:
        import importlib.machinery
        import importlib.util
        path = Path(__file__).with_name(f"{name}.py")
        loader = importlib.machinery.SourceFileLoader(f"nightshift_draft_{name}", str(path))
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

    def __setattr__(self, name: str, value) -> None:
        globals()[name] = value


_HOST = _LiveHost()
for _name in ('dent', 'dflow', 'dguess',):
    _sub(_name).bind(_HOST)
_take('dent', '_follow_depends', '_depends_names', '_alias_depends', '_guards', '_targets', 'cli_entries', 'worker_entries', 'unit_entries', 'find_service_method', 'entries', 'entry_feature')
_take('dflow', '_do_text', '_concept', 'draft', 'draft_files', '_all_test_words', '_path_tests', '_branch_tests', '_pick', '_draft_flow', '_tests_feature')
_take('dguess', '_guess_entry', '_test_words', '_code_entries', 'entry_errors', 'served_errors', '_code_values', 'branch_values', '_guess_test')
