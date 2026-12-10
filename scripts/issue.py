#!/usr/bin/env python3
"""nightshift issue: nightshift'in kendisinden kaynaklanan engeli (kural, yapı, araç hatası) nightshift deposuna issue olarak taşır.

Akış: draft (taslak, temizlenmiş) → show (kullanıcıya tam metin, benzer issue'lar) → kullanıcı "evet" → send.
Taslaklar ana checkout'taki .claude/nightshift/issues/ altındadır. Hiçbir şey kendiliğinden gönderilmez:
send yalnız show ile gösterilmiş ve o andan beri değişmemiş metni gönderir.

Depo herkese açıktır. Temizleyici gönderilecek metinden projeye ait olanı çıkarır: proje yolu ve adı, ev dizini,
git uzak adresi, e-posta, gizli anahtar biçimleri, IP adresi, nightshift'te geçmeyen kod adları ve dosya yolları.
Projenin kendi hatası (ör. bir servisteki iş kuralı) buraya gelmez; o projenin planına görevdir.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
KINDS = {"hata": "bug", "çelişki": "bug", "eksik": "enhancement", "öneri": "enhancement"}
KIND_TEXT = {"hata": "nightshift yanlış davranıyor", "çelişki": "nightshift'in kuralları birbiriyle çelişiyor",
             "eksik": "nightshift'in kuralı ya da yapısı istenen işi yapmaya izin vermiyor",
             "öneri": "nightshift'in standardında, komutunda ya da çıktısında daha iyi bir yol var (iş kurallara uygun yoldan bitti)"}
ID = re.compile(r"^I-\d{4}$")
FOOTER = "_Bu kayıt bir nightshift ajanı tarafından yazıldı ve kullanıcının onayıyla gönderildi. Projeye ait yollar, adlar ve kod adları otomatik temizlendi._"

SECRET = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{16,}|"
                    r"xox[abpr]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+)")
ASSIGN_SECRET = re.compile(r"(?i)\b([A-Z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASSWD|API_KEY|PRIVATE_KEY)[A-Z0-9_]*)\s*[=:]\s*(?!<gizli>)\S+")
BEARER = re.compile(r"(?i)\b(bearer|basic|token)\s+[A-Za-z0-9._~+/=-]{8,}")
HOST = re.compile(r"\b(?:[a-z0-9-]+\.)+(?:com|net|org|io|dev|app|cloud|internal|local|lan|tr|co|ai|xyz|me|info|biz|corp)(?::\d+)?\b", re.I)
FILE = re.compile(r"(?<![\w/<.-])[\w-]+\.(?:py|ts|tsx|js|jsx|vue|svelte|go|rs|java|kt|rb|php|sql|yaml|yml|json|toml|ini|env|sh|md|html|css|tf|lock)\b")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
IP = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
URL = re.compile(r"https?://[^\s)>\]]+")
PATH = re.compile(r"(?<![\w<])(?:\.{0,2}/)?(?:[\w.-]+/)+[\w.-]+")
IDENT = re.compile(r"\b(?:[A-Za-z][a-z0-9]+(?:[A-Z][a-z0-9]+)+|[A-Z][a-z0-9]+[A-Z][A-Za-z0-9]*|[a-z][a-z0-9]*(?:_[a-z0-9]+)+|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)\b")


class IssueError(Exception):
    pass


class GhTimeout(IssueError):
    """Sonucu belirsiz: GitHub isteği almış olabilir."""


# ── Depo ve sözlük ─────────────────────────────────────────────────────────────────────────────
def nightshift_repo() -> str:
    """owner/repo; NIGHTSHIFT_ISSUE_REPO testte ve çatallarda değiştirir."""
    for var in ("NIGHTSHIFT_ISSUE_REPO", "CREW_ISSUE_REPO"):
        if os.environ.get(var):
            return os.environ[var]
    meta = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    m = re.search(r"github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", str(meta.get("repository") or ""))
    if not m:
        raise IssueError("plugin.json'da GitHub deposu (repository) yok")
    return m.group(1)


def nightshift_version() -> str:
    meta = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    return str(meta.get("version") or "?")


_VOCAB: set[str] | None = None
_PATHS: set[str] | None = None


def nightshift_vocab() -> tuple[set[str], set[str]]:
    """nightshift'in kendi metinlerinde geçen kod adları ve dosya yolları: bunlar issue'da kalabilir."""
    global _VOCAB, _PATHS
    if _VOCAB is None:
        words, paths = set(), set()
        for f in PLUGIN.rglob("*"):
            rel = f.relative_to(PLUGIN).as_posix()
            if not f.is_file() or rel.startswith((".git/", ".claude/", "examples/", "tests/", "proposals/")) or "__pycache__" in rel or "node_modules/" in rel:
                continue   # testler, örnekler ve geliştirme worktree'leri örnek proje adları taşır: nightshift'in sözlüğü değildir
            paths.add(rel)
            parts = rel.split("/")
            paths.update("/".join(parts[:i]) for i in range(1, len(parts)))
            if f.suffix in (".py", ".md", ".yaml", ".yml", ".json", "") and f.stat().st_size < 600_000:
                try:
                    text = f.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                words.update(IDENT.findall(text))
                if f.suffix in (".md", ".py"):   # nightshift'in belge ve kodunda adı geçen standart yollar: arch/flows,
                    for q in PATH.findall(text):   # arch/architecture.yaml, .claude/ownership.yaml
                        q = q.lstrip("./")
                        paths.add("/".join(seg for seg in q.split("/") if "." not in seg))
                        if "{" not in q and "<" not in q:
                            paths.add(q)
        paths.update(f"node_modules/.bin/{t}" for t in ("vitest", "tsc", "vite", "eslint", "oxlint", "prettier", "biome"))
        _VOCAB, _PATHS = words, paths
    return _VOCAB, _PATHS


def project_names(project: Path) -> list[str]:
    """Projeyi ele veren adlar: klasör adı, git uzak deposunun sahibi ve adı."""
    names = {project.name, Path.home().name}
    try:
        url = subprocess.run(["git", "-C", str(project), "remote", "get-url", "origin"], capture_output=True,
                             text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        url = ""
    m = re.search(r"[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?$", url)
    if m:
        names.update(m.groups())
    nightshift_owner, nightshift_name = nightshift_repo().split("/", 1)
    return sorted((n for n in names if len(n) >= 3 and n not in (nightshift_owner, nightshift_name, "nightshift")), key=len, reverse=True)


# ── Temizleyici ────────────────────────────────────────────────────────────────────────────────
ROOT_DIRS = {"users", "home", "products", "projects", "project", "src", "code", "repos", "repo", "work", "dev", "git",
             "documents", "desktop", "private", "tmp", "var", "opt", "mnt", "volumes", "workspace", "workspaces", "srv", "app"}


def path_names(text: str) -> set[str]:
    """Metindeki mutlak yolların (/home/x/code/acme-app/...) klasör adları: proje adını ele verir; yol silinse de
    ad başlıkta ya da cümlede ayrıca geçebilir. Genel klasörler ve nightshift'in kendi yol parçaları sayılmaz."""
    _, nightshift_paths = nightshift_vocab()
    nightshift_parts = {seg for q in nightshift_paths for seg in q.split("/")}
    out: set[str] = set()
    for m in re.finditer(r"(?:(?<=\s)|^|(?<=[(`'\"]))(?:~/|/)[\w.@-]+(?:/[\w.@-]+)+", text):
        segs = [s for s in m.group(0).lstrip("~/").split("/") if s]
        for seg in segs[:-1] if "." in segs[-1] else segs:
            if len(seg) >= 3 and "." not in seg and seg.lower() not in ROOT_DIRS and seg not in nightshift_parts:
                out.add(seg)
        if len(segs) >= 2 and segs[0].lower() in ("users", "home"):
            out.add(segs[1])   # kullanıcı adı
    return out


