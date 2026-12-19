"""layout kural motorları: yerleşim, import, göç, sözleşme, istemci ve içerik denetimleri.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import importlib.machinery
import importlib.util
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent

LAYOUT = None
Violation = tuple[str, str, str]
_MODULES: dict = {}


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT, CONTRACT_BIND
    LAYOUT = mod
    CONTRACT_BIND = _contracts().CONTRACT_BIND


def _lay():
    if LAYOUT is None:
        raise RuntimeError("rules.bind(layout) çağrılmadı")
    return LAYOUT


def _engine(name: str):
    """scripts/<name>.py yüklenir ve layout konağı bağlanır."""
    if name not in _MODULES:
        loader = importlib.machinery.SourceFileLoader(f"nightshift_{name}", str(PKG / "scripts" / f"{name}.py"))
        spec = importlib.util.spec_from_loader(f"nightshift_{name}", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        _MODULES[name] = mod
    mod = _MODULES[name]
    if getattr(mod, "LAYOUT", None) is None:
        mod.bind(_lay())
    return mod


CONTRACT_DIR = "arch/contracts"


def _contracts():
    return _engine("contracts")


CONTRACT_BIND = None  # bind() sözleşme kalıbını yükler


def name_violations(cfg, rel: str):
    return _engine("placement").name_violations(cfg, rel)


def placement_violations(cfg, rels: list[str], whole: bool = True):
    return _engine("placement").placement_violations(cfg, rels, whole)


def exact_exists(path: Path) -> bool:
    return _engine("imports").exact_exists(path)


def py_imports(cfg, rel: str, text: str):
    return _engine("imports").py_imports(cfg, rel, text)


def ts_imports(cfg, rel: str, text: str):
    return _engine("imports").ts_imports(cfg, rel, text)


def excepted(cfg, rel: str, target: str) -> bool:
    return _engine("imports").excepted(cfg, rel, target)


def import_violations(cfg, files: dict[str, str]):
    return _engine("imports").import_violations(cfg, files)


def migration_root(cfg):
    return _engine("migrations").migration_root(cfg)


def alembic_ini(cfg):
    return _engine("migrations").alembic_ini(cfg)


def walk_own(project: Path):
    return _engine("migrations").walk_own(project)


def app_home(cfg):
    return _engine("migrations").app_home(cfg)


def alembic_ini_text(cfg, home: Path) -> str:
    return _engine("migrations").alembic_ini_text(cfg, home)


def inner_migration_dirs(cfg):
    return _engine("migrations").inner_migration_dirs(cfg)


def outside_migrations(cfg):
    return _engine("migrations").outside_migrations(cfg)


def tenancy(project: Path):
    return _engine("migrations").tenancy(project)


def migration_warnings(files, outside=None, tenancy_choice=None, roles: bool = False):
    return _engine("migrations").migration_warnings(files, outside, tenancy_choice, roles)


def core_warnings(cfg, files):
    return _engine("content").core_warnings(cfg, files)


def except_violations(files):
    return _engine("content").except_violations(files)


def except_warnings(files):
    return _engine("content").except_warnings(files)


def password_violations(files):
    return _engine("content").password_violations(files)


def sql_concat_violations(files):
    return _engine("content").sql_concat_violations(files)


def sensitive_lib_contract_errors(cfg, files):
    return _contracts().sensitive_lib_contract_errors(cfg, files)


def api_schema_violations(files):
    return _contracts().api_schema_violations(files)


def git_toplevel(path: Path):
    return _contracts().git_toplevel(path)


def contract_rules(project: Path):
    return _contracts().contract_rules(project)


def contract_binding_problems(cfg, files):
    return _contracts().contract_binding_problems(cfg, files)


def production_gate_warnings(cfg, files):
    return _contracts().production_gate_warnings(cfg, files)


def debug_gate_warnings(cfg, files):
    return _contracts().debug_gate_warnings(cfg, files)


def process_secret_warnings(cfg, secrets):
    return _contracts().process_secret_warnings(cfg, secrets)


def client_roles(cfg):
    return _engine("client").client_roles(cfg)


def is_client(layer: str, kind, name: str) -> bool:
    return _engine("client").is_client(layer, kind, name)


def client_warnings(cfg, files):
    return _engine("client").client_warnings(cfg, files)


def engine_warnings(files, any_path: bool = False):
    return _engine("content").engine_warnings(files, any_path)


def code_only(text: str) -> str:
    return _engine("content").code_only(text)


def content_violations(cfg, files):
    return _engine("content").content_violations(cfg, files)


def contract_violations(cfg, files):
    return _engine("surface").contract_violations(cfg, files)


def lib_violations(cfg, idx):
    return _engine("surface").lib_violations(cfg, idx)


def package_violations(cfg, files):
    return _engine("surface").package_violations(cfg, files)


def docstring_violations(cfg, files):
    return _engine("surface").docstring_violations(cfg, files)


def ts_docstring_violations(files):
    return _engine("surface").ts_docstring_violations(files)
