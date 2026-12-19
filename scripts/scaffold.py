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


def templates(cfg: Cfg, layer: str, kind: str, name: str, traits: tuple[str, ...] = ()) -> dict[str, str]:
    N, C = name, camel(name)
    optional = [f[:-3] for f in _lay().client_roles(cfg) if f not in ("__init__.py", "client.py")]
    if traits and not _lay().is_client(layer, kind, name):
        raise _lay().LayoutError("--traits yalnız infra istemci paketinde" + (" (veri adı: --kind client ver)" if layer == "infra" and kind is None else ""))
    if set(traits) - set(optional):
        raise _lay().LayoutError(f"bilinmeyen özellik: {', '.join(sorted(set(traits) - set(optional)))} (olanlar: {', '.join(optional)})")
    if cfg.std == "backend" and layer == "infra" and kind == "telemetry":   # kayıt yapılandırması (issue #14)
        base = _lay().STANDARDS / "backend" / "kinds" / "telemetry"
        return {f.name: f.read_text(encoding="utf-8") for f in sorted(base.glob("*.py"))}
    if cfg.std == "backend" and layer == "interface":  # yüzey adları kapalı; şablon standards/backend/surfaces/<ad>/
        base = _lay().STANDARDS / "backend" / "surfaces" / name
        if not base.is_dir():
            raise _lay().LayoutError(f"yüzey yok: {name} (olanlar: {', '.join(sorted(d.name for d in base.parent.iterdir() if d.is_dir()))})")
        return {f.relative_to(base).as_posix(): f.read_text(encoding="utf-8")
                for f in sorted(base.rglob("*.py")) if "__pycache__" not in f.parts}
    if cfg.std == "backend":
        table = {
            ("features", "flat"): {
                "__init__.py": f'"""{PURPOSE}"""\n\nfrom .service import {C}Service\n\n__all__ = ["{C}Service"]\n',
                "errors.py": f"from enum import Enum\n\n\nclass {C}ErrorCode(str, Enum):\n    not_found = \"{N}_not_found\"\n",
                "schema.py": f"from pydantic import BaseModel\n\n\nclass {C}In(BaseModel):\n    pass\n\n\nclass {C}Out(BaseModel):\n    id: str\n",
                "service.py": f"class {C}Service:\n    \"\"\"Açık metot *In alır, *Out döner. Akış tek metotta: yükle, karar ver, modeli kur, depoya ver, Out dön.\"\"\"\n",
            },
            ("features", "engine"): {
                "__init__.py": f'"""{PURPOSE}"""\n\n__all__: list[str] = []\n',
                "errors.py": f"from enum import Enum\n\n\nclass {C}ErrorCode(str, Enum):\n    unavailable = \"{N}_unavailable\"\n",
                "wiring.py": f"from dataclasses import dataclass\n\n\n@dataclass(frozen=True)\nclass {C}Deps:\n    \"\"\"Süreç ömürlü istemciler (bootstrap kurar).\"\"\"\n",
                "adapters.py": "# Motor portlarının gerçek uygulamaları\n",
                f"{N}/__init__.py": "",
                f"{N}/service.py": f"class {C}Service:\n    \"\"\"kilit, UoW-1 yükle, motor, UoW-2 kaydet: akış bu metotta görünür.\"\"\"\n",
                f"{N}/schema.py": "from pydantic import BaseModel\n",
            },
            ("lib", "engine"): {
                "__init__.py": (
                    f'"""{PURPOSE}"""\n\nfrom .config import {C}Config\nfrom .engine import {C}Engine\n'
                    f"from .ports import Clock, ClockError, ProgressSink, SinkError\n"
                    f"from .types import Degraded, {C}Request, {C}Result\n\n"
                    f'__all__ = ["Clock", "ClockError", "Degraded", "ProgressSink", "SinkError", '
                    f'"{C}Config", "{C}Engine", "{C}Request", "{C}Result"]\n'
                ),
                "engine.py": (
                    f"from .config import {C}Config\nfrom .ports import Clock, ClockError, ProgressSink, SinkError\n"
                    f"from .types import {C}Request, {C}Result\n\n\n"
                    f"class {C}Engine:\n"
                    f'    """Cephe: tek orkestratör. Durumsuz; süreç ömürlü bağımlılık kurucudan, ilerleme argümandan."""\n\n'
                    f"    def __init__(self, config: {C}Config, clock: Clock) -> None:\n"
                    f"        self.config = config\n        self.clock = clock\n\n"
                    f"    def run(self, request: {C}Request, sink: ProgressSink | None = None) -> {C}Result:\n"
                    f"        if sink is not None:\n"
                    f"            try:\n                sink.tick(\"run\")\n"
                    f"            except SinkError:\n                pass\n"
                    f"        try:\n            as_of = self.clock.now()\n"
                    f"        except ClockError:\n            raise\n"
                    f"        return {C}Result(value=request.value, as_of=as_of)\n"
                ),
                "ports.py": (
                    "from datetime import datetime\nfrom typing import Protocol\n\n\n"
                    "class ClockError(Exception):\n    \"\"\"Saat okunamadı; asıl çağrı çağırana çıkar.\"\"\"\n\n\n"
                    "class SinkError(Exception):\n    \"\"\"İlerleme bildirimi başarısız; karar değişmez.\"\"\"\n\n\n"
                    "class Clock(Protocol):\n    def now(self) -> datetime: ...\n\n\n"
                    "class ProgressSink(Protocol):\n    def tick(self, label: str) -> None: ...\n"
                ),
                "config.py": f"from dataclasses import dataclass\n\n\n@dataclass(frozen=True)\nclass {C}Config:\n    pass\n",
                "types.py": (
                    "from dataclasses import dataclass, field\nfrom datetime import datetime\n\n\n"
                    "@dataclass(frozen=True)\nclass Degraded:\n    step: str\n    error: str\n\n\n"
                    f"@dataclass(frozen=True)\nclass {C}Request:\n    value: int\n\n\n"
                    f"@dataclass(frozen=True)\nclass {C}Result:\n    value: int\n    as_of: datetime\n"
                    "    degraded: list[Degraded] = field(default_factory=list)\n"
                ),
                "testing.py": (
                    "from datetime import datetime\n\n\nclass FixedClock:\n"
                    "    def __init__(self, at: datetime) -> None:\n        self.at = at\n\n"
                    "    def now(self) -> datetime:\n        return self.at\n"
                ),
            },
            ("lib", "pure"): {
                "__init__.py": f'"""{PURPOSE} (saf kurallar, I/O yok)"""\n\n# Konu başına bir modül (refunds.py, windows.py…); ortak tipler types.py. Port, alt paket, saat, rastgelelik yok.\n__all__: list[str] = []\n',
                "types.py": "from pydantic import BaseModel\n",
            },
            ("infra", "client"): {   # şekil core.yaml client_shape; --traits rol dosyalarını açar (issue #13)
                "__init__.py": f'"""{PURPOSE}"""\n\nfrom .client import {C}Client\n\n__all__ = ["{C}Client"]\n',
                "client.py": (f"class {C}Client:\n    \"\"\"\n    Taşıyıcı: dış sistemin tek sözleşmesi. Sağlayıcı ucu başına bir metot. İş kuralı yok.\n"
                              "    Sınır bir sözleşme (Protocol) ve dönüş tipidir. SDK nesnesi metottan çıkmaz.\n"
                              "    Kurucuyu bootstrap bir kez çağırır; kip (gerçek ya da aynı sözleşmenin sahtesi) orada seçilir (C6).\n"
                              "    Her dış çağrı core.retry.run_attempts(yer, op, translate) içinden geçer.\n"
                              "    Yer lock, request ya da worker'dır. Ağ, zaman aşımı ve yanlış anahtar core.errors ailesine çevrilir.\n"
                              "    Sağlayıcının beklenen sonucu (red, başarısız iade) istisna değil, dönüş tipinin durum alanıdır.\n"
                              "    Hız sınırında RateLimited(PROVIDER, retry_after=retry_after(başlık, clock.now())).\n"
                              "    \"\"\"\n\n"
                              f"    PROVIDER = \"{N}\"\n"),
                **{f: f'"""{role[0].upper()}{role[1:]}."""\n' for f, role in _lay().client_roles(cfg).items()
                   if f[:-3] in traits},
            },
            ("infra", "database"): {   # sql profili: bağlantı, oturum (unit of work), tablo tabanı, modeller, depolar, göçler
                "__init__.py": '"""İlişkisel veritabanı: bağlantı, işlem sınırı, tablo tabanı, modeller ve depolar."""\n\nfrom .engine import make_engine\nfrom .rls import rls_problems\nfrom .uow import UnitOfWork\n\n__all__ = ["UnitOfWork", "make_engine", "rls_problems"]\n',
                "rls.py": RLS_TEMPLATE,
                "engine.py": ("from sqlalchemy import Engine, create_engine\n\n\ndef make_engine(url: str, **options) -> Engine:\n"
                              "    \"\"\"\n    Veritabanı bağlantısı (URL ortamdan gelir); iş kuralı yok.\n"
                              "    hide_parameters: SQL parametreleri (e-posta gibi kişisel veri) hata metnine ve kayda yazılmaz.\n"
                              "    pool_pre_ping: kopmuş bağlantı havuzdan verilmeden önce yenilenir.\n"
                              "    Sürücüye özgü bağlantı zaman aşımı options ile verilir (psycopg: connect_args={\"connect_timeout\": 5}).\n    \"\"\"\n"
                              "    return create_engine(url, hide_parameters=True, pool_pre_ping=True, **options)\n"),
                "uow.py": ("from collections.abc import Callable\nfrom typing import Self\n\nfrom sqlalchemy import event, text\n\n\nclass UnitOfWork:\n"
                           "    \"\"\"\n    Tek işlem sınırı: depolar aynı oturumu paylaşır, commit burada. Depo commit etmez.\n"
                           "    Her depo alanı tipiyle kurulur (self.users: UsersRepo = UsersRepo(self.session)); akış analizi\n"
                           "    `with UnitOfWork(...) as uow: uow.users.find(...)` çağrısını bu tiplerden çözer. Tipsiz alan akışta görünmez.\n"
                           "    Kiracı her transaction başında set_config(..., true) ile kurulur: transaction bitince düşer, havuzdaki\n"
                           "    bağlantıyla sonraki isteğe sızmaz (oturum düzeyi SET sızar; nightshift layout check C1 yasaklar).\n"
                           "    read_only=True okuma isteğinde SET TRANSACTION READ ONLY açar.\n"
                           "    after_commit, commit başarılı olunca koşacak işi sıraya alır (kuyruk, önbellek). Rollback'te koşmaz.\n"
                           "    Yavaş dış çağrı bu sınıfın içinde yapılmaz.\n    \"\"\"\n\n"
                           "    def __init__(self, session_factory, tenant_id: str | None = None, *, read_only: bool = False) -> None:\n"
                           "        self._factory = session_factory\n        self._tenant = tenant_id\n"
                           "        self._read_only = read_only\n        self._after: list[Callable[[], None]] = []\n\n"
                           "    def __enter__(self) -> Self:\n        self.session = self._factory()\n"
                           "        event.listen(self.session, \"after_begin\", self._scope)\n"
                           "        # self.users: UsersRepo = UsersRepo(self.session)\n        return self\n\n"
                           "    def _scope(self, session, transaction, connection) -> None:\n"
                           "        if self._read_only:\n"
                           "            connection.execute(text(\"SET TRANSACTION READ ONLY\"))\n"
                           "        connection.execute(text(\"select set_config('app.tenant_id', :t, true)\"), {\"t\": self._tenant or \"\"})\n\n"
                           "    def after_commit(self, fn: Callable[[], None]) -> None:\n        self._after.append(fn)\n\n"
                           "    def __exit__(self, *exc) -> None:\n        if exc[0] is not None:\n            self.session.rollback()\n"
                           "        self._after.clear()\n        self.session.close()\n\n"
                           "    def commit(self) -> None:\n        self.session.commit()\n"
                           "        pending, self._after = self._after, []\n        for fn in pending:\n            fn()\n"),
                "base.py": "# Tablo tabanı (declarative base) ve ortak sütunlar\n",
                "models/__init__.py": "",
                "repos/__init__.py": ("\"\"\"\nDepo sayfası tek biçimdedir. Ofset yok.\n"
                                       "Sıra bir anahtar ve kimliktir. Sorgu limit+1 satır okur. Fazla satır sonraki imleci taşır.\n"
                                       "Sayfa tipi core.pagination içindedir. Depo PageRequest alır, Page döner. Sorgu bu pakette kalır.\n\"\"\"\n"),
            },
            ("infra", "store"): {
                "__init__.py": '"""Tek belge deposu: bağlantı, indeks kaydı, kiracı tabanı."""\n\nfrom .client import StoreClient\nfrom .tenant import TenantRepo\n\n__all__ = ["StoreClient", "TenantRepo"]\n',
                "client.py": "class StoreClient:\n    \"\"\"Veritabanı bağlantısı; iş kuralı yok.\"\"\"\n",
                "indexes.py": "# Bütün indeksler burada tek kayıttır (göç yerine)\nINDEXES: dict[str, list[dict]] = {}\n",
                "tenant.py": "class TenantRepo:\n    \"\"\"\n"
                              "    Her sorguya kiracı anahtarını zorlayan taban sınıf. Depo model alır, model döner (collections/).\n"
                              "    Sayfa core.pagination ile aynıdır: PageRequest alır, Page döner, ofset yok.\n"
                              "    \"\"\"\n",
                "collections/__init__.py": ('"""Belge şemaları: koleksiyon başına bir dosya (dosya adı koleksiyon adıdır), tek belge sınıfı."""\n\n'
                                            "class Ref:\n    \"\"\"Başvuru işareti (çalışma anında etkisiz): "
                                            "student_id: Annotated[str, Ref(\"students\")]. Silinince davranışı uygulama kuralıdır.\"\"\"\n\n"
                                            "    def __init__(self, collection: str) -> None:\n        self.collection = collection\n\n\n"
                                            "__all__ = [\"Ref\"]\n"),
                "repos/__init__.py": "",
            },
        }
    else:
        table = {
            ("widgets", "widget"): {
                "meta.ts": "import { defineWidget } from '@/shared/page'\n\nexport default defineWidget({ defer: 'visible' })\n",
                "View.tsx": f"export default function {C}(props: Record<string, unknown>) {{\n  return <section data-widget=\"{N}\" {{...props}} />\n}}\n",
            },
            ("widgets", "data"): {
                "meta.ts": "import { defineWidget } from '@/shared/page'\n\nexport default defineWidget({ defer: 'visible' })\n",
                "api.ts": "// Bu widget'ın backend çağrıları; yalnız shared/api yardımcıları. Her çağrı states.yaml calls'ta bildirilir.\nimport { get } from '@/shared/api'\n\nexport const load = () => get<unknown>('/TODO')\n",
                "labels.ts": "// Kullanıcıya görünen metinler; hata kodları anahtar olarak burada karşılanır.\nexport const labels: Record<string, string> = {\n  error: 'Bir şeyler ters gitti',\n}\n",
                "states.yaml": (
                    "# Widget sözleşmesi: çağırdığı uçlar, gösterdiği hâller, karşıladığı hata kodları. Her madde bir teste bağlı.\n"
                    "calls:\n"
                    "  load:\n"
                    "    endpoint: GET /TODO        # backend akışının entry'si (nightshift layout anchor backend'de görünür)\n"
                    "    errors: {}                 # backend bu uç için kod bildiriyorsa: <kod>: {label: <labels.ts anahtarı>, test: \"<test başlığı>\"}\n"
                    "states:\n"
                    "  loading: {test: TODO}\n"
                    "  ok:      {test: TODO}\n"
                    "  error:   {test: TODO}\n"),
                "View.tsx": f"import {{ useLoad }} from '@/shared/hooks/useLoad'\nimport {{ errorText }} from '@/shared/api'\nimport {{ load }} from './api'\nimport {{ labels }} from './labels'\n\nexport default function {C}() {{\n  const res = useLoad(load, [])\n  if (res.state === 'loading') return <section data-widget=\"{N}\" aria-busy=\"true\" />\n  if (res.state === 'error') return <section data-widget=\"{N}\" role=\"alert\">{{errorText(res.error, labels)}}</section>\n  return <section data-widget=\"{N}\">{{JSON.stringify(res.data)}}</section>\n}}\n",
            },
            ("templates", "template"): {
                "meta.ts": "import { defineTemplate } from '@/shared/page'\n\nexport default defineTemplate({ slots: ['main'] })\n",
                "Template.tsx": f"import type {{ ReactNode }} from 'react'\n\nexport default function {C}({{ slots }}: {{ slots: Record<string, ReactNode> }}) {{\n  return <main>{{slots.main}}</main>\n}}\n",
            },
            ("pages", "page"): {
                "page.ts": f"import {{ definePage }} from '@/shared/page'\n\nexport default definePage({{\n  route: '/{N}',\n  template: 'app-shell',\n  slots: {{ main: [] }},\n}})\n",
            },
        }
    kinds = {k: v for (la, k), v in table.items() if la == layer}
    if not kinds:
        raise _lay().LayoutError(f"{layer} katmanında scaffold yok (olanlar: {', '.join(sorted({la for la, _ in table}))})")
    sql = str(cfg.manifest.get("profile") or "") == "sql"
    if cfg.std == "backend" and layer == "infra":
        if kind == "store" and sql:
            raise _lay().LayoutError("store belge deposu (nosql) iskeletidir; sql profilinde --kind database")
        if kind == "database" and not sql:
            raise _lay().LayoutError("database sql iskeletidir; bu proje sql profilinde değil (--kind store ya da client)")
        if kind is None and name in DATA_PKGS:
            kind = "database" if sql else "store"   # veri paketi adı: profilin veri iskeleti
        if kind is None:
            kind = "client"
    kind = kind or next(iter(kinds))
    if kind not in kinds:
        raise _lay().LayoutError(f"{layer} için tür geçersiz: {kind} (olanlar: {', '.join(kinds)})")
    return kinds[kind]


