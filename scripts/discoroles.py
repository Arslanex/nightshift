"""S3: kanıtlı rol.
discover.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """discover.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _dc():
    if HOST is None:
        raise RuntimeError("bind(discover) çağrılmadı")
    return HOST


# ── S3 rol ───────────────────────────────────────────────────────────────────────────────────────
DATA_BASES = r"(BaseModel|TypedDict|NamedTuple|Enum|StrEnum|IntEnum|Schema|Struct)$"


def data_classes(recs: list[dict]) -> set[str]:
    """Veri sınıfı adları (projede türetilmiş tabanlar dahil: class FeatureIn(BaseModel) -> class LoginIn(FeatureIn))."""
    out: set[str] = set()
    changed = True
    while changed:
        changed = False
        for r in recs:
            for c in r.get("classes") or []:
                if c["name"] in out:
                    continue
                plain = any("dataclass" in d for d in c["decorators"]) and not [m for m in c["methods"] if not m["name"].startswith("_")]
                if plain or any(re.search(DATA_BASES, b) or b.rsplit(".", 1)[-1] in out for b in c["bases"]):
                    out.add(c["name"])
                    changed = True
    return out


def role_of(r: dict, rel: str, graph: dict, roles_so_far: dict, data: set[str] = frozenset()) -> tuple[str, str]:
    """İlk eşleşen kural; kanıtıyla."""
    if r["area"] == "test":
        return "test", "test kökünde"
    if r.get("error"):
        return "other", r["error"]
    parts = rel.split("/")
    stem = parts[-1][:-3]
    classes = r.get("classes") or []
    funcs = r.get("funcs") or []
    if r["init"] and not classes and not funcs:
        return "facade", f"yalnız import/__all__ ({len(r.get('all') or [])} ad)"
    if r.get("routes"):
        return "entry-http", f"{len(r['routes'])} uç dekoratörü"
    if r.get("routers") and not classes:
        return "entry-http", "yönlendirici tanımı"
    if "commands" in parts or (r.get("cli") and funcs and stem not in ("config", "settings")):
        return "entry-cli", "komut klasörü" if "commands" in parts else "typer/click/argparse"
    if stem in ("kinds", "schedule", "schedules", "tasks", "jobs", "loop") or any(c["name"].endswith("Runner") for c in classes) \
            or stem == "runner":
        return "entry-job", "iş/zamanlama adı" if stem != "runner" else "runner"
    if r.get("tables"):
        return "model", f"tablo: {', '.join(t for t, _ in r['tables'][:4])}"
    if any(re.search(r"(BaseSettings|Settings)$", b) for c in classes for b in c["bases"]) or stem in ("config", "settings"):
        return "config", "ayar sınıfı" if classes else "ayar dosyası"
    if "middleware" in parts or any("Middleware" in b for c in classes for b in c["bases"]):
        return "middleware", "ara katman"
    if stem in ("bootstrap", "main", "app", "container", "wiring", "lifespan", "server", "manage", "deps") or "deps" in parts:
        return "wiring", f"bağlama adı: {stem}"
    if stem in ("service", "services") or any(c["name"].endswith("Service") for c in classes):
        named = next((c["name"] for c in classes if c["name"].endswith("Service")), stem)
        return "service", f"servis adı: {named}"
    if any(re.search(r"(Repo|Repository|Store|Dao|Queries)$", c["name"]) for c in classes) or "repos" in parts or "repositories" in parts:
        return "repo", "depo adı/klasörü"
    if r.get("db") and classes and not any(c["name"].endswith("Service") for c in classes):
        return "repo", f"veritabanı import'u: {', '.join(r['db'])}"
    if r.get("sdk") and set(r["sdk"]) - {"jwt", "argon2", "defusedxml", "prometheus_client", "tiktoken"}:
        return "client", f"dış SDK: {', '.join(r['sdk'])}"
    errs = [c for c in classes if any(re.search(r"(Error|Exception)$", b) for b in c["bases"]) or re.search(r"(ErrorCode|Error)$", c["name"])]
    if classes and len(errs) == len(classes) or (stem in ("errors", "exceptions") and (errs or r.get("codes"))):
        return "errors", f"{len(errs)} hata sınıfı/kodu"
    datas = [c for c in classes if c["name"] in data]
    if datas and (len(datas) >= 0.7 * len(classes) and len(funcs) <= len(datas) or stem in ("schema", "schemas", "dto", "types")):
        return "schema", f"{len(datas)}/{len(classes)} veri sınıfı"
    svc = [c for c in classes if c["name"].endswith("Service") or [m for m in c["methods"] if not m["name"].startswith("_") and m["calls"]]]
    if svc:
        return "service", f"servis sınıfı: {svc[0]['name']}"
    targets = graph["edges"].get(r["path"], {})
    io_targets = [t for t in targets if roles_so_far.get(t) in ("repo", "client", "model")]
    if io_targets:
        return "service", f"veri/istemci kullanıyor: {io_targets[0].rsplit('/', 1)[-1]}"
    if r.get("sdk") or r.get("db") or r.get("env"):
        return "other", "I/O var ama sınıflanamadı"
    if classes or funcs:
        return "logic", "I/O yok (SDK, veritabanı, ortam yok)"
    return "other", "tanım yok"


def stage_roles(project: Path) -> dict:
    recs = _dc().load(project, "files.jsonl")
    graph = _dc().load(project, "graph.json")
    src = _dc().load(project, "inventory.json")["root"]["source"]
    roles: dict[str, str] = {}
    data = data_classes(recs)
    for _ in range(2):  # ikinci tur: servis kuralı ilk turun depo/istemci etiketlerini görür
        for r in recs:
            rel = r["path"][len(src) + 1:] if r["path"].startswith(src + "/") else r["path"]
            role, why = role_of(r, rel, graph, roles, data)
            r["role"], r["why"] = role, why
            roles[r["path"]] = role
    _dc().save(project, "files.jsonl", recs)
    return dict(Counter(roles.values()).most_common())

