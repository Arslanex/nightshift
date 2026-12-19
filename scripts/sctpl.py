"""İskelet şablonları.
layout.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


LAYOUT = None


def bind(mod) -> None:
    """layout.py kendi modülünü bağlar."""
    global LAYOUT
    LAYOUT = mod


def _lay():
    if LAYOUT is None:
        raise RuntimeError("bind(layout) çağrılmadı")
    return LAYOUT


def templates(cfg: Cfg, layer: str, kind: str, name: str, traits: tuple[str, ...] = ()) -> dict[str, str]:
    N, C = name, _lay().camel(name)
    optional = [f[:-3] for f in _lay().client_roles(cfg) if f not in ("__init__.py", "client.py")]
    if traits and not _lay().is_client(layer, kind, name):
        raise _lay().LayoutError("--traits yalnız infra istemci paketinde" + (" (veri adı: --kind client ver)" if layer == "infra" and kind is None else ""))
    if set(traits) - set(optional):
        raise _lay().LayoutError(f"bilinmeyen özellik: {', '.join(sorted(set(traits) - set(optional)))} (olanlar: {', '.join(optional)})")
    if cfg.std == "backend" and layer == "infra" and kind == "telemetry":   # kayıt yapılandırması (issue #14)
        base = _lay().STANDARDS / "backend" / "kinds" / "telemetry"
        return {f.name: f.read_text(encoding="utf-8") for f in sorted(base.glob("*.py"))}
    if cfg.std == "backend" and layer == "lib" and kind in ("credentials", "passwords"):
        base = _lay().STANDARDS / "backend" / "kinds" / kind
        return {f.name: f.read_text(encoding="utf-8") for f in sorted(base.glob("*.py")) if f.name != "test_hashing.py"}
    if cfg.std == "backend" and layer == "features" and (kind == "identity" or name == "identity"):
        base = _lay().STANDARDS / "backend" / "kinds" / "identity"
        sql = str(cfg.manifest.get("profile") or "") == "sql"
        files = {n: (base / n).read_text(encoding="utf-8") for n in ("__init__.py", "errors.py", "schema.py")}
        files["service.py"] = (base / ("service_sql.py" if sql else "service_nosql.py")).read_text(encoding="utf-8")
        return files
    if cfg.std == "backend" and layer == "lib" and name in ("credentials", "passwords") and kind in (None, name, "pure"):
        base = _lay().STANDARDS / "backend" / "kinds" / name
        return {f.name: f.read_text(encoding="utf-8") for f in sorted(base.glob("*.py")) if f.name != "test_hashing.py"}
    if cfg.std == "backend" and layer == "interface":  # yüzey adları kapalı; şablon standards/backend/surfaces/<ad>/
        base = _lay().STANDARDS / "backend" / "surfaces" / name
        if not base.is_dir():
            raise _lay().LayoutError(f"yüzey yok: {name} (olanlar: {', '.join(sorted(d.name for d in base.parent.iterdir() if d.is_dir()))})")
        return {f.relative_to(base).as_posix(): f.read_text(encoding="utf-8")
                for f in sorted(base.rglob("*.py")) if "__pycache__" not in f.parts}
    if cfg.std == "backend":
        table = {
            ("features", "flat"): {
                "__init__.py": f'"""{_lay().PURPOSE}"""\n\nfrom .service import {C}Service\n\n__all__ = ["{C}Service"]\n',
                "errors.py": f"from enum import Enum\n\n\nclass {C}ErrorCode(str, Enum):\n    not_found = \"{N}_not_found\"\n",
                "schema.py": f"from app.core.schema import FeatureIn, FeatureOut\n\n\nclass {C}In(FeatureIn):\n    pass\n\n\nclass {C}Out(FeatureOut):\n    id: str\n",
                "service.py": f"class {C}Service:\n    \"\"\"Açık metot *In alır, *Out döner. Akış tek metotta: yükle, karar ver, modeli kur, depoya ver, Out dön.\"\"\"\n",
            },
            ("features", "engine"): {
                "__init__.py": f'"""{_lay().PURPOSE}"""\n\n__all__: list[str] = []\n',
                "errors.py": f"from enum import Enum\n\n\nclass {C}ErrorCode(str, Enum):\n    unavailable = \"{N}_unavailable\"\n",
                "wiring.py": f"from dataclasses import dataclass\n\n\n@dataclass(frozen=True)\nclass {C}Deps:\n    \"\"\"Süreç ömürlü istemciler (bootstrap kurar).\"\"\"\n",
                "adapters.py": "# Motor portlarının gerçek uygulamaları\n",
                f"{N}/__init__.py": "",
                f"{N}/service.py": f"class {C}Service:\n    \"\"\"kilit, UoW-1 yükle, motor, UoW-2 kaydet: akış bu metotta görünür.\"\"\"\n",
                f"{N}/schema.py": "from app.core.schema import FeatureIn, FeatureOut\n",
            },
            ("lib", "engine"): {
                "__init__.py": (
                    f'"""{_lay().PURPOSE}"""\n\nfrom .config import {C}Config\nfrom .engine import {C}Engine\n'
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
                "__init__.py": f'"""{_lay().PURPOSE} (saf kurallar, I/O yok)"""\n\n# Konu başına bir modül (refunds.py, windows.py…); ortak tipler types.py. Port, alt paket, saat, rastgelelik yok.\n__all__: list[str] = []\n',
                "types.py": "from pydantic import BaseModel\n",
            },
            ("infra", "client"): {   # şekil core.yaml client_shape; --traits rol dosyalarını açar (issue #13)
                "__init__.py": f'"""{_lay().PURPOSE}"""\n\nfrom .client import {C}Client\n\n__all__ = ["{C}Client"]\n',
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
                "__init__.py": '"""İlişkisel veritabanı: bağlantı, işlem sınırı, tablo tabanı, modeller, depolar, kuyruk ve outbox."""\n\nfrom .engine import make_engine, make_session_factory\nfrom .publisher import OutboxPublisher\nfrom .queue import JobQueue\nfrom .rls import rls_problems\nfrom .uow import UnitOfWork\n\n__all__ = ["JobQueue", "OutboxPublisher", "UnitOfWork", "make_engine", "make_session_factory", "rls_problems"]\n',
                "rls.py": _lay().RLS_TEMPLATE,
                "engine.py": ("from sqlalchemy import Engine, create_engine\nfrom sqlalchemy.orm import sessionmaker\n"
                              "from sqlalchemy.pool import StaticPool\n\n\n"
                              "def make_engine(url: str, **options) -> Engine:\n"
                              "    \"\"\"\n    Veritabanı bağlantısı (URL ortamdan gelir); iş kuralı yok.\n"
                              "    hide_parameters: SQL parametreleri (e-posta gibi kişisel veri) hata metnine ve kayda yazılmaz.\n"
                              "    pool_pre_ping: kopmuş bağlantı havuzdan verilmeden önce yenilenir.\n"
                              "    sqlite:// bellek içidir: StaticPool tek bağlantıyı paylaşır, yoksa her iş parçacığı boş veritabanı görür.\n"
                              "    Sürücüye özgü bağlantı zaman aşımı options ile verilir (psycopg: connect_args={\"connect_timeout\": 5}).\n    \"\"\"\n"
                              "    if url in (\"sqlite://\", \"sqlite:///:memory:\"):\n"
                              "        options.setdefault(\"connect_args\", {\"check_same_thread\": False})\n"
                              "        options.setdefault(\"poolclass\", StaticPool)\n"
                              "    return create_engine(url, hide_parameters=True, pool_pre_ping=True, **options)\n\n\n"
                              "def make_session_factory(engine: Engine):\n"
                              "    \"\"\"Oturum fabrikası: UnitOfWork her işlemde yeni oturum açar.\"\"\"\n"
                              "    return sessionmaker(engine, expire_on_commit=False)\n"),
                "uow.py": ("from collections.abc import Callable\n\nfrom sqlalchemy import event, text\n\n"
                           "from .repos.event_actions import EventActionsRepo\nfrom .repos.jobs import JobsRepo\n"
                           "from .repos.outbox import OutboxRepo\nfrom .repos.processed import ProcessedRepo\n"
                           "from .repos.sessions import SessionsRepo\nfrom .repos.users import UsersRepo\n\n\nclass UnitOfWork:\n"
                           "    \"\"\"\n    Tek işlem sınırı: depolar aynı oturumu paylaşır, commit burada. Depo commit etmez.\n"
                           "    Her depo alanı tipiyle kurulur (self.users: UsersRepo = UsersRepo(self.session)); akış analizi\n"
                           "    `with UnitOfWork(...) as uow: uow.users.find(...)` çağrısını bu tiplerden çözer. Tipsiz alan akışta görünmez.\n"
                           "    Kiracı her transaction başında set_config(..., true) ile kurulur: transaction bitince düşer, havuzdaki\n"
                           "    bağlantıyla sonraki isteğe sızmaz (oturum düzeyi SET sızar; nightshift layout check C1 yasaklar).\n"
                           "    publisher=True yayımcı/worker bayrağını kurar: outbox ve jobs satırları kiracılar arası görünür.\n"
                           "    read_only=True okuma isteğinde SET TRANSACTION READ ONLY açar.\n"
                           "    after_commit, commit başarılı olunca koşacak işi sıraya alır (kuyruk, önbellek). Rollback'te koşmaz.\n"
                           "    Yavaş dış çağrı bu sınıfın içinde yapılmaz.\n    \"\"\"\n\n"
                           "    def __init__(self, session_factory, tenant_id: str | None = None, *, read_only: bool = False,\n"
                           "                 publisher: bool = False) -> None:\n"
                           "        self._factory = session_factory\n        self._tenant = tenant_id\n"
                           "        self._read_only = read_only\n        self._publisher = publisher\n"
                           "        self._after: list[Callable[[], None]] = []\n\n"
                           "    def __enter__(self) -> \"UnitOfWork\":\n        self.session = self._factory()\n"
                           "        event.listen(self.session, \"after_begin\", self._scope)\n"
                           "        self.users: UsersRepo = UsersRepo(self.session)\n"
                           "        self.sessions: SessionsRepo = SessionsRepo(self.session)\n"
                           "        self.jobs: JobsRepo = JobsRepo(self.session)\n"
                           "        self.outbox: OutboxRepo = OutboxRepo(self.session)\n"
                           "        self.processed: ProcessedRepo = ProcessedRepo(self.session)\n"
                           "        self.event_actions: EventActionsRepo = EventActionsRepo(self.session)\n"
                           "        return self\n\n"
                           "    def _scope(self, session, transaction, connection) -> None:\n"
                           "        if connection.dialect.name != \"postgresql\":\n"
                           "            return\n"
                           "        if self._read_only:\n"
                           "            connection.execute(text(\"SET TRANSACTION READ ONLY\"))\n"
                           "        connection.execute(text(\"select set_config('app.tenant_id', :t, true)\"), {\"t\": self._tenant or \"\"})\n"
                           "        connection.execute(text(\"select set_config('app.publisher', :p, true)\"),\n"
                           "                           {\"p\": \"on\" if self._publisher else \"\"})\n\n"
                           "    def after_commit(self, fn: Callable[[], None]) -> None:\n        self._after.append(fn)\n\n"
                           "    def __exit__(self, *exc) -> None:\n        if exc[0] is not None:\n            self.session.rollback()\n"
                           "        self._after.clear()\n        self.session.close()\n\n"
                           "    def commit(self) -> None:\n        self.session.commit()\n"
                           "        pending, self._after = self._after, []\n        for fn in pending:\n            fn()\n"),
                "base.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "base.py").read_text(encoding="utf-8"),
                "queue.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "queue.py").read_text(encoding="utf-8"),
                "publisher.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "publisher.py").read_text(encoding="utf-8"),
                "models/__init__.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "models" / "__init__.py").read_text(encoding="utf-8"),
                "models/users.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "models" / "users.py").read_text(encoding="utf-8"),
                "models/sessions.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "models" / "sessions.py").read_text(encoding="utf-8"),
                "models/jobs.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "models" / "jobs.py").read_text(encoding="utf-8"),
                "models/outbox.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "models" / "outbox.py").read_text(encoding="utf-8"),
                "models/processed_events.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "models" / "processed_events.py").read_text(encoding="utf-8"),
                "models/event_actions.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "models" / "event_actions.py").read_text(encoding="utf-8"),
                "repos/__init__.py": ("\"\"\"\nDepo sayfası tek biçimdedir. Ofset yok.\n"
                                       "Sıra bir anahtar ve kimliktir. Sorgu limit+1 satır okur. Fazla satır sonraki imleci taşır.\n"
                                       "Sayfa tipi core.pagination içindedir. Depo PageRequest alır, Page döner. Sorgu bu pakette kalır.\n\"\"\"\n"),
                "repos/users.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "repos" / "users.py").read_text(encoding="utf-8"),
                "repos/sessions.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "repos" / "sessions.py").read_text(encoding="utf-8"),
                "repos/jobs.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "repos" / "jobs.py").read_text(encoding="utf-8"),
                "repos/outbox.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "repos" / "outbox.py").read_text(encoding="utf-8"),
                "repos/processed.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "repos" / "processed.py").read_text(encoding="utf-8"),
                "repos/event_actions.py": (_lay().STANDARDS / "backend" / "profiles" / "sql" / "repos" / "event_actions.py").read_text(encoding="utf-8"),
            },
            ("infra", "store"): {
                "__init__.py": ('"""Tek belge deposu: bağlantı, indeks kaydı, kiracı tabanı, outbox ve kira."""\n\n'
                                "from .client import StoreClient\nfrom .leases import JobLease\nfrom .outbox import OutboxStore\n"
                                "from .repos.sessions import SessionsRepo\nfrom .repos.users import UsersRepo\n"
                                "from .tenant import TenantRepo\n\n"
                                '__all__ = ["JobLease", "OutboxStore", "SessionsRepo", "StoreClient", "TenantRepo", "UsersRepo"]\n'),
                "client.py": (_lay().STANDARDS / "backend" / "profiles" / "nosql" / "client.py").read_text(encoding="utf-8"),
                "indexes.py": "# Bütün indeksler burada tek kayıttır (göç yerine)\nINDEXES: dict[str, list[dict]] = {\"users\": [{\"keys\": [\"email\"], \"unique\": True}]}\n",
                "tenant.py": (_lay().STANDARDS / "backend" / "profiles" / "nosql" / "tenant.py").read_text(encoding="utf-8"),
                "outbox.py": (_lay().STANDARDS / "backend" / "profiles" / "nosql" / "outbox.py").read_text(encoding="utf-8"),
                "leases.py": (_lay().STANDARDS / "backend" / "profiles" / "nosql" / "leases.py").read_text(encoding="utf-8"),
                "collections/__init__.py": ('"""Belge şemaları: koleksiyon başına bir dosya (dosya adı koleksiyon adıdır), tek belge sınıfı."""\n\n'
                                            "class Ref:\n    \"\"\"Başvuru işareti (çalışma anında etkisiz): "
                                            "student_id: Annotated[str, Ref(\"students\")]. Silinince davranışı uygulama kuralıdır.\"\"\"\n\n"
                                            "    def __init__(self, collection: str) -> None:\n        self.collection = collection\n\n\n"
                                            "__all__ = [\"Ref\"]\n"),
                "collections/users.py": (_lay().STANDARDS / "backend" / "kinds" / "identity" / "nosql" / "collections" / "users.py").read_text(encoding="utf-8"),
                "collections/sessions.py": (_lay().STANDARDS / "backend" / "kinds" / "identity" / "nosql" / "collections" / "sessions.py").read_text(encoding="utf-8"),
                "repos/__init__.py": '"""Belge depoları: koleksiyon başına bir dosya."""\n',
                "repos/users.py": (_lay().STANDARDS / "backend" / "kinds" / "identity" / "nosql" / "repos" / "users.py").read_text(encoding="utf-8"),
                "repos/sessions.py": (_lay().STANDARDS / "backend" / "kinds" / "identity" / "nosql" / "repos" / "sessions.py").read_text(encoding="utf-8"),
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
        if kind is None and name in _lay().DATA_PKGS:
            kind = "database" if sql else "store"   # veri paketi adı: profilin veri iskeleti
        if kind is None:
            kind = "client"
    kind = kind or next(iter(kinds))
    if kind not in kinds:
        raise _lay().LayoutError(f"{layer} için tür geçersiz: {kind} (olanlar: {', '.join(kinds)})")
    return kinds[kind]
