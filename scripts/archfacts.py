"""
arch/ altındaki türetilmiş dosyalar: koddan üretilir, elle yazılmaz; `nightshift layout check` her koşuda yeniden türetip
karşılaştırır (uyuşmazsa AR uyarısı). Görev dallarında yazılmaz (paralel dallar aynı dosyayı yazıp birleşmede çakışır):
ana dalda, birleşmeden sonra `nightshift layout facts` ile yenilenir; okuyan ajan önce check'teki AR uyarısına bakar.

  arch/entries.yaml   dışarı açılan her giriş (HTTP, CLI, iş, zamanlanmış iş): kod yeri, auth, akış, test sayısı
  arch/auth.yaml      kimlik doğrulama: mekanizma kanıtları, koruyucular, ara katmanlar, açık uçlar
  arch/tests.yaml     test takımı: türler (unit, integration, e2e, smoke, özel), testi olmayan girişler,
                      verified: yalnız testler gerçekten koşunca yazılır (nightshift layout facts --run)
  arch/runtime.yaml   süreçler, kuyruk (db / redis / kütüphane / özel) ve uyandırma, işler ve zamanlanmış işler

Kimse tahmini "doğru" diye yazmaz: kanıtı olmayan alan boş kalır, her kanıt dosya:satır taşır.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
from datetime import date
import importlib.machinery
import importlib.util
from pathlib import Path

FILES = ("arch/entries.yaml", "arch/auth.yaml", "arch/tests.yaml", "arch/runtime.yaml")
KNOWN_KINDS = ("unit", "integration", "e2e", "smoke")
AUTH_NAME = re.compile(r"user|admin|auth|actor|session|token|login|principal|account|member|owner|scope|permission|role|staff", re.I)
NOT_GUARD = re.compile(r"_(service|services|repo|client|uow|db|store|limiter|settings|deps)$", re.I)   # servis kurucuları koruyucu değil


def is_guard(name: str) -> bool:
    return bool(AUTH_NAME.search(name)) and not NOT_GUARD.search(name)


def loc(p, rel: str) -> str:
    """Mantıksal yol -> proje köküne göre gerçek yol (okuyan doğrudan açsın)."""
    root = p.cfg.src.relative_to(p.cfg.project).as_posix()
    real = p.cfg.real(rel)
    return f"{root}/{real}" if root not in ("", ".") else real


def q(text) -> str:
    return json.dumps(str(text), ensure_ascii=False)


def _deploymap():
    import importlib.util
    spec = importlib.util.spec_from_file_location("nightshift_deploymap_facts", Path(__file__).with_name("deploymap.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── paket kartları ──────────────────────────────────────────────────────────────────────────────
PKG_DIR = "arch/packages"
CARD_LAYERS = ("infra", "lib", "features")     # okuma sırası: önce alttakiler
HUMAN = ("contracts", "notes")                 # insanın yazdığı: yeniden üretimde korunur
OPS_CAP = 60


_LM = None


def libmap():
    """lib analizi (scripts/libmap.py): kart ve çapa check ile aynı sonucu kullanır."""
    global _LM
    if _LM is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("nightshift_libmap_" + __name__, Path(__file__).with_name("libmap.py"))
        _LM = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_LM)
    return _LM


_SUBS: dict = {}


def _sub(name: str):
    """scripts/<name>.py bir kez yüklenir."""
    if name not in _SUBS:
        path = Path(__file__).with_name(f"{name}.py")
        loader = importlib.machinery.SourceFileLoader(f"nightshift_archfacts_{name}", str(path))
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
for _name in ('aftest', 'afentry', 'afauth', 'afsuite', 'afrun', 'afcard', 'afreview', 'afwrite'):
    _sub(_name).bind(_HOST)
_take('aftest', '_segments', '_path_match', 'test_files', '_names', 'attr_types', '_helpers', '_test_funcs', 'op_tests', 'entry_tests')
_take('afentry', 'auth_of', 'flow_of', 'entries_doc')
_take('afauth', 'EVIDENCE', 'middleware', '_const', 'auth_doc')
_take('afsuite', 'tests_doc', 'split_verified', 'run_kind')
_take('afrun', 'QUEUE', 'WAKE', '_words', 'runtime_doc')
_take('afcard', 'PKG_DIR', 'CARD_LAYERS', 'HUMAN', 'OPS_CAP', 'card_path', 'packages', '_pkg_mods', 'package_hash', '_flow_bytes', '_legacy_package_hash', '_stdlib', '_externals', 'LOCKS', 'IMPORT_AS', 'versions', 'with_version', '_raises', 'users_of', '_outside_refs', '_flow_calls', '_kind', '_ports', 'load_card', '_flow', '_flow_key', 'concepts_block', 'lib_block', 'package_card', 'surface_ops', '_abstract', '_base', 'surface_tests', 'review_states')
_take('afreview', 'REVIEWS', 'FLOW_STATES', 'HASH_SKIP', 'DESCRIBE', '_behaviour_legacy', '_behaviour', 'change_kind', 'UNBOUND', '_bound', 'rebound_tests', 'tests_only', 'bound_only', 'described_only', '_code_dump', 'flow_hash', 'LINE_BREAKS', 'load_reviews', 'record_review', 'rehash_reviews', '_write_reviews', 'flow_review_states', 'approve')
_take('afwrite', 'build', 'write', '_CODE_LINE', '_CONCEPTS', '_concepts_shape', '_no_lines', 'drift')
