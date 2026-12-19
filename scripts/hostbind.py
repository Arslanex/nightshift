"""Canlı konak ve extract yükleme. Cepheler kullanır; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import importlib.machinery
import importlib.util
from pathlib import Path


class LiveHost:
    """Cephe globals: testler modülü sys.modules'e koymadan yüklese de güncel adları verir."""

    def __init__(self, ns: dict, *, writable: bool = False, dunder: bool = True):
        object.__setattr__(self, "_ns", ns)
        object.__setattr__(self, "_writable", writable)
        object.__setattr__(self, "_dunder", dunder)

    def __getattribute__(self, name: str):
        if name in {"_ns", "_writable", "_dunder"}:
            return object.__getattribute__(self, name)
        if object.__getattribute__(self, "_dunder") and name in {"__doc__", "__file__", "__name__"}:
            try:
                return object.__getattribute__(self, "_ns")[name]
            except KeyError as exc:
                raise AttributeError(name) from exc
        return object.__getattribute__(self, name)

    def __getattr__(self, name: str):
        try:
            return object.__getattribute__(self, "_ns")[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name: str, value) -> None:
        if object.__getattribute__(self, "_writable"):
            object.__getattribute__(self, "_ns")[name] = value
        else:
            object.__setattr__(self, name, value)


def load_module(path: Path, loader_name: str, host=None, preset: bool = False):
    """scripts/<ad>.py yüklenir; preset ise HOST exec öncesi bağlanır."""
    loader = importlib.machinery.SourceFileLoader(loader_name, str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    if preset and host is not None:
        mod.HOST = host
    loader.exec_module(mod)
    return mod


class Binder:
    """Bir cephenin extract önbelleği, canlı konağı ve _take."""

    def __init__(self, facade_file: str, ns: dict, prefix: str, *, preset: bool = False,
                 writable: bool = False, dunder: bool = True, scripts: Path | None = None):
        facade = Path(facade_file).resolve()
        self.ns = ns
        self.prefix = prefix
        self.preset = preset
        self.scripts = Path(scripts) if scripts is not None else facade.parent
        self.subs: dict = {}
        self.host = LiveHost(ns, writable=writable, dunder=dunder)

    def sub(self, name: str):
        if name not in self.subs:
            self.subs[name] = load_module(
                self.scripts / f"{name}.py",
                f"{self.prefix}_{name}",
                host=self.host,
                preset=self.preset,
            )
        return self.subs[name]

    def take(self, name: str, *attrs: str) -> None:
        mod = self.sub(name)
        for attr in attrs:
            self.ns[attr] = getattr(mod, attr)

    def bind_all(self, names) -> None:
        for name in names:
            self.sub(name).bind(self.host)


def attach(facade_file: str, ns: dict, prefix: str, *, preset: bool = False,
           writable: bool = False, dunder: bool = True, scripts: Path | None = None) -> Binder:
    return Binder(facade_file, ns, prefix, preset=preset, writable=writable, dunder=dunder, scripts=scripts)
