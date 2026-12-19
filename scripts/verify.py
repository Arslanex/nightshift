"""layout verify, iş kapısı ve kod zekâsı komutları: akış denetimi, erteleme ve flow-diff.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

LAYOUT = None


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("verify.bind(layout) çağrılmadı")
    return LAYOUT




DEFER_ENV = "NIGHTSHIFT_DEFER"




















# ── Kod zekâsı komutları ───────────────────────────────────────────────────────────────────────
MARK = {True: "✓", False: "✗", None: "?"}

_SUBS: dict = {}


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _SUBS:
        import importlib.machinery
        import importlib.util
        path = Path(__file__).with_name(f"{name}.py")
        loader = importlib.machinery.SourceFileLoader(f"nightshift_verify_{name}", str(path))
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
for _name in ('vgate', 'vsurf', 'vcode',):
    _sub(_name).bind(_HOST)
_take('vgate', '_flow_problems_at', 'gate_defer', 'defer_owner', 'deferred_flow', 'was_before', 'job_gate')
_take('vsurf', 'surface_breaks', 'untested_surface', 'ui_gate', 'ui_command')
_take('vcode', 'code_command', 'env_hint', 'sync_flow', 'flow_diff')