def unplanned_text(cfg: Cfg, layer: str, name: str) -> str | None:
    """Paket planned'dan çıkınca bildirimin yeni metni; planlı değilse None. Düzenlenemiyorsa (tek satır {...} biçimi)
    LayoutError: scaffold bunu bir şey yazmadan önce sorar, bildirim yarım kalmaz."""
    if name not in cfg.planned.get(layer, []):
        return None
    path = getattr(cfg, "manifest_file", None) or _lay().manifest_path(cfg.project)
    text = _lay().edit_list(path.read_text(encoding="utf-8"), "planned", layer, lambda items: [i for i in items if i != name])
    if text is None:
        raise _lay().LayoutError(f"{_lay().MANIFEST} içinde 'planned.{layer}: [...]' satırı bulunamadı (planned blok biçiminde olmalı: "
                          f"'planned:' altında '  {layer}: [{name}]'; tek satır {{...}} biçimi düzenlenemez); hiçbir şey yazılmadı")
    return text


def unplan(cfg: Cfg, layer: str, name: str) -> bool:
    """Kodu açılan paketi planned bloğundan çıkarır."""
    text = unplanned_text(cfg, layer, name)
    if text is None:
        return False
    path = getattr(cfg, "manifest_file", None) or _lay().manifest_path(cfg.project)
    path.write_text(text, encoding="utf-8")
    cfg.planned[layer].remove(name)
    return True


