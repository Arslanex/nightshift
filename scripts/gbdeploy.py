"""Bash koruması: deployer yolu ve komutu.
guard_bash.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import re
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """guard_bash.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _gb():
    if HOST is None:
        raise RuntimeError("bind(guard_bash) çağrılmadı")
    return HOST


WT = re.compile(r"^(.*-wt/W-\d{4})(/|$)")
GLOB = re.compile(r"[*?\[]")


class Ctx:
    """Deployer komutunun bağlamı: çalışma dizini ve iş worktree'si. Deployer yalnız worktree'nin içini okur: worktree
    yalnız depoya kayıtlı dosyaları taşır, .env gibi git dışı sırlar orada yoktur."""

    def __init__(self, cwd: str):
        self.cwd = os.path.normpath(cwd or os.getcwd())
        m = WT.match(self.cwd)
        self.wt = m.group(1) if m else None

    def path(self, token: str) -> str:
        """Yol argümanını worktree içine çözer; dışındaysa Deny."""
        if not token or token.startswith("~") or any(c in token for c in "{}$`"):
            raise _gb().Deny(f"yol {token!r}: ~, {{}} ve $ deployer'da kapalı")
        full = os.path.normpath(token if os.path.isabs(token) else os.path.join(self.cwd, token))
        if self.wt is None:
            m = WT.match(full)
            if not m:
                raise _gb().Deny(f"{token}: deployer yalnız iş worktree'sinin (…-wt/W-xxxx) içini okur; önce cd <worktree> ya da mutlak yol")
            self.wt = m.group(1)
        if not (full == self.wt or full.startswith(self.wt + "/")):
            raise _gb().Deny(f"{token}: iş worktree'sinin ({self.wt}) dışında")
        probe = full[:GLOB.search(full).start()] if GLOB.search(full) else full
        probe = probe if not GLOB.search(full) else os.path.dirname(probe) or "/"
        real, realwt = os.path.realpath(probe), os.path.realpath(self.wt)
        if not (real == realwt or real.startswith(realwt + "/")):
            raise _gb().Deny(f"{token}: bağ worktree dışına çıkıyor")
        if _gb().is_secret(full):
            raise _gb().Deny(f"{token}: sır dosyası")
        return full


def _paths(tokens: list[str], value_opts: set[str]) -> list[str]:
    """Seçenek olmayan argümanlar; değer alan seçeneğin değeri atlanır."""
    out, skip = [], False
    for tok in tokens:
        if skip:
            skip = False
            continue
        if tok.startswith("-") and tok != "-":
            if tok in value_opts:
                skip = True
            continue
        out.append(tok)
    return out


def check_git_deployer(tokens: list[str], ctx: Ctx) -> None:
    """git yalnız 'git -C <iş worktree'si> <okuma|add|commit|mv> ...'; genel seçenek, takma ad ve dış komut yok."""
    if len(tokens) < 4 or tokens[1] != "-C":
        raise _gb().Deny("git deployer'da yalnız 'git -C <worktree> <komut>' biçiminde")
    target = ctx.path(tokens[2])
    if target != ctx.wt:
        raise _gb().Deny("git -C iş worktree'sinin kendisi olmalı")
    sub, args = tokens[3], tokens[4:]
    if sub not in _gb().GIT_DEPLOYER:
        raise _gb().Deny(f"git {sub} deployer'a kapalı (izinli: {', '.join(sorted(_gb().GIT_DEPLOYER))})")
    if any(a.startswith(_gb().GIT_DENY_ARGS + ("--no-index", "-F", "--file", "-O", "--template", "--pathspec-from-file")) for a in args):
        raise _gb().Deny("git dosya okuyan/yazan ya da komut koşturan seçeneği kapalı (--output, --no-index, -F, -O, --ext-diff, --exec)")
    free = {i + 1 for i, a in enumerate(args) if a in ("-m", "--message")}   # commit iletisi serbest yazıdır
    if any(_gb().is_secret(a) for i, a in enumerate(args) if i not in free and not a.startswith(("-m", "--message="))):
        raise _gb().Deny(".env ve kimlik dosyaları deployer'a kapalı")
    if sub == "mv":
        paths = [os.path.relpath(ctx.path(os.path.join(ctx.wt, a) if not os.path.isabs(a) else a), ctx.wt)
                 for a in args if not a.startswith("-")]
        seed_move = len(paths) == 2 and is_seed(paths[0], "deploy/") and is_seed(paths[1], "")   # P5: deploy/seed -> kökteki seed/
        for rel in paths:
            if not seed_move and not deploy_kind(rel):
                raise _gb().Deny(f"git mv yalnız dağıtım dosyaları arasında: {rel}")