def scrub(text: str, project: Path, extra: set[str] = frozenset()) -> tuple[str, list[str]]:
    """Gönderilecek metinden projeye ait olanı çıkarır. Döner: (temiz metin, ne çıkarıldı).
    extra: metnin başka parçasındaki yollardan çıkan adlar (başlık gövdedeki yolun proje adını taşıyabilir)."""
    vocab, nightshift_paths = nightshift_vocab()
    extra = set(extra) | path_names(text)
    repo = nightshift_repo()
    removed: list[str] = []

    tally: dict[str, int] = {}

    def note(kind: str, n: int) -> None:
        if n:
            tally[kind] = tally.get(kind, 0) + n

    for root, mark in ((str(project.resolve()), "<proje>"), (str(project), "<proje>"), (str(Path.home()), "~")):
        if root and root != "/":
            text, n = re.subn(re.escape(root), mark, text)
            note("proje ya da ev yolu", n)
    text, n = SECRET.subn("<gizli>", text)
    note("gizli anahtar", n)
    text, n = ASSIGN_SECRET.subn(lambda m: f"{m.group(1)}=<gizli>", text)
    note("gizli değer", n)
    text, n = BEARER.subn(lambda m: f"{m.group(1)} <gizli>", text)
    note("gizli değer", n)
    text, n = EMAIL.subn("<e-posta>", text)
    note("e-posta", n)

    def url(m: re.Match) -> str:
        u = m.group(0)
        return u if re.match(rf"https?://(?:www\.)?github\.com/{re.escape(repo)}(?:[/#?]|$)", u) else "<adres>"
    before = text.count("<adres>")
    text = URL.sub(url, text)
    note("adres", text.count("<adres>") - before)
    before = text.count("<ip>")
    text = IP.sub(lambda m: m.group(0) if m.group(0).startswith(("127.", "0.0.0.0")) else "<ip>", text)
    note("ip", text.count("<ip>") - before)
    # kullanıcının ev klasöründeki mutlak yol: bütünüyle gider (içindeki proje adı ayrıca aşağıda)
    text, n = re.subn(r"(?<![\w<])(?:(?:/Users|/home)/[\w.@-]+(?:/[\w.@-]+)*|~(?:/[\w.@-]+)+)/?", "<proje yolu>", text)
    note("proje ya da ev yolu", n)
    for name in sorted(set(project_names(project)) | {n for n in extra if n not in vocab}, key=len, reverse=True):
        text, k = re.subn(rf"(?<![\w-]){re.escape(name)}(?![\w-])", "<proje>", text, flags=re.I)
        note("proje adı", k)

    count = {"path": 0, "ident": 0}
    nightshift_parts = {seg for q in nightshift_paths for seg in q.split("/")}

    def path(m: re.Match) -> str:
        p = m.group(0)
        bare = p.lstrip("./")
        if bare in nightshift_paths or bare.split(":")[0] in nightshift_paths or p.startswith(("<", "~")):
            return p
        if re.fullmatch(r"\d+(\.\d+)*/\d+", bare):   # 18/18, 0.6/3 gibi oranlar
            return p
        if "." not in bare and all(seg in nightshift_parts for seg in bare.split("/")):   # deploy/edge, arch/flows: standardın kendi yolları
            return p
        count["path"] += 1
        ext = Path(bare).suffix
        return f"<proje dosyası ({ext})>" if ext else "<proje yolu>"

    def ident(m: re.Match) -> str:
        w = m.group(0)
        if w in vocab or w.lower() in vocab:
            return w
        count["ident"] += 1
        return "<ad>"
    nightshift_files = {q.rsplit("/", 1)[-1] for q in nightshift_paths if (PLUGIN / q).is_file()}   # çıplak ad yalnız nightshift'in gerçek dosyasıysa kalır

    def host(m: re.Match) -> str:
        h = m.group(0)
        if h.lower().startswith(("github.com", "cli.github.com")) or h in nightshift_files:
            return h
        count["host"] += 1
        return "<adres>"

    def file(m: re.Match) -> str:
        f = m.group(0)
        if f in nightshift_files or f in vocab:
            return f
        count["path"] += 1
        return f"<proje dosyası ({Path(f).suffix})>"
    count["host"] = 0
    parts = re.split(r"(https?://\S+)", text)   # nightshift deposunun adresi olduğu gibi kalır
    for i in range(0, len(parts), 2):   # ters tırnak içi de dahil: kod adı çoğunlukla oradadır
        parts[i] = IDENT.sub(ident, FILE.sub(file, HOST.sub(host, PATH.sub(path, parts[i]))))
    text = "".join(parts)
    note("sunucu adı", count["host"])
    note("proje dosya yolu", count["path"])
    note("nightshift'te geçmeyen kod adı", count["ident"])
    removed += [f"{k}: {v}" for k, v in tally.items()]
    return text, removed