def register(cfg: Cfg, layer: str, name: str, position: str) -> bool:
    path = getattr(cfg, "manifest_file", None) or _lay().manifest_path(cfg.project)
    text = path.read_text(encoding="utf-8")
    if name in (cfg.inventory.get(layer) or []):
        return False
    new = _lay().edit_list(text, "inventory", layer, lambda items: items if name in items else [name, *items] if position == "first" else [*items, name])
    if new is None:
        raise _lay().LayoutError(f"{_lay().MANIFEST} içinde 'inventory.{layer}: [...]' satırı bulunamadı; adı elle ekle")
    if new == text:
        return False
    path.write_text(new, encoding="utf-8")
    return True


# ── Test komutu ──────────────────────────────────────────────────────────────────────────────
def test_command(project: Path, src: str | None = None) -> str:
    """Projenin test komutu. Araç kilit dosyasından çıkar; kaynak kökünden proje köküne doğru aranır
    (monorepo'da backend/uv.lock gibi). Komut proje kökünden koşar; {ids} proje köküne göre yollardır."""
    d = project / src if src and (project / src).is_dir() else project
    while True:
        rel = d.relative_to(project).as_posix()
        if (d / "uv.lock").exists():
            return "uv run" + ("" if rel == "." else f" --project {rel}") + " pytest -q {ids}"
        if (d / "poetry.lock").exists() and rel == ".":
            return "poetry run pytest -q {ids}"
        if d == project:
            break
        d = d.parent
    return ("python" if shutil.which("python") else "python3") + " -m pytest -q {ids}"


