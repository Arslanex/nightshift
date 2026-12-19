"""lib katmanının analizi (backend, Python): saflık (L1), dış paket (L2), motor katmanı (L4), iç döngü (LY), tip yolu (LT),
aşama/modül haritası, port uygulayıcıları ve yüzey. check (layout.py) ve paket kartı (archfacts.py) aynı sonucu kullanır.
Her fonksiyon archmap Index'i (idx) ve archmap modülünü (am) alır; dosya okumaz."""
import ast
import sys
from pathlib import Path

FACADE, TESTING, ROOT_SKIP = "engine", "testing", ("engine", "testing")


























































_BROAD = frozenset({"Exception", "BaseException", ""})

_SUBS: dict = {}


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _SUBS:
        import importlib.machinery
        import importlib.util
        path = Path(__file__).with_name(f"{name}.py")
        loader = importlib.machinery.SourceFileLoader(f"nightshift_libmap_{name}", str(path))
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
for _name in ('lmpure', 'lmlayer', 'lmport', 'lmeng',):
    _sub(_name).bind(_HOST)
_take('lmpure', 'packages', '_mods', '_match', '_excepted', 'rules', 'stages', 'helpers', '_guarded', '_qualnames', '_chain', 'impurities', '_stdlib', 'allowed_external', 'foreign', 'purity')
_take('lmlayer', '_reached', 'layering', '_children_key', 'graph', 'cycles', 'levels', 'crossings')
_take('lmport', '_is_protocol', '_meths', 'ports', 'outside_names', 'surface', 'stage_map', 'kind')
_take('lmeng', '_engine_mod', '_is_list_ann', '_is_bool_ann', '_fields', '_pkg_class', '_return_names', '_self_store', '_handler_names', '_has_raise', 'state_assigns', 'degraded_gaps', 'port_swallows')