# ── Kayıtlar ───────────────────────────────────────────────────────────────────────────────────
def store(project: Path) -> Path:
    d = project / ".claude" / "nightshift" / "issues"
    old = project / ".claude" / "crew"
    if old.is_dir() and not d.parent.exists():
        old.rename(d.parent)  # 1.1 öncesi klasör adı; taslaklar kaybolmasın
    d.mkdir(parents=True, exist_ok=True)
    for f in sorted((old / "issues").glob("I-*.json")) if old.is_dir() else []:
        if not (d / f.name).exists():   # iki klasör birlikteyse eski taslaklar da taşınır; aynı numaralı olan yerinde kalır
            f.rename(d / f.name)
    return d


def load(project: Path, iid: str) -> dict:
    if not ID.match(iid):
        raise IssueError(f"geçersiz kimlik: {iid} (I-0001 biçiminde)")
    f = store(project) / f"{iid}.json"
    if not f.exists():
        raise IssueError(f"{iid} yok; taslaklar: nightshift issue list")
    return json.loads(f.read_text(encoding="utf-8"))


def save(project: Path, rec: dict) -> None:
    (store(project) / f"{rec['id']}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def next_id(project: Path) -> str:
    nums = [int(f.stem[2:]) for f in store(project).glob("I-*.json") if ID.match(f.stem)]
    return f"I-{(max(nums) + 1 if nums else 1):04d}"


def digest(rec: dict) -> str:
    return hashlib.sha256(json.dumps([rec["title"], rec["body"], rec["labels"]], ensure_ascii=False).encode()).hexdigest()[:16]


def render(rec: dict) -> str:
    return rec["body"]


def compose(kind: str, title: str, body: str, where: str) -> str:
    head = [f"**Tür:** {kind} ({KIND_TEXT[kind]})", f"**nightshift sürümü:** {nightshift_version()}"]
    if where:
        head.append(f"**Nerede:** {where}")
    return "\n".join(head) + "\n\n" + body.strip() + "\n\n---\n" + FOOTER + "\n"


# ── gh ─────────────────────────────────────────────────────────────────────────────────────────
def gh(args: list[str]) -> str:
    if not shutil.which("gh"):
        raise IssueError("gh yok: GitHub CLI kurulu değil (https://cli.github.com); issue elle de açılabilir: nightshift issue show <kimlik> metnini kopyala")
    try:
        r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired as exc:
        raise GhTimeout("gh 60 saniyede yanıt vermedi") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise IssueError(f"gh çalıştırılamadı: {exc}") from exc
    if r.returncode != 0:
        raise IssueError(f"gh başarısız: {(r.stderr or r.stdout).strip()[:400]}")
    return r.stdout


def similar(title: str) -> list[dict]:
    words = [w for w in re.findall(r"[\wçğıöşüÇĞİÖŞÜ]{4,}", title) if not w.startswith("<")][:6]
    if not words:
        return []
    out = gh(["issue", "list", "--repo", nightshift_repo(), "--state", "open", "--limit", "5",
              "--search", " ".join(words) + " in:title", "--json", "number,title,url"])
    return json.loads(out or "[]")


def _words(text: str) -> set[str]:
    text = re.sub(r"<[^>]*>", " ", text)   # temizleyicinin yer tutucuları (<proje>, <dosya>) benzerlik sayılmaz
    return {w.replace("İ", "i").lower() for w in re.findall(r"\w{4,}", text)}


def same_draft(project: Path, kind: str, title: str, where: str) -> dict | None:
    """Gönderilmemiş, bırakılmamış ve aynı türde bir taslak: başlık sözcüklerinin çoğu ortak, ya da aynı yer (--where)
    ve başlıkta belirgin bir ortaklık (geniş bir dosyada ayrı sorunlar birleşmesin)."""
    mine = _words(title)
    for f in sorted(store(project).glob("I-*.json")):
        rec = json.loads(f.read_text(encoding="utf-8"))
        if rec.get("sent") or rec.get("dropped") or rec.get("kind") != kind:
            continue
        theirs = _words(rec.get("title", ""))
        overlap = len(mine & theirs) / len(mine | theirs) if mine and theirs else 0.0
        if overlap >= 0.6 or (where and rec.get("where") == where and overlap >= 0.3):
            return rec
    return None


# ── Komutlar ───────────────────────────────────────────────────────────────────────────────────
def cmd_draft(project: Path, a) -> int:
    if a.kind not in KINDS:
        raise IssueError(f"tür: {' | '.join(KINDS)}")
    body = a.body if a.body is not None else (Path(a.body_file).read_text(encoding="utf-8") if a.body_file else "")
    if not body.strip() or not a.title.strip():
        raise IssueError("başlık ve gövde gerekli (--title, --body ya da --body-file)")
    raw = compose(a.kind, a.title.strip(), body, a.where or "")
    names = path_names(a.title + "\n" + body)
    title, removed_t = scrub(a.title.strip(), project, names)
    clean, removed = scrub(raw, project, names)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    twin = same_draft(project, a.kind, title, a.where or "")
    if twin:   # aynı sorun yeniden yazıldı: yeni taslak açma, var olana tekrar olarak ekle (gösterildiyse yeniden gösterilmeli)
        where = f" · nerede: {a.where}" if a.where and a.where != twin.get("where") else ""
        block = f"**Tekrar ({a.by or 'ana oturum'}, nightshift {nightshift_version()}{where}): {a.title.strip()}**\n{body.strip()}"
        extra, removed_x = scrub(block, project, names)   # başlık, yazan ve yer de herkese açık gövdeye girer: hepsi temizlenir
        head, sep, _ = twin["body"].rpartition("\n\n---\n" + FOOTER)
        twin["body"] = (head if sep else twin["body"]).rstrip() + f"\n\n{extra}\n\n---\n" + FOOTER + "\n"
        twin["removed"] = twin["removed"] + [r for r in removed_x if r not in twin["removed"]]
        twin["repeats"] = twin.get("repeats", 1) + 1
        twin["shown"] = None
        save(project, twin)
        print(f"{twin['id']} benzer açık taslağa eklendi ({twin['repeats']}. kez; gönderilmedi). Göstermek için: nightshift issue show {twin['id']}")
        return 0
    rec = {"id": next_id(project), "kind": a.kind, "title": title, "body": clean, "labels": [KINDS[a.kind]],
           "removed": removed + [r for r in removed_t if r not in removed], "by": a.by or "ana oturum",
           "where": a.where or "", "version": nightshift_version(), "created": now, "shown": None, "sent": None}
    save(project, rec)
    print(f"{rec['id']} taslak yazıldı (gönderilmedi). Kullanıcıya göstermek için: nightshift issue show {rec['id']}")
    return 0


def cmd_show(project: Path, a) -> int:
    rec = load(project, a.id)
    if rec.get("sent"):
        print(f"{rec['id']} zaten gönderildi: {rec['sent']}")
        return 0
    account = "?"
    if not a.offline:
        try:
            account = gh(["api", "user", "--jq", ".login"]).strip() or "?"
        except IssueError:
            pass
    print(f"── {rec['id']} · gideceği yer: github.com/{nightshift_repo()} (herkese açık) · hesap: {account} · etiket: {', '.join(rec['labels'])}")
    print(f"Başlık: {rec['title']}\n")
    print(render(rec))
    if rec["removed"]:
        print("Temizleyicinin çıkardıkları: " + "; ".join(rec["removed"]))
    try:
        found = similar(rec["title"]) if not a.offline else []
    except (IssueError, ValueError) as exc:
        found = []
        print(f"benzer issue aranamadı: {exc}")
    if found:
        print("Benzer açık issue'lar (yeni açmak yerine yorum eklenebilir: nightshift issue send <kimlik> --comment <no>):")
        for i in found:
            print(f"  #{i['number']} {i['title']}  {i['url']}")
    rec["shown"] = digest(rec)
    save(project, rec)
    print(f"\nKullanıcı onaylarsa: nightshift issue send {rec['id']}" + (" [--comment <no>]" if found else ""))
    return 0


def cmd_send(project: Path, a) -> int:
    rec = load(project, a.id)
    if rec.get("sent"):
        raise IssueError(f"{rec['id']} zaten gönderildi: {rec['sent']}")
    if rec.get("dropped"):   # kullanıcı açmak istemedi: düşürülen taslak gönderilmez
        raise IssueError(f"{rec['id']} bırakıldı ({rec['dropped']}); gönderilmez. Yeniden açmak için taslağı yeniden yaz")
    if rec.get("shown") != digest(rec):
        raise IssueError(f"{rec['id']} kullanıcıya gösterilen metin değil (ya hiç gösterilmedi ya sonradan değişti): "
                         f"önce nightshift issue show {rec['id']}, sonra kullanıcının onayı")
    again, _ = scrub(rec["title"] + "\n" + rec["body"], project)
    if again != rec["title"] + "\n" + rec["body"]:
        raise IssueError(f"{rec['id']} temizlenmemiş içerik taşıyor (dosya elle değişmiş olabilir); taslağı yeniden yaz")
    fd, name = tempfile.mkstemp(prefix="nightshift-issue-", suffix=".md")
    tmp = Path(name)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(render(rec))
    try:
        if a.comment:
            url = gh(["issue", "comment", str(a.comment), "--repo", nightshift_repo(), "--body-file", str(tmp)]).strip()
        else:
            args = ["issue", "create", "--repo", nightshift_repo(), "--title", rec["title"], "--body-file", str(tmp)]
            for label in rec["labels"]:
                args += ["--label", label]
            out = gh(args).strip().splitlines()
            url = out[-1] if out else ""
    except GhTimeout:
        rec["sent"] = f"belirsiz: gh zaman aşımına uğradı; tekrar göndermeden önce github.com/{nightshift_repo()}/issues adresinde bak"
        save(project, rec)
        raise IssueError(rec["sent"]) from None
    finally:
        tmp.unlink(missing_ok=True)
    rec["sent"] = url or "gönderildi"
    save(project, rec)
    print(f"{rec['id']} gönderildi: {rec['sent']}")
    return 0


def cmd_list(project: Path, a) -> int:
    recs = sorted((json.loads(f.read_text(encoding="utf-8")) for f in store(project).glob("I-*.json")), key=lambda r: r["id"])
    if a.pending:
        recs = [r for r in recs if not r.get("sent") and not r.get("dropped")]
    if not recs:
        print("taslak yok" if a.pending else "kayıt yok")
        return 0
    for r in recs:
        state = r.get("sent") or ("bırakıldı" if r.get("dropped") else "taslak: kullanıcıya sorulmadı" if not r.get("shown") else "taslak: gösterildi")
        tail = (f" · nightshift {r['version']}" if r.get("version") else "") + (f" · {r['repeats']} kez" if r.get("repeats") else "")
        print(f"{r['id']}  [{r['kind']}]  {r['title']}  · {r.get('by', '')}{tail} · {state}")
    return 0


def cmd_drop(project: Path, a) -> int:
    rec = load(project, a.id)
    if rec.get("sent"):
        raise IssueError(f"{rec['id']} gönderilmiş; bırakılamaz")
    rec["dropped"] = a.why or "kullanıcı açmak istemedi"
    save(project, rec)
    print(f"{rec['id']} bırakıldı (gönderilmeyecek)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nightshift issue", description="nightshift'in kendisinden kaynaklanan engeli nightshift deposuna taşı (kullanıcı onayıyla)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("draft", help="taslak yaz (temizlenir, gönderilmez)")
    s.add_argument("--kind", required=True, help="hata | çelişki | eksik | öneri")
    s.add_argument("--title", required=True)
    s.add_argument("--body")
    s.add_argument("--body-file")
    s.add_argument("--where", help="nightshift'te nerede: dosya ya da komut (ör. skills/health/SKILL.md adım 4)")
    s.add_argument("--by", help="yazan rol (writer, tester, ...)")
    s.set_defaults(func=cmd_draft)
    s = sub.add_parser("show", help="kullanıcıya gösterilecek tam metin ve benzer issue'lar")
    s.add_argument("id")
    s.add_argument("--offline", action="store_true", help="benzer issue arama (ağ yok)")
    s.set_defaults(func=cmd_show)
    s = sub.add_parser("send", help="yalnız kullanıcı onayladıktan sonra: issue aç ya da yorum ekle")
    s.add_argument("id")
    s.add_argument("--comment", type=int, help="yeni issue yerine bu numaralı issue'ya yorum")
    s.set_defaults(func=cmd_send)
    s = sub.add_parser("list", help="taslaklar ve gönderilenler")
    s.add_argument("--pending", action="store_true", help="yalnız gönderilmemiş ve bırakılmamış")
    s.set_defaults(func=cmd_list)
    s = sub.add_parser("drop", help="kullanıcı açmak istemedi: taslağı bırak")
    s.add_argument("id")
    s.add_argument("--why")
    s.set_defaults(func=cmd_drop)
    return p


def main(argv: list[str], project: Path) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.func(project, a)
    except (IssueError, OSError, ValueError) as exc:
        print(f"nightshift issue: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())))