def check_test_command(cfg: "Cfg", template: str) -> None:
    """Komutun ilk programı yoksa testler 'kaldı' diye görünür ve kod suçlanır; koşmadan önce söyle."""
    import shlex
    try:
        words = [w for w in shlex.split(template) if "=" not in w.split("/")[0] or w.startswith("{")]
    except ValueError:
        words = []
    first = words[0] if words else ""
    if not first or "/" in first or first in ("cd", "env", "exec", "sh", "bash"):
        return
    if not shutil.which(first):
        hint = test_command(cfg.project, cfg.manifest.get("root"))
        raise _lay().LayoutError(f"test komutu çalışmıyor: '{first}' bu makinede yok. {_lay().MANIFEST} içindeki tests.run satırını düzelt"
                          + (f' (öneri: "{hint}")' if hint != template else ""))


# ── Sahiplik taslağı (.claude/ownership.yaml) ────────────────────────────────────────────────
OWNERSHIP = ".claude/ownership.yaml"
RULES_FILE = ".claude/rules/project.md"
SENSITIVE = re.compile(r"(auth|identity|session|permission|role|tenant|billing|payment|subscription|invoice|"
                       r"user|account|admin|secret|token|crypt|password|credential)", re.I)
DATA_PKGS = {"store", "database", "db", "storage"}