def is_seed(rel: str, prefix: str) -> bool:
    return rel == prefix + "seed" or rel.startswith(prefix + "seed/")


def check_mkdir_deployer(tokens: list[str], ctx: Ctx) -> None:
    """nightshift layout deploy taşımalarının hedef klasörü: yalnız 'mkdir -p', yalnız deploy/, .github/workflows/ ya da seed/ altında."""
    if len(tokens) < 3 or tokens[1] != "-p" or any(t.startswith("-") for t in tokens[2:]):
        raise _gb().Deny("mkdir yalnız 'mkdir -p <klasör>' biçiminde")
    for tok in tokens[2:]:
        rel = os.path.relpath(ctx.path(tok), ctx.wt)
        if not (rel.startswith("deploy/") or rel.startswith(".github/workflows") or is_seed(rel, "")):
            raise _gb().Deny(f"mkdir yalnız dağıtım klasörleri için (deploy/, .github/workflows/, seed/): {tok}")


def deploy_kind(rel: str) -> bool:
    loader = importlib.machinery.SourceFileLoader("nightshift_deploymap", str(Path(_gb().__file__).resolve().parent / "deploymap.py"))
    spec = importlib.util.spec_from_loader("nightshift_deploymap", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod.is_deploy_file(rel)


def check_nightshift_path(tokens: list[str]) -> list[str] | None:
    """nightshift çağrısı yalnız çıplak 'nightshift' ya da eklentinin kendi bin/nightshift dosyasıyla; aynı adlı başka dosya koşturulmaz."""
    head = tokens[0]
    if os.path.basename(head) != os.path.basename(head).lower() and os.path.basename(head).lower() in _gb().known_heads():
        raise _gb().Deny(f"komut adı küçük harfle yazılır: {os.path.basename(head)}")
    if head in _gb().NAMES:
        return ["nightshift"] + tokens[1:]
    if os.path.basename(head) in _gb().NAMES:
        if Path(head).resolve() not in [b.resolve() for b in _gb().BINS]:
            raise _gb().Deny("yalnız eklentinin nightshift komutu koşar")
        return ["nightshift"] + tokens[1:]
    if re.fullmatch(r"python[\d.]*", os.path.basename(head)):
        if len(tokens) > 1 and os.path.basename(tokens[1]) != os.path.basename(tokens[1]).lower() \
                and os.path.basename(tokens[1]).lower() in _gb().NAMES:
            raise _gb().Deny(f"komut adı küçük harfle yazılır: {os.path.basename(tokens[1])}")
        if len(tokens) < 2 or tokens[1].startswith("-") or Path(tokens[1]).resolve() not in [b.resolve() for b in _gb().BINS]:
            raise _gb().Deny("python deployer'a kapalı (yalnız eklentinin bin/nightshift dosyası: python3 <eklenti>/bin/nightshift ...)")
        return ["nightshift"] + tokens[2:]
    return None


def _prefix_of(tok: str, full: str) -> bool:
    name = tok.split("=", 1)[0]
    return len(name) >= 3 and full.startswith(name)


def check_report(tokens: list[str], role: str) -> None:
    """nightshift report: tek --role, o da rolün kendi yuvası (kısaltmalar da sayılır; komut kısaltmayı zaten reddeder)."""
    given = []
    for i, t in enumerate(tokens):
        if _prefix_of(t, "--role"):
            given.append(t.split("=", 1)[1] if "=" in t else (tokens[i + 1] if i + 1 < len(tokens) else ""))
    if len(given) != 1 or given[0] != role:
        raise _gb().Deny(f"nightshift report tek bir --role {role} ile (verilen: {', '.join(given) or '?'})")


def without_work(tokens: list[str]) -> list[str]:
    """`nightshift layout --work W-xxxx <alt komut>`: işin worktree'sini cd'siz seçer; alt komut ondan sonra gelir."""
    return [*tokens[:2], *tokens[4:]] if tokens[2:3] == ["--work"] else tokens


def baseline_read_only(args: list[str]) -> bool:
    """nightshift layout baseline --list yazmaz (check'in özeti onu önerir); yazan biçim (bayraksız ya da --accept-growth) kapalı kalır.
    argparse kısaltmaları da sayılır: --l / --li… listeler, --a… büyütür."""
    flags = [a for a in args if a.startswith("--")]
    return any("--list".startswith(a) and len(a) >= 3 for a in flags) and not any(a.startswith("--a") for a in flags) \
        and all(a.startswith("--") for a in args)


def check_deployer(tokens: list[str], ctx: Ctx) -> None:
    cmd = tokens[0]
    if "=" in cmd and not cmd.startswith(("-", "=")):
        raise _gb().Deny(f"ortam değişkeni atamalı komut engelli: {cmd}")
    nightshift = check_nightshift_path(tokens)
    if nightshift is not None:   # nightshift dosya okumaz; not ve soru metni serbest yazıdır
        sub = nightshift[1] if len(nightshift) > 1 else ""
        if sub == "layout":
            nightshift = without_work(nightshift)
            lsub = nightshift[2] if len(nightshift) > 2 else ""
            if lsub == "baseline" and baseline_read_only(nightshift[3:]):
                return
            if lsub not in _gb().LAYOUT_DEPLOYER:
                raise _gb().Deny(f"nightshift layout {lsub or '?'} deployer'a kapalı (izinli: {', '.join(sorted(_gb().LAYOUT_DEPLOYER))})")
            if lsub == "audit" and any(t.startswith("--w") for t in nightshift[3:]):
                raise _gb().Deny("nightshift layout audit --write-tests yalnız ana oturum")
            if lsub == "draft" and any(t.startswith("--s") for t in nightshift[3:]):
                raise _gb().Deny("nightshift layout draft --sync akış dosyasına yazar; yalnız yazar")
            return
        if sub == "report":
            check_report(nightshift, "writer")
            if any(_prefix_of(t, "--verdict") or _prefix_of(t, "--gate") for t in nightshift):
                raise _gb().Deny("deployer yalnız yazar raporu bağlar (--verdict ve --gate kapalı)")
            return
        if sub == "issue":
            if _gb().subcommand(nightshift, 2) not in _gb().ISSUE_AGENT:
                raise _gb().Deny("nightshift issue yalnız taslak (draft) ve liste (list); göndermek ana oturumun")
            return
        if sub in ("plan", "discover"):
            s2 = _gb().subcommand(nightshift, 2)
            if s2 not in (_gb().PLAN_READ if sub == "plan" else _gb().DISCOVER_READ):
                raise _gb().Deny(f"nightshift {sub} {s2} yalnız ana oturumun")
            return
        if sub not in _gb().NIGHTSHIFT_READ | {"flag"}:
            raise _gb().Deny(f"nightshift {sub or '?'} deployer'a kapalı")
        return
    if cmd == "git":
        check_git_deployer(tokens, ctx)
        return
    if cmd == "mkdir":
        check_mkdir_deployer(tokens, ctx)
        return
    if cmd == "cd":
        if len(tokens) != 2:
            raise _gb().Deny("cd <worktree içi klasör>")
        ctx.cwd = ctx.path(tokens[1])
        return
    if cmd == "pwd":
        return
    if cmd == "docker":
        _gb().check_compose(tokens)
        i = 2
        while i < len(tokens) and tokens[i].startswith("-"):
            name, eq, val = tokens[i].partition("=")
            if name in ("-f", "--file", "--env-file"):
                ctx.path(val if eq else tokens[i + 1])
            i += 1 if eq else 2
        return
    if cmd == "cloudflared":
        rest = tokens[1:]
        if rest[:1] == ["tunnel"] and len(rest) >= 2:
            if rest[1] == "--config" and len(rest) >= 3:
                cfg, tail = rest[2], rest[3:]
            elif rest[1].startswith("--config="):
                cfg, tail = rest[1].split("=", 1)[1], rest[2:]
            else:
                cfg, tail = None, []
            if cfg and (tail == ["ingress", "validate"] or (len(tail) == 3 and tail[:2] == ["ingress", "rule"] and tail[2].startswith("http"))):
                ctx.path(cfg)
                return
        raise _gb().Deny("cloudflared yalnız 'tunnel --config <dosya> ingress validate|rule <url>'")
    if os.path.basename(cmd) in ("bash", "sh"):
        if len(tokens) != 3 or tokens[1] != "-n" or tokens[2].startswith(("-", "+")):
            raise _gb().Deny("kabuk yalnız sözdizimi sınaması için: bash -n <tek betik> (betik koşmak kapalı)")
        ctx.path(tokens[2])
        return
    if cmd in _gb().DEPLOY_LINTERS:
        if any(t.startswith("-") for t in tokens[1:]):
            raise _gb().Deny(f"{cmd} yalnız dosya argümanıyla (seçenekler başka program koşturabilir ya da dosya izleyebilir)")
        for tok in tokens[1:]:
            ctx.path(tok)
        return
    if cmd in ("cat", "ls", "wc", "head", "tail"):
        for tok in _paths(tokens[1:], {"-n", "-c"}):
            ctx.path(tok)
        return
    if cmd == "find":
        if _gb().FIND_DENIED & set(tokens) or {"-L", "-follow", "-H"} & set(tokens):
            raise _gb().Deny("find -delete/-exec/-fprint/-L engelli")
        starts = []
        for tok in tokens[1:]:
            if tok.startswith(("-", "(", "!")):
                break
            starts.append(tok)
        if not starts:
            raise _gb().Deny("find <worktree içi klasör> ... (başlangıç yolu açıkça)")
        for tok in starts:
            ctx.path(tok)
        return
    if cmd in ("grep", "rg"):
        if cmd == "rg" and any(t.startswith(("--pre", "--hostname-bin", "--search-zip", "--follow")) or re.fullmatch(r"-[A-Za-z]*[zL][A-Za-z]*", t) for t in tokens):
            raise _gb().Deny("rg: dış program ve bağ izleme seçenekleri kapalı")
        if cmd == "grep" and any(t.startswith(("-f", "--file", "-R", "--dereference")) for t in tokens):
            raise _gb().Deny("grep -f/-R kapalı")
        value = {"-e", "-A", "-B", "-C", "-m", "-g", "--glob", "-t", "--type", "-T", "--type-not", "--max-depth", "-d", "--directories", "-E" if False else "-e"}
        rest = _paths(tokens[1:], value)
        has_e = any(t == "-e" or t.startswith("--regexp") for t in tokens)
        paths = rest if has_e else rest[1:]
        recursive = cmd == "rg" or any(t in ("--recursive", "--directories", "-d") or t.startswith("--directories") or re.fullmatch(r"-[A-Za-z]*r[A-Za-z]*", t) for t in tokens)
        if recursive and not paths:
            raise _gb().Deny(f"{cmd} aranacak yolu açıkça ver (worktree içi)")
        for tok in paths:
            ctx.path(tok)
        return
    raise _gb().Deny(f"izin listesinde olmayan komut: {cmd} (deployer okur ve doğrular; koşturmaz)")

