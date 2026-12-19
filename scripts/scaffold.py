"""layout scaffold, init ve ownership: iskelet, envanter ve sahiplik taslağı.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
STANDARDS = PKG / "standards"

LAYOUT = None


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("scaffold.bind(layout) çağrılmadı")
    return LAYOUT


def camel(name: str) -> str:
    return "".join(p.capitalize() for p in re.split(r"[_-]", name))


PURPOSE = "<amaç: bu paket ne yapar, tek cümle>"
FLOWS_TEMPLATE = """\
# Bu feature'ın akışları (niyet). Kod yazılmadan önce doldurulur; nightshift layout verify kodla karşılaştırır.
# Feature başına tek klasör; dosya adı koddaki alt paketi izler: düz feature arch/flows/<feature>/<feature>.yaml,
# alt paket <feature>/<kavram>/ ise <kavram>.yaml, iç içe <feature>/<kavram>/<alt>/ ise <kavram>.<alt>.yaml (alt klasör yok).
# Bir dosyada en çok 12 akış. Kimlik = feature.dosya adı.ad (ör. billing.catalog.admin.create_plan ->
# arch/flows/billing/catalog.admin.yaml#create_plan). Ad noktasızdır. Okumak için: nightshift layout flow <kimlik>.
# <ad>:
#   entry: POST /yol              # ya da: cli <ad> | job <ad> | schedule <ad> | ws <ad>
#   service: Sınıf.metot
#   steps:                        # sırayla; uses: infra|lib|features/<paket>[:veri]
#     - {do: "e-postayı ara", uses: "infra/store:users"}
#   outcomes:                     # ok zorunlu; diğer dallar error kodu ya da (sessiz dal) returns taşır; her dalın testi var
#     ok:     {returns: Out, writes: [users], test: test_x_ok}
#     taken:  {error: email_taken, test: test_x_taken}
"""


RLS_TEMPLATE = (STANDARDS / "backend" / "profiles" / "sql" / "rls.py").read_text(encoding="utf-8")   # iskelet infra/database/rls.py














# ── Sahiplik taslağı (.claude/ownership.yaml) ────────────────────────────────────────────────
OWNERSHIP = ".claude/ownership.yaml"
RULES_FILE = ".claude/rules/project.md"
SENSITIVE = re.compile(r"(auth|identity|session|permission|role|tenant|billing|payment|subscription|invoice|"
                       r"user|account|admin|secret|token|crypt|password|credential)", re.I)
DATA_PKGS = {"store", "database", "db", "storage"}






















TEMPLATE_KINDS = {"backend": [("features", "flat"), ("features", "engine"), ("lib", "engine"), ("lib", "pure"),
                              ("infra", "client"), ("infra", "store"), ("infra", "database"), ("infra", "telemetry"),
                              ("interface", "surface")]}

_SUBS: dict = {}


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _SUBS:
        import importlib.machinery
        import importlib.util
        path = Path(__file__).with_name(f"{name}.py")
        loader = importlib.machinery.SourceFileLoader(f"nightshift_scaffold_{name}", str(path))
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
for _name in ('sctpl', 'scown', 'scinit',):
    _sub(_name).bind(_HOST)
_take('sctpl', 'templates')
_take('scown', 'unplanned_text', 'unplan', 'register', 'ownership_draft', 'declared_apps', 'app_scopes', 'local_app_dir', '_side_areas', 'fill_gates', 'write_ownership', 'surface_home')
_take('scinit', 'test_command', 'check_test_command', 'scaffold', 'init')