def ownership_draft(project: Path) -> tuple[str, list[str], str]:
    """Haritadan risk alanları taslağı: (ownership.yaml metni, hassas paketler ve nedenleri, kural dosyası metni).
    Tahmin: ad, katman ve arch/data.yaml'da pii taşıyan varlığın sahibi özellik; insan gözden geçirir."""
    cfg = _lay().load(project)
    files = _lay().list_files(cfg)
    src = cfg.src.relative_to(project).as_posix()
    why: dict[str, str] = {}
    for layer, names in cfg.inventory.items():
        for pkg in names:
            if layer == "infra" and pkg in DATA_PKGS:
                why[f"{layer}/{pkg}"] = "veri modeli"
            elif SENSITIVE.search(pkg):
                why[f"{layer}/{pkg}"] = "kimlik, yetki ya da para"
    feats = cfg.inventory.get("features", []) + cfg.planned.get("features", [])
    for spec in _lay().datamodel().entities(cfg.data).values():   # kişisel veri taşıyan varlığın sahibi özellik (planlı dahil)
        fields = spec.get("fields") if isinstance(spec.get("fields"), dict) else {}
        if spec.get("feature") in feats and any(isinstance(x, dict) and x.get("pii") is True for x in fields.values()):
            why.setdefault(f"features/{spec['feature']}", "kişisel veri")
    paths: list[str] = []
    for key in why:
        if not cfg.mapped:   # eşlenmiş projede yol gerçek dosyalardan gelir; kodu olmayan paket yazılmaz
            paths.append(f"{src}/{key}/**")
            continue
        mine = {cfg.real(r) for r in files if r.startswith(key + "/") or _lay().strip_ext(r) == key}
        rest = {cfg.real(r) for r in files} - mine
        for d in sorted({os.path.dirname(r) for r in mine}):   # klasörün tamamı bu paketinse klasörü, değilse dosyaları yaz
            inside = {r for r in mine if os.path.dirname(r) == d}
            shared = any(r.startswith(d + "/") for r in rest)
            paths += [f"{src}/{d}/**"] if d and not shared else sorted(f"{src}/{r}" for r in inside)
    locks = []
    ini = (_lay().app_home(cfg) / "alembic.ini").is_file()   # göç kökü henüz açılmamış olabilir (init yalnız alembic.ini yazar)
    for name in ("migrations", "alembic"):
        if (name == "migrations" and ini) or any(name in dirs for _, dirs, _ in _lay().walk_own(project)):
            paths.append(f"**/{name}/**")
            locks = ["migrations"]
    paths = list(dict.fromkeys(paths))
    tests = cfg.manifest.get("tests") or {}
    troot = _lay().NIGHTSHIFT.tests_root(cfg.manifest)   # frontend testleri widget klasöründe (kaynak ağacında)
    run = _lay().NIGHTSHIFT.app_test_command(cfg.project)   # kapı komutu; sahiplik dosyası onu `test: app` ile anar
    top = src.split("/")[0]
    q = lambda xs: "[" + ", ".join(f'"{x}"' for x in xs) + "]"
    side = _side_areas(project, {top, troot.split("/")[0]}, q, declared_apps(project))
    deps = ["pyproject.toml", "*.lock", "requirements*.txt", "alembic.ini", "package.json", "package-lock.json", "pnpm-lock.yaml",
            "tsconfig*.json"]
    config = deps + [".gitignore", "seed/**"]
    apps = [_lay().app_folder(src), *(ln.split(":")[0].strip() for ln in side if re.match(r"  \S", ln))]
    for d in filter(None, apps):   # çok uygulamalı depo (issue #4): uygulama klasöründeki bağımlılık dosyası da yapılandırmadır
        config += [f"{d}/{x}" for x in deps]
    lint_cmds = ["nightshift layout check"]
    if cfg.ts:
        pkg = project / "package.json"
        try:
            scripts = (json.loads(pkg.read_text(encoding="utf-8")) or {}).get("scripts") or {} if pkg.is_file() else {}
        except (OSError, ValueError):
            scripts = {}
        if scripts.get("typecheck"):
            lint_cmds.append("npm run typecheck")
        elif (project / "tsconfig.json").is_file():
            lint_cmds.append("npx tsc --noEmit")
    common = [f"    rules: {RULES_FILE}", f"    lint: {q(lint_cmds)}"] + ([f"    test: {_lay().NIGHTSHIFT.APP_TEST}   # komut architecture.yaml tests.run'dan gelir"] if run else [])
    out = ["# nightshift layout ownership ile haritadan üretilen taslak. Hassas alan ad ve katmandan tahmin edildi: gözden geçir.",
           "version: 1", "max_rounds: 2", "budget_minutes: 60", "gate_timeout_minutes: 20", "areas:"]
    if paths:
        out += ["  sensitive:            # " + "; ".join(f"{k}: {v}" for k, v in why.items()),
                f"    paths: {q(paths)}", "    risk: C3", *common] + ([f"    locks: {q(locks)}"] if locks else [])
    out += ["  arch:                 # mimari haritası, kurallar ve bu dosya: yapısal değişiklik",
            '    paths: ["arch/**", ".claude/ownership.yaml", ".claude/rules/**"]', "    risk: C3", f"    rules: {RULES_FILE}",
            "  code:", f"    paths: {q(list(dict.fromkeys([top + '/**', troot + '/**'])))}"]
    if paths:
        out.append(f"    exclude: {q(paths)}")
    out += ["    risk: C2", *common,
            "  deploy:               # dağıtım dosyaları (nightshift:deployer yazar); container ve nginx -t kullanıcının ya da test komutunun",
            '    paths: ["deploy/**", ".github/**", "**/Dockerfile*", "**/.dockerignore", "**/.env.example"]', "    risk: C3", f"    rules: {RULES_FILE}",
            '    lint: ["nightshift layout check"]',
            *side,
            "  config:               # kök ve uygulama klasörü yapılandırması: bağımlılık ve araç ayarı",
            f'    paths: {q(config)}', "    risk: C3", f"    rules: {RULES_FILE}",
            "  docs:", '    paths: ["docs/**", "*.md"]', '    exclude: ["arch/**", ".claude/**"]', "    risk: C0", f"    rules: {RULES_FILE}",
            "# Hiçbir alana girmeyen dosyalar: nightshift unowned listeler; alana ekle ya da buraya yaz.",
            "unowned: []",
            "risk:",
            '  C0: {review: false, approval: false, note: "belge, yorum"}',
            '  C2: {review: true, approval: false, note: "uygulama kodu"}',
            '  C3: {review: true, approval: true, note: "veri modeli, kimlik, yetki, para, mimari"}', ""]
    rules = "\n".join([
        "# Proje kuralları", "",
        f"- Yerleşim ve import yönü: `nightshift layout check` (standart: {cfg.std}" + (f", profil: {cfg.manifest['profile']}" if cfg.manifest.get("profile") else "") + "). Temiz olmadan teslim yok.",
        "- Mimari haritası `arch/` altındadır; türetilen dosyalar elle düzenlenmez.",
        "- Akışın niyeti `arch/flows/<feature>/<kavram>.yaml`'dadır; kod ona uyar, her dalın testi vardır (`nightshift layout verify`). Akışı dosyayı açmadan oku: `nightshift layout flow <kimlik>`.",
        "- Test: `arch/architecture.yaml` `tests.run` (kapı, faz çıkışı ve `nightshift layout verify --run` aynı komutu koşar)." if run
        else "- Test komutu `arch/architecture.yaml` `tests.run` alanına yazılmalı.",
        "- Para, yetki, silme ve veri bütünlüğü mantığı aynı işte test alır.", ""])
    return "\n".join(out), [f"{k}: {v}" for k, v in why.items()], rules


def declared_apps(project: Path) -> list[str]:
    """arch/system.yaml apps'teki bu depodaki uygulama klasörleri (repo'lu satır hariç); klasör henüz olmayabilir
    (kodu ilk göreviyle gelecek frontend). Dosya yoksa ya da okunamazsa boş: hatasını nightshift layout check söyler."""
    sy = _lay().system()
    data, _ = sy.read(project, _lay().NIGHTSHIFT.parse_yaml)
    out: list[str] = []
    for spec in sy.section(data or {}, "apps").values():
        d = local_app_dir(spec)
        if d and d not in out:
            out.append(d)
    return out


def app_scopes(project: Path) -> dict[str, str]:
    """Karar kapsamı olarak yazılabilen uygulama adları ve klasörleri -> klasör (arch/system.yaml apps ve kendi bildirimi olan klasörler)."""
    out: dict[str, str] = {}
    data, _ = _lay().system().read(project, _lay().NIGHTSHIFT.parse_yaml)
    for name, spec in _lay().system().section(data or {}, "apps").items():
        d = local_app_dir(spec)
        if d:
            out[str(name)] = out[d] = d
    for d in _lay().app_roots(project):
        rel = d.relative_to(project).as_posix()
        out.setdefault(rel, rel)
    return out


def local_app_dir(spec) -> str:
    """apps satırının bu depodaki klasörü; repo'lu, geçersiz ya da kök (boş/".") satır için boş."""
    d = str(spec.get("dir") or "").strip().strip("/") if isinstance(spec, dict) and not spec.get("repo") else ""
    return d if d and _lay().deploymap().app_dir_ok(d) else ""


