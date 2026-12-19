"""Proje kökü, git, kilit ve kapsam.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import fcntl
import json
import os
import re
import shlex
import subprocess
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """bin/nightshift kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _ns():
    if HOST is None:
        raise RuntimeError("bind(nightshift) çağrılmadı")
    return HOST


# ── Proje, git, dosyalar ─────────────────────────────────────────────────────────────────────
def git(args: list[str], cwd: Path | str, check: bool = False) -> tuple[int, str]:
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise _ns().Refuse(f"git {' '.join(args)} başarısız: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc.returncode, proc.stdout.strip()


def link_dependencies(root: Path, wt: Path) -> list[str]:
    """Kurulu JavaScript bağımlılıkları (node_modules) git'e girmez: yeni worktree'de lint ve test kapısı koşamaz.
    Ana kopyada kuruluysa worktree'ye sembolik bağ olarak verilir (kökte ve bir alt klasörde, package.json yanında)."""
    out = []
    for pkg in [wt / "package.json", *sorted(wt.glob("*/package.json"))]:
        rel = pkg.parent.relative_to(wt)
        src, dst = root / rel / "node_modules", wt / rel / "node_modules"
        if not (pkg.is_file() and src.is_dir()) or dst.exists() or dst.is_symlink():
            continue
        name = (rel / "node_modules").as_posix()
        if git(["check-ignore", "-q", name], wt)[0] != 0:   # bağ dosya sayılır: "node_modules/" kuralı onu dışlamaz
            if git(["check-ignore", "-q", name + "/x"], wt)[0] != 0:
                continue   # proje node_modules'u dışlamıyor: bağ commit'e girebilir, bağlama
            _, common = git(["rev-parse", "--git-common-dir"], wt)
            exclude = (wt / common / "info" / "exclude") if not os.path.isabs(common) else Path(common) / "info" / "exclude"
            exclude.parent.mkdir(parents=True, exist_ok=True)
            if f"/{name}" not in (exclude.read_text(encoding="utf-8").splitlines() if exclude.exists() else []):
                with open(exclude, "a", encoding="utf-8") as fh:
                    fh.write(f"# nightshift: worktree'ye bağlanan bağımlılık klasörü (yerel, paylaşılmaz)\n/{name}\n")
        try:
            dst.symlink_to(src, target_is_directory=True)
            out.append(name)
        except OSError:
            pass
    return out


def job_root(path: Path) -> Path | None:
    """`<repo>-wt/W-xxxx` biçimli iş worktree'sinin ait olduğu proje kökü (`<repo>`), yoksa None."""
    for parent in [path, *path.parents]:
        if _ns().ID.match(parent.name) and parent.parent.name.endswith("-wt"):
            root = parent.parent.parent / parent.parent.name[: -len("-wt")]
            return root if root.exists() else None
    return None


def find_root() -> Path:
    """Proje kökü: CLAUDE_PROJECT_DIR ya da cwd'nin git kökü; iş worktree'sindeyse onu açan proje."""
    start = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()
    rc, top = git(["rev-parse", "--show-toplevel"], start)
    if rc != 0:
        raise _ns().Refuse(f"git deposu bulunamadı: {start}")
    return job_root(Path(top).resolve()) or Path(top).resolve()


APP_TEST = "app"   # ownership.yaml `test: app`: kapı test komutu architecture.yaml tests.run'dan gelir


def read_manifest(root: Path) -> dict | None:
    """arch/architecture.yaml (ya da eski kök konumu); yoksa ya da okunamıyorsa None."""
    path = next((p for p in (root / "arch" / "architecture.yaml", root / "architecture.yaml") if p.is_file()), None)
    try:
        man = _ns().parse_yaml(path.read_text(encoding="utf-8")) if path else None
    except ValueError:
        return None
    return man if isinstance(man, dict) else None


def tests_root(man: dict) -> str:
    """Test kökü (depo kökünden göreli): tests.root; yoksa frontend'de kaynak kökü (testler widget klasöründe), backend'de tests."""
    tests = man.get("tests") if isinstance(man.get("tests"), dict) else {}
    root = tests.get("root") or (man.get("root") if man.get("standard") == "frontend" else None) or "tests"
    return Path(str(root)).as_posix()


def gate_line(run: str, target: str) -> str:
    """tests.run'dan koşulacak satır: {ids} hedef olur; {report} yalnız verify --run'ındır, rapor seçenekleri düşer."""
    line = str(run).replace("{ids}", target)
    # rapor sözcükleri metin üstünde silinir (kabuk metnine, tırnağa, yönlendirmeye dokunulmaz): {report} taşıyan sözcük ve
    # ayrı yazılmışsa önündeki bayrak (--junitxml {report}), --reporter ve değeri
    if "{report}" not in line:
        return line   # olduğu gibi
    line = re.sub(r"\s+--reporter(?:=\S+|\s+(?!-)[^\s|&;]+)", "", line)
    line = re.sub(r"\s+--?[\w-]+\s+(?=[^\s-])[^\s|&;]*\{report\}[^\s|&;]*", "", line)   # ayrı yazılmış değer: bayrağıyla birlikte
    line = re.sub(r"\s+[^\s|&;]*\{report\}[^\s|&;]*", "", line)   # tek sözcük (--junitxml={report})
    return line


def require_test(areas: dict, names) -> None:
    """`test: app` yazılı alanda tests.run çözülemiyorsa iş açılmaz ve yeniden kapsanmaz (test kapısı sessizce düşmesin)."""
    bad = [n for n in dict.fromkeys(names) if isinstance(areas.get(n), dict) and areas[n].get("test_missing")]
    if bad:
        raise _ns().Refuse(f"alan {', '.join(bad)}: test: app yazılı ama architecture.yaml tests.run yok ya da dosya okunamıyor; "
                     "tests.run'ı yaz ya da alanın test komutunu elle yaz (test kapısı koşulamaz)", 2)


def in_app(prefix: str, command: str) -> str:
    """
    Uygulama bildiriminin komutu uygulama klasöründen koşar (issue #5): `(cd backend && komut)`; kökte ('' ya da '.')
    olduğu gibi. Çok satırlı ya da # yorumlu komut satır sonlarıyla sarılır (kapanan parantez yoruma girmesin, cd
    başarısızsa sonraki satırlar kökte koşmasın).
    """
    folder = prefix.strip("/")
    if folder in ("", "."):
        return command
    if "\n" in command or "#" in command:
        return f"(cd {shlex.quote(folder)} || exit 1\n{command}\n)"
    return f"(cd {shlex.quote(folder)} && {command})"


def app_of(entry) -> str | None:
    """Ownership `test:` girdisi uygulama komutuysa uygulama klasörü ('' = planlama uygulaması), değilse None: `app`, `app:<klasör>`."""
    text = str(entry)
    return text.partition(":")[2] if text == APP_TEST or text.startswith(APP_TEST + ":") else None


def app_test_command(root: Path, which: str | None = None) -> str | None:
    """
    Kapının test komutu (tests.run, test kökünün tamamı için); tests.run yoksa ya da bildirim okunamıyorsa None.
    `which` bir uygulama klasörüdür (`test: app:frontend`); verilmezse planlama uygulaması (`plan_root`: `plan: true` seçimi,
    yoksa tek kaynak haritalı uygulama, yoksa kök). Uygulamada komut uygulama klasöründen koşar (in_app).
    """
    base = (root / which).resolve() if which else _ns().layout_module().plan_root(root)
    man = read_manifest(base) if base == root or root in base.parents else None
    run = (man.get("tests") or {}).get("run") if man and isinstance(man.get("tests"), dict) else None
    if not run:
        return None
    return in_app(base.relative_to(root).as_posix(), gate_line(run, tests_root(man)))


class Project:
    def __init__(self, root: Path):
        self.root = root
        self.work = root / ".claude" / "work"
        self.locks = self.work / "locks"
        self.events = self.work / "events.jsonl"
        self.ownership_path = root / ".claude" / "ownership.yaml"

    def ownership(self) -> dict:
        """Sahiplik dosyası; alanın `test: app` değeri architecture.yaml tests.run'dan çözülür (test komutunun tek yeri)."""
        if not self.ownership_path.exists():
            return {}
        own = _ns().parse_yaml(self.ownership_path.read_text(encoding="utf-8")) or {}
        areas = own.get("areas") if isinstance(own, dict) else None
        for row in (areas.values() if isinstance(areas, dict) else ()):
            test = row.get("test") if isinstance(row, dict) else None
            if isinstance(test, str):   # düz metin tek komuttur
                test = row["test"] = [test]
            if isinstance(test, list) and any(app_of(t) is not None for t in test):   # app | app:<uygulama klasörü>
                runs = {t: app_test_command(self.root, app_of(t) or None) for t in test if app_of(t) is not None}
                row["test"] = [c for t in test for c in ([runs[t]] if t in runs else [t]) if c]
                if not all(runs.values()):   # kapı sessizce düşmesin: iş açan ve yeniden kapsayan bunu görüp durur
                    row["test_missing"] = True
        return own

    def setting(self, key: str):
        return self.ownership().get(key, _ns().DEFAULTS[key])

    @contextmanager
    def mutex(self):
        self.locks.mkdir(parents=True, exist_ok=True)
        ignore = self.locks / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
        with open(self.locks / ".mutex", "a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def records(self) -> list[dict]:
        out = []
        for path in sorted(self.work.glob("W-*.yaml")):
            data = _ns().parse_yaml(path.read_text(encoding="utf-8")) or {}
            data["_file"] = path.name
            out.append(data)
        return out

    def record(self, ident: str) -> dict:
        if not _ns().ID.match(ident):
            raise _ns().Refuse(f"geçersiz iş kimliği: {ident}", 2)
        for rec in self.records():
            if rec.get("id") == ident:
                return rec
        if ident in self.archived_ids():
            raise _ns().Refuse(f"{ident} arşivde (.claude/work/archive/); kapanmış iş değiştirilemez")
        raise _ns().Refuse(f"iş kaydı yok: {ident}")

    def archived_rows(self) -> list[dict]:
        """Arşivlenmiş iş satırları: archive/<faz>.jsonl (fazın işleri) ve archive/<yıl>.jsonl (fazsız ya da şerit işleri)."""
        out = []
        for path in sorted((self.work / "archive").glob("*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict) and _ns().ID.match(str(row.get("id", ""))):
                    out.append(row)
        return out

    def archived_ids(self) -> set[str]:
        return {row["id"] for row in self.archived_rows()}

    def save(self, rec: dict) -> None:
        rec["updated"] = stamp()
        data = {k: v for k, v in rec.items() if k != "_file"}
        path = self.work / rec["_file"]
        tmp = path.with_suffix(".tmp")
        tmp.write_text(_ns().dump_yaml(data) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    def event(self, who: str, item: str, kind: str, **fields) -> None:
        body = {"t": stamp(), "who": who, "item": item, "event": kind}
        body.update({k: v for k, v in fields.items() if v not in (None, "")})
        self.work.mkdir(parents=True, exist_ok=True)
        with open(self.events, "a", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                handle.write(json.dumps(body, ensure_ascii=False) + "\n")
                handle.flush()
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def all_events(self, item: str | None = None) -> list[dict]:
        if not self.events.exists():
            return []
        out = []
        for line in self.events.read_text(encoding="utf-8").splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if item is None or ev.get("item") == item:
                out.append(ev)
        return out

    def lock_path(self, ident: str) -> Path:
        return self.locks / f"{ident}.lock"

    def next_id(self) -> str:
        used = [int(r["id"][2:]) for r in self.records() if _ns().ID.match(str(r.get("id", "")))]
        used += [int(e["item"][2:]) for e in self.all_events() if _ns().ID.match(str(e.get("item", "")))]
        used += [int(i[2:]) for i in self.archived_ids()]
        return f"W-{(max(used) + 1 if used else 1):04d}"

    def worktree_of(self, rec: dict) -> Path:
        wt = rec.get("worktree")
        return Path(wt) if wt else self.root


def stamp() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def parse_stamp(text: str) -> datetime:
    return datetime.fromisoformat(str(text))


def who_default() -> str:
    return os.environ.get("NIGHTSHIFT_WHO") or os.environ.get("CREW_WHO") or "main-session"


def paths_overlap(a: str, b: str) -> bool:
    a, b = a.split("*")[0], b.split("*")[0]
    return a == b or a.startswith(b.rstrip("/") + "/") or b.startswith(a.rstrip("/") + "/")


def in_scope(path: str, allowed: str) -> bool:
    """Dosya iş kapsamında mı: desen (*) yalnız eşleştiğini açar, düz yol kendisini ve altını."""
    if "*" in allowed:
        return glob_match(allowed, path)
    return path == allowed.rstrip("/") or path.startswith(allowed.rstrip("/") + "/")


def open_record(project: "Project", ident: str) -> dict:
    """Kapalı iş yeniden açılmaz: tur, engel, rapor, onay ve ret yalnız açık işe yazılır."""
    rec = project.record(ident)
    if rec.get("status") in _ns().CLOSED:
        raise _ns().Refuse(f"{ident} kapalı ({rec.get('status')}); yeni iş aç")
    return rec


def glob_match(pattern: str, path: str) -> bool:
    if pattern.endswith("/"):
        return path.startswith(pattern) or path == pattern.rstrip("/")
    regex = re.escape(pattern).replace(r"\*\*/", "(?:.*/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
    return re.fullmatch(regex, path) is not None


def clean_file(path: str) -> str:
    p = os.path.normpath(path.strip())
    if p.startswith("..") or os.path.isabs(p):
        raise _ns().Refuse(f"dosya yolu depo içinde göreli olmalı: {path}", 2)
    return p + ("/" if path.strip().endswith("/") else "")


def slugify(text: str) -> str:
    table = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    slug = re.sub(r"[^a-z0-9]+", "-", text.translate(table).lower()).strip("-")
    return slug[:40].strip("-") or "is"


def head_and_dirty(project: Project, rec: dict) -> tuple[str, int]:
    wt = project.worktree_of(rec)
    if not wt.exists():
        raise _ns().Refuse(f"çalışma klasörü yok: {wt}")
    _, head = git(["rev-parse", "HEAD"], wt, check=True)
    _, status = git(["status", "--porcelain"], wt, check=True)
    return head, len([line for line in status.splitlines() if line.strip()])


def out_of_scope(project: Project, rec: dict, base: str | None = None) -> list[str]:
    wt = project.worktree_of(rec)
    base = base or rec.get("base")
    if not base:
        raise _ns().Refuse(f"{rec['id']} kaydında taban commit yok; kapsam doğrulanamaz")
    _, diff = git(["diff", "--name-only", "--no-renames", base, "HEAD"], wt, check=True)
    files = rec.get("files") or []
    return [f for f in diff.splitlines() if f and not any(in_scope(f, allowed) for allowed in files)]


def requires_for(project: Project, risk: str | None) -> dict:
    table = project.ownership().get("risk") or {}
    row = table.get(risk) if risk else None
    if not isinstance(row, dict):
        return {"review": True, "approval": True}  # sınıfı bilinmeyen iş düşük sayılmaz
    return {"review": bool(row.get("review")), "approval": bool(row.get("approval"))}


def latest_report(events: list[dict], role: str) -> dict | None:
    found = [e for e in events if e.get("event") == "report" and (e.get("data") or {}).get("role") == role]
    return found[-1] if found else None


def active_overlap(project: Project, files: list[str], skip: str | None = None, locks: list[str] | None = None,
                   shared: list[str] | tuple = (), task: str | None = None) -> list[str]:
    """Açık işlerle yol kesişimi. İki işin de ortak kayıt dosyası (shared) saydığı dosya kesişim değildir: ikisi de yalnız satır ekler
    (öbürünün klasörü o dosyayı kapsasa bile).
    Açılan görevi bekleyen iş (nightshift flag: bagimlilik-bekliyor) kesişim değildir: o yazmaz, sürdüğünde bu dalı birleştirir."""
    hits = []
    for rec in project.records():
        if rec.get("id") == skip or rec.get("status") not in _ns().ACTIVE:
            continue
        if task and rec.get("status") == "blocked" and rec.get("waiting_on") == task:
            continue
        for name in sorted(set(locks or []) & set(rec.get("locks") or [])):
            hits.append(f"{rec['id']}: kaynak kilidi {name}")
        both = set(shared) & set(rec.get("shared") or [])
        for mine in files:
            for theirs in rec.get("files") or []:
                if (mine not in both and theirs not in both) and paths_overlap(mine, theirs):
                    hits.append(f"{rec['id']}: {theirs} ↔ {mine}")
    return hits


def create_lock(project: Project, ident: str, files: list[str]) -> None:
    fd = os.open(project.lock_path(ident), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    with os.fdopen(fd, "w") as handle:
        json.dump({"id": ident, "pid": os.getpid(), "files": files, "beat": stamp()}, handle)

