"""lib katmanının analizi (backend, Python): saflık (L1), dış paket (L2), motor katmanı (L4), iç döngü (LY), tip yolu (LT),
aşama/modül haritası, port uygulayıcıları ve yüzey. check (layout.py) ve paket kartı (archfacts.py) aynı sonucu kullanır.
Her fonksiyon archmap Index'i (idx) ve archmap modülünü (am) alır; dosya okumaz."""
import ast
import sys
from pathlib import Path

FACADE, TESTING, ROOT_SKIP = "engine", "testing", ("engine", "testing")


























































_BROAD = frozenset({"Exception", "BaseException", ""})

def _hostbind():
    import importlib.machinery
    import importlib.util
    name = "nightshift_hostbind"
    cached = sys.modules.get(name)
    if cached is not None:
        return cached
    path = Path(__file__).with_name("hostbind.py")
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    loader.exec_module(mod)
    return mod


_BIND = _hostbind().attach(__file__, globals(), "nightshift_libmap", preset=True, writable=True)
_HOST = _BIND.host


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    return _BIND.sub(name)


def _take(name: str, *attrs: str) -> None:
    _BIND.take(name, *attrs)


for _name in ('lmpure', 'lmlayer', 'lmport', 'lmeng',):
    _sub(_name).bind(_HOST)
_take('lmpure', 'packages', '_mods', '_match', '_excepted', 'rules', 'stages', 'helpers', '_guarded', '_qualnames', '_chain', 'impurities', '_stdlib', 'allowed_external', 'foreign', 'purity')
_take('lmlayer', '_reached', 'layering', '_children_key', 'graph', 'cycles', 'levels', 'crossings')
_take('lmport', '_is_protocol', '_meths', 'ports', 'outside_names', 'surface', 'stage_map', 'kind')
_take('lmeng', '_engine_mod', '_is_list_ann', '_is_bool_ann', '_fields', '_pkg_class', '_return_names', '_self_store', '_handler_names', '_has_raise', 'state_assigns', 'degraded_gaps', 'port_swallows')