def _side_areas(project: Path, taken: set[str], q, declared: list[str]) -> list[str]:
    """Haritanın dışındaki uygulama klasörleri (ör. aynı depodaki frontend/): kökte kendi package.json'u olan her klasör ve
    arch/system.yaml apps'te bildirilen her klasör (henüz yoksa da) bir alan olur. Alansız dosyanın işi kapısız açılır;
    test ve lint komutu package.json betiklerinden okunur."""
    found = {p.name for p in project.iterdir() if p.is_dir() and not p.name.startswith(".") and (p / "package.json").is_file()}
    out: list[str] = []
    for name in sorted(found | set(declared)):
        if name.split("/")[0] in taken or name in {"deploy", "docs", "arch", "seed", "node_modules"}:
            continue
        pkg = project / name / "package.json"
        try:
            scripts = (json.loads(pkg.read_text(encoding="utf-8")) or {}).get("scripts") or {} if pkg.is_file() else {}
        except (OSError, ValueError):
            scripts = {}
        why = ("komutlar package.json betiklerinden" if pkg.is_file()
               else "arch/system.yaml'da bildirildi, package.json henüz yok: gelince: nightshift layout ownership --gates")
        out += [f"  {name}:" + " " * max(1, 21 - len(name)) + f"# haritanın dışında (nightshift layout check bakmaz); {why}",
                f'    paths: ["{name}/**"]',
                "    risk: C2", f"    rules: {RULES_FILE}"]
        home = project / name
        lint_cmds: list[str] = []
        if scripts.get("lint"):
            lint_cmds.append(f"cd {name} && npm run lint")
        if scripts.get("typecheck"):
            lint_cmds.append(f"cd {name} && npm run typecheck")
        elif (home / "tsconfig.json").is_file() and "tsc --noEmit" not in " ".join(lint_cmds):
            lint_cmds.append(f"cd {name} && npx tsc --noEmit")
        if lint_cmds:
            out.append(f"    lint: {q(lint_cmds)}")
        if scripts.get("test"):
            out.append(f"    test: {q([f'cd {name} && npm test'])}")
    return out


def fill_gates(project: Path) -> list[str]:
    """Var olan ownership.yaml'da lint ve test satırı olmayan alana taslağın kapı satırlarını ekler (ör. ön yüzün package.json'u
    sonradan geldi). Başka satıra dokunmaz; elle yazılmış kapı korunur."""
    dest = project / OWNERSHIP
    if not dest.exists():
        raise _lay().LayoutError(f"{OWNERSHIP} yok: nightshift layout ownership --write")
    def blocks(lines: list[str]) -> dict[str, list[int]]:   # areas altındaki alan adı -> [başlık satırı, blok sonu]
        out: dict[str, list[int]] = {}
        name, inside = None, False
        for i, ln in enumerate(lines):
            if ln.strip() and not ln.startswith((" ", "#")):
                inside, name = ln.startswith("areas:"), None
            elif inside and (m := re.match(r"  ([\w-]+):", ln)):
                name, out[m.group(1)] = m.group(1), [i, i + 1]
            elif name and ln.startswith("    "):
                out[name][1] = i + 1
        return out
    draft = ownership_draft(project)[0].splitlines()
    lines = dest.read_text(encoding="utf-8").splitlines()
    have, want = blocks(lines), blocks(draft)
    added: list[str] = []
    for name, (i, j) in sorted(have.items(), key=lambda kv: kv[1][0], reverse=True):   # sondan: önceki konumlar kaymaz
        if name not in want or any(re.match(r"    (lint|test):", ln) for ln in lines[i:j]):
            continue
        new = [ln for ln in draft[want[name][0]:want[name][1]] if re.match(r"    (lint|test):", ln)]
        if new:
            lines[j:j] = new
            lines[i] = re.sub(r"arch/system\.yaml'da bildirildi, package\.json henüz yok.*$", "komutlar package.json betiklerinden", lines[i])
            added.append(f"{name}: " + "; ".join(ln.strip() for ln in new))
    if added:
        dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [f"kapı eklendi: {x}" for x in sorted(added)] or ["eklenecek kapı yok (kapısız alanın taslakta da komutu yok)"]


def write_ownership(project: Path) -> list[str]:
    dest = project / OWNERSHIP
    if dest.exists():
        raise _lay().LayoutError(f"{OWNERSHIP} zaten var; taslağı görmek için: nightshift layout ownership")
    text, why, rules = ownership_draft(project)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    made = [OWNERSHIP]
    rf = project / RULES_FILE
    if not rf.exists():
        rf.parent.mkdir(parents=True, exist_ok=True)
        rf.write_text(rules, encoding="utf-8")
        made.append(RULES_FILE)
    return made + [f"hassas (inceleme + onay): {', '.join(why) or 'yok: elle işaretle'}"]


def surface_home(cfg: Cfg, layer: str, name: str) -> Path:
    """HTTP kapısı çekirdeğin altında açılır. cli, events ve çekirdeğin kendisi interface/<ad> kalır."""
    if layer == "interface" and name in _lay().HTTP_DOORS:
        return cfg.src / "interface" / "http" / name
    return cfg.src / layer / name


def scaffold(project: Path, layer: str, name: str, kind: str, position: str, purpose: str | None = None,
             traits: tuple[str, ...] = ()) -> list[str]:
    cfg = _lay().load(project)
    spec = cfg.layers.get(layer)
    if spec is None:
        raise _lay().LayoutError(f"katman yok: {layer} (katmanlar: {', '.join(cfg.layers)})")
    pattern = r"[a-z][a-z0-9-]*" if cfg.ts else r"[a-z][a-z0-9_]*"
    if not re.fullmatch(pattern, name):
        raise _lay().LayoutError(f"ad geçersiz: {name!r} (kalıp {pattern})")
    bad = _lay().name_violations(cfg, f"{layer}/{name}{cfg.exts[0]}") + _lay().name_violations(cfg, f"{layer}/{name}/__init__{cfg.exts[0]}")
    if bad:
        raise _lay().LayoutError(f"'{name}' yasak ad: {bad[0][2]}")
    unplanned_text(cfg, layer, name)   # bildirim düzenlenemiyorsa hiçbir şey yazılmadan dur
    if cfg.mapped:  # dosyalar projenin kendi düzeninde açılır; burada yalnız envantere yazılır
        if traits:
            raise _lay().LayoutError("eşlemeli yerleşimde --traits yok: rol dosyalarını projenin düzeninde aç (docs/backend/infra.md \"İstemci şekli\")")
        if name in cfg.inventory.get(layer, []):
            raise _lay().LayoutError(f"zaten envanterde: {layer}/{name}")
        if not spec.get("inventory"):
            raise _lay().LayoutError(f"{layer} envanter taşımaz")
        register(cfg, layer, name, position if layer in (cfg.core.get("ordered") or []) else "last")
        unplan(cfg, layer, name)
        where = sorted({r.split()[0] for r in cfg.manifest.get("map") or [] if f"{layer}/{{name}}" in str(r)})
        return [f"{_lay().MANIFEST} (envanter: {layer}/{name}; yapısal değişiklik, insan onayı ister)",
                "eşlemeli yerleşim: dosyaları projenin düzeninde aç" + (f" ({', '.join(w.replace('{name}', name) for w in where)})" if where else "")]
    target = surface_home(cfg, layer, name)
    if target.exists():
        raise _lay().LayoutError(f"zaten var: {target.relative_to(project)}")
    files = templates(cfg, layer, kind, name, traits)
    if layer not in (cfg.core.get("ordered") or []):
        position = "last"  # sırasız katmanda ekleme sırası korunur
    changed = register(cfg, layer, name, position) if spec.get("inventory") else False
    unplan(cfg, layer, name)
    made = []
    for rel, body in files.items():
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if purpose:
            body = body.replace(PURPOSE, " ".join(purpose.split()).replace('"' * 3, "'" * 3))
        out.write_text(body, encoding="utf-8")
        made.append(out.relative_to(project).as_posix())
    ctx = cfg.src / "core" / "context.py"
    if kind == "telemetry" and not ctx.exists():   # kayıt filtresi bağlamı okur; eski projede core/context.py yok
        ctx.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_lay().STANDARDS / "backend" / "template" / "src" / "core" / "context.py", ctx)
        made.append(ctx.relative_to(project).as_posix())
    client = cfg.std == "backend" and _lay().is_client(layer, kind, name)
    retry = cfg.src / "core" / "retry.py"
    if client and not retry.exists():   # istemci Retry-After'ı core'dan okur; eski projede core/retry.py yok
        retry.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_lay().STANDARDS / "backend" / "template" / "src" / "core" / "retry.py", retry)
        made.append(retry.relative_to(project).as_posix())
    errs = cfg.src / "core" / "errors.py"
    if client and "class ProviderError" not in (errs.read_text(encoding="utf-8") if errs.exists() else ""):
        made.append("not: core/errors.py'de sağlayıcı hata ailesi (ProviderError) yok; standards/backend/template/src/core/errors.py'den ekle (docs/backend/core.md \"Sağlayıcı hata ailesi\")")
    if kind == "telemetry":
        made.append("sonra: bootstrap'ta süreç başında bir kez configure_logging() çağır; düzey ayardan gelecekse Settings'e "
                    "log_level ekle (docs/backend/core.md \"Kayıt\")")
    if not purpose and any(PURPOSE in b for b in files.values()):
        made.append(f"not: {layer}/{name}/__init__ amaç satırı yer tutucu; doldurulana kadar check D1 der (--purpose \"<tek cümle>\")")
    flows = project / _lay().FLOWS_DIR / name / f"{name}.yaml"
    if layer == "features" and not cfg.ts and not flows.parent.exists():  # akışlar arch/flows/<feature>/<kavram>.yaml'da
        flows.parent.mkdir(parents=True, exist_ok=True)
        flows.write_text(FLOWS_TEMPLATE, encoding="utf-8")
        made.append(flows.relative_to(project).as_posix())
    if changed:
        made.append(f"{_lay().MANIFEST} (envanter güncellendi: yapısal değişiklik, insan onayı ister)")
    return made


def init(project: Path, std: str, profile: str | None, root: str | None) -> list[str]:
    base = _lay().STANDARDS / std
    if not (base / "core.yaml").exists():
        raise _lay().LayoutError(f"standart yok: {std}")
    dest = project / _lay().MANIFEST
    if _lay().has_manifest(project):
        raise _lay().LayoutError(f"{_lay().MANIFEST} zaten var: proje zaten bağlı, init hiçbir şey yazmadı. "
                          "Haritayı denetlemek için: nightshift layout check; özellik tasarlamak için: /nightshift:shape")
    text = (base / "template" / "architecture.yaml").read_text(encoding="utf-8")
    want_root = root or re.search(r"(?m)^root:\s*(\S+)", text).group(1)
    code = _lay().existing_code(project / want_root)
    where = f"{want_root} altında"
    if not code:   # kök başka yerde verilmemiş olabilir: projede kaynak kodu varsa (monorepo: backend/src/app) yine dur
        code = _lay().existing_code(project, exts=(".py",) if std == "backend" else (".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte"))
        where = "projede"
    if code:
        raise _lay().LayoutError(
            f"{where} kod var ({', '.join(code[:3])}{' …' if len(code) > 3 else ''}): init yalnız boş proje içindir "
            "(çalışsaydı kodun yanına ikinci bir şablon açardı); hiçbir şey yazılmadı. Kodu olan proje keşifle bağlanır: /nightshift:discover")
    profiles = sorted(p.stem for p in (base / "profiles").glob("*.yaml")) if (base / "profiles").is_dir() else []
    if profiles and not profile:
        raise _lay().LayoutError(f"profil seçilmeli: --profile {' | '.join(profiles)} (veri katmanı; sonradan değiştirmek pahalıdır)")
    if profile and profiles and profile not in profiles:
        raise _lay().LayoutError(f"bilinmeyen profil: {profile} ({', '.join(profiles)})")
    if profile:
        text = re.sub(r"(?m)^profile:\s*\S+", f"profile: {profile}", text)
        need = (_lay().read_yaml(base / "profiles" / f"{profile}.yaml").get("require_inventory") or {}) if profiles else {}
        for layer, names in need.items():   # profilin istediği paket envantere girer (sql: infra/database, nosql: infra/store)
            keep = ["telemetry"] if layer == "infra" else []   # süreç kurulumu her projede kalır (issue #14)
            text = re.sub(rf"(?m)^(  {layer}:\s*)\[[^\]]*\]", lambda m: m.group(1) + "[" + ", ".join(keep + list(names)) + "]", text)
    if root:
        text = re.sub(r"(?m)^root:\s*\S+", f"root: {root}", text)
    if std == "backend":
        text = text.replace('run: "python -m pytest -q {ids}"', f'run: "{test_command(project, root)}"')
        app_dir = _lay().app_folder(root)
        if app_dir:   # monorepo: backend/src/app -> testler backend/tests; services/api/src/app -> services/api/tests
            text = re.sub(r"(?m)^(tests:\n  root:)\s*\S+", rf"\1 {app_dir}/tests", text)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    made = [_lay().MANIFEST]
    src_root = project / (root or _lay().read_yaml(dest)["root"])
    runtime = base / "template" / "src"
    if runtime.is_dir():
        for f in sorted(p for p in runtime.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo")):
            out = src_root / f.relative_to(runtime)
            if not out.exists():
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, out)
                made.append(out.relative_to(project).as_posix())
    cfg = _lay().load(project)
    if std == "backend":  # envanterin varsayılan paketleri de açılır; check boş projede temiz başlar
        defaults = {("infra", "store"): "store", ("infra", "database"): "database" if str(cfg.manifest.get("profile") or "") == "sql" else None,
                    ("infra", "telemetry"): "telemetry"}
        for layer, names in cfg.inventory.items():
            for name in names:
                target = surface_home(cfg, layer, name)
                if target.exists():
                    continue
                kinds = {k for (la, k) in TEMPLATE_KINDS.get(cfg.std, ()) if la == layer}
                kind = defaults.get((layer, name)) if (layer, name) in defaults else None
                if kind is None and (layer, name) in defaults or not kinds:
                    continue
                for rel, body in templates(cfg, layer, kind, name).items():
                    out = target / rel
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_text(body, encoding="utf-8")
                    made.append(out.relative_to(project).as_posix())
        tests = project / str((cfg.manifest.get("tests") or {}).get("root") or "tests")
        if not tests.exists():
            tests.mkdir(parents=True)
            (tests / "__init__.py").write_text("", encoding="utf-8")
            src_parent = os.path.relpath(cfg.src.parent, tests.parent)   # tests/ yanındaki klasöre göre (monorepo: src)
            (tests / "conftest.py").write_text(
                f"import sys\nfrom pathlib import Path\n\nsys.path.insert(0, str(Path(__file__).resolve().parent.parent / {Path(src_parent).as_posix()!r}))\n",
                encoding="utf-8")
            tr = tests.relative_to(project).as_posix()
            made.append(f"{tr}/conftest.py (testler kaynak ağacının aynası: {tr}/<grup>/<katman>/<paket>/)")
        rls_test = tests / "integration/infra/database/test_rls.py"
        if (cfg.src / "infra/database/rls.py").exists() and not rls_test.exists():   # sql profili: RLS ön koşulları uygulama rolüyle
            for d in (tests / "integration", tests / "integration/infra", rls_test.parent):   # T1: ayna klasörleri paket
                d.mkdir(parents=True, exist_ok=True)
                (d / "__init__.py").touch()
            rls_test.write_text((_lay().STANDARDS / "backend/profiles/sql/test_rls.py").read_text(encoding="utf-8")
                                .replace("__PKG__", cfg.src.name), encoding="utf-8")
            made.append(rls_test.relative_to(project).as_posix() + " (uygulama rolüyle RLS ön koşulları; adresi ortam kapısı verir)")
        routes_src = _lay().STANDARDS / "backend" / "template" / "tests" / "test_routes.py"
        routes_dest = tests / "test_routes.py"
        if routes_src.is_file() and not routes_dest.exists():
            routes_dest.write_text(routes_src.read_text(encoding="utf-8"), encoding="utf-8")
            made.append(routes_dest.relative_to(project).as_posix())
        ini = _lay().app_home(cfg) / "alembic.ini"
        if str(cfg.manifest.get("profile") or "") == "sql" and not ini.exists():   # göçler src ve tests ile aynı seviyede
            ini.write_text(_lay().alembic_ini_text(cfg, ini.parent), encoding="utf-8")
            here = ini.parent.relative_to(project.resolve()).as_posix()
            made.append(f"{ini.relative_to(project.resolve()).as_posix()} (göç kökü {'' if here == '.' else here + '/'}migrations/, src ve tests ile aynı seviye; "
                        "klasörü ilk veri görevi `alembic init migrations` ile açar, bu dosya korunur)")
        made += _lay().arch_skeleton(project, cfg)
        for layer, names in cfg.inventory.items():
            for name in names:
                if not surface_home(cfg, layer, name).exists():
                    made.append(f"not: {layer}/{name} envanterde, klasörü yok (şablonu yok; ilk veri görevi açar, o zamana dek check uyarır)")
    if std == "backend":
        home = project / (_lay().app_folder(root) or ".")
        if not any((home / f).exists() for f in ("pyproject.toml", "requirements.txt", "setup.cfg")):
            made.append(f"not: bağımlılık dosyası yok ({(Path(_lay().app_folder(root) or '.') / 'pyproject.toml').as_posix()}): onaylanan yığını ve test "
                        "aracını (pytest) yaz, kurulumu kullanıcı onayıyla yap, tests.run'ı o araçla düzelt; yoksa hiçbir görevin testi koşmaz")
        if not (project / ".gitignore").exists():
            made.append("not: .gitignore yok (sanal ortam, önbellek ve .env dışarıda kalmalı)")
    else:
        home = project / (_lay().app_folder(root) or ".")
        missing = [f for f in ("package.json", "tsconfig.json") if not (home / f).exists()]
        if missing:
            made.append(f"not: {', '.join(missing)} yok: onaylanan yığını (React, test aracı vitest, tip denetimi tsc), "
                        "lint ve test betiklerini yaz; kurulum kullanıcı onayıyla; sahiplik dosyasının lint/test komutları bunlara bağlanır")
        if not (project / ".gitignore").exists():
            made.append("not: .gitignore yok (node_modules, dist ve .env dışarıda kalmalı)")
    made.append("sonra: nightshift layout check; özellikleri tasarlamak için /nightshift:shape")
    return made


TEMPLATE_KINDS = {"backend": [("features", "flat"), ("features", "engine"), ("lib", "engine"), ("lib", "pure"),
                              ("infra", "client"), ("infra", "store"), ("infra", "database"), ("infra", "telemetry"),
                              ("interface", "surface")]}
