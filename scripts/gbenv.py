"""Bash koruması: ortam sızıntısı, git yazma ve compose.
guard_bash.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import os
import re
import shlex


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


def recursive_env_leak(tokens: list[str], cwd: str | None = ".") -> str:
    """Özyinelemeli arama .env dosyasının içeriğini de basar: dışlanmadıkça reddedilir (boş: sorun yok). İhtiyatlı okunur:
    grep'te r/R taşıyan her kısa küme (-rA0) ve her uzun önek (--recur, --direc=...) özyineleme sayılır; --include varsa
    hiçbiri bir .env adına uymamalı (BSD'de sonraki --include dışlamayı geri alır), yoksa .env* dışlaması şart; rg'de her
    .env adı için son eşleşen glob kazanır (pozitif glob gizli dosyaya da girer); git grep --untracked/--no-index kapalı."""
    if not tokens:
        return ""
    cmd = os.path.basename(tokens[0])
    args = tokens[1:]
    longs = [t.split("=", 1)[0] for t in args if t.startswith("--") and len(t) > 2]
    shorts = [t for t in args if t.startswith("-") and not t.startswith("--") and len(t) > 1]
    if cmd in ("grep", "egrep", "fgrep"):
        # Claude Code'un grep'i (ugrep) dizin argümanını -r olmadan da gizli dosyalarla tarar; -NUM, -S, --depth da
        # özyinelemedir. Beyaz liste: bilinen güvenli kısa/uzun seçenekler ve dosya olduğu kesin yollar dışındaki her şey
        # (., src, glob, cd sonrası göreli yol, tanınmayan seçenek) özyineleme sayılır
        dirs = [x for x in _gb()._grep_paths(args) if x != "-" and (any(c in x for c in "*?[{") or
                (cwd is None and not os.path.isabs(x)) or not os.path.isfile(os.path.join(cwd or "/", x)))]
        recursive = bool(dirs) or any(not _gb()._safe_grep_short(t) for t in shorts) \
            or any(not t.startswith(_gb().SAFE_GREP_LONG) for t in longs)
        if not recursive:
            return ""
        if any(t == "--include" or t == "--exclude" or (t.startswith(("--inc", "--exc")) and not t.startswith(("--include=", "--exclude=")))
               for t in args):
            return "grep -r: --include/--exclude yalnız bitişik yazılır (--include='*.py', --exclude='.env*')"
        includes = [t[len("--include="):] for t in args if t.startswith("--include=")]
        excludes = [t[len("--exclude="):] for t in args if t.startswith("--exclude=")]
        if includes:   # beyaz liste: yalnız *.<kod uzantısı>
            if all(re.fullmatch(r"\*\.[A-Za-z0-9]+", x) and x[2:].lower() in _gb().CODE_EXT for x in includes):
                return ""
        elif any(_gb()._excludes_all_env(x) for x in excludes):
            return ""
        return "grep -r .env dosyasını da okur: --exclude='.env*' ekle ya da --include ile dosya türünü sınırla"
    if cmd == "rg":
        us = sum(t.count("u") for t in shorts) + sum(1 for t in longs if t.startswith("--unr"))
        hidden = any(t.startswith("--hid") for t in longs) or any("." in t for t in shorts) or us >= 2
        globs = _gb().rg_globs(args)
        risky = [g for g in globs if not g.startswith("!") and not
                 (re.fullmatch(r"\*\.[A-Za-z0-9]+", g) and g[2:].lower() in _gb().CODE_EXT)]   # pozitif glob gizli süzgeci aşar
        loose = any(t.startswith(("--ig", "--glob-c", "--type-a")) for t in longs)
        if (hidden or risky or loose) and not (globs and globs[-1].startswith("!") and _gb()._excludes_all_env(globs[-1][1:])):
            return "rg .env dosyasını da okur (--hidden/-uu ya da -g ile): en sona -g '!.env*' ekle"
        return ""
    if cmd == "git" and any(t.startswith("--no-i") for t in args):
        return "git --no-index izlenmeyen .env'i okur (git diff/grep --no-index): izlenen dosyalarla çalış"
    if cmd == "git" and "grep" in args and any(t.startswith("--un") for t in args):
        return "git grep --untracked izlenmeyen .env'i okur: izlenen dosyalarda ara (bayraksız git grep)"
    return ""


def exclusion_values(tokens: list[str]) -> set[int]:
    """Dışlama deseni olan argümanların yeri (dosya okumaz; .env denetimi bunlara bakmaz): --exclude=..., --glob=!...,
    -g'den hemen sonra gelen !... ve bitişik -g!..."""
    out = set()
    for i, t in enumerate(tokens):
        if t.startswith(("--exclude=", "--glob=!", "--iglob=!", "-g!")):
            out.add(i)
        elif t.startswith("!") and i > 0 and tokens[i - 1] in ("-g", "--glob", "--iglob"):
            out.add(i)
    return out


def unquoted_paren(seg: str) -> bool:
    """Tırnak dışında ( var mı: zsh'te glob niteleyicisi (*(D)) ve gruplama (.e(n)v) gizli dosyaları açar."""
    quote, esc = "", False
    for ch in seg:
        if esc:
            esc = False
        elif ch == "\\" and quote != "'":
            esc = True
        elif quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            return True
    return False


SHELL_FLAGS = {"--norc", "--noprofile", "--login", "--posix", "--restricted", "--verbose", "--noediting", "--no-rcs",
               "--no-globalrcs"}   # değer almayan, tanınan uzun kabuk seçenekleri


def shell_text(tokens: list[str]) -> str | None:
    """bash/sh/zsh çağrısındaki komut metni: -c (kümede de: -ec, -lc) varsa seçeneklerden ve -o/-O değerlerinden sonraki ilk
    konumsal; betik dosyası koşuluyorsa None. Stdin'den okuyan kabuk (dosyasız, -s), tanınmayan uzun seçenek ve okunamayan
    bayrak reddedilir: komut metninin yeri belirsiz kalmasın."""
    command_mode, i = False, 1
    while i < len(tokens):
        t = tokens[i]
        if t == "--":
            i += 1
            break
        if t in ("--rcfile", "--init-file"):
            i += 2
            continue
        if t.startswith("--"):
            if t not in SHELL_FLAGS:
                raise _gb().Deny(f"kabuk seçeneği tanınmıyor ({t}): komutu doğrudan yaz")
            i += 1
            continue
        if t[:1] in "-+" and len(t) > 1:
            if not re.fullmatch(r"[-+][A-Za-z]+", t):
                raise _gb().Deny(f"kabuk bayrağı okunamadı ({t}): komutu doğrudan yaz")
            letters = t[1:]
            if "s" in letters:
                raise _gb().Deny("kabuğa stdin'den betik verilmez (-s): komutu doğrudan yaz")
            command_mode = command_mode or "c" in letters
            i += 1 + sum(1 for ch in letters if ch in "oO")   # -euo pipefail: her o/O bir değer tüketir
            continue
        break
    rest = tokens[i:]
    if command_mode:
        if not rest:
            raise _gb().Deny("kabuk -c metni bulunamadı")
        return rest[0]
    if not rest:
        raise _gb().Deny("kabuğa stdin'den betik verilmez (echo ... | bash): komutu doğrudan yaz")
    return None


def env_guard(segments: list[str], cwd: str | None) -> None:
    """.env içeriğine giden her yol: adı ya da glob'u, özyinelemeli arama, zsh parantezi; bash -c/sh -c metnine de iner.
    cd/pushd (sarmalayıcı ardında da) sonrası göreli yollar çözülemez sayılır."""
    moved = cwd is None
    for seg in segments:
        if unquoted_paren(seg):
            raise _gb().Deny("tırnak dışı parantez engelli (zsh'te glob niteleyicisi ve gruplama gizli dosyaları açar)")
        tokens = shlex.split(seg)
        skip = exclusion_values(tokens)
        if any(_gb().env_token(t) for n, t in enumerate(tokens) if n not in skip) and not is_nightshift_env(tokens):
            raise _gb().Deny(".env değeri okunmaz ve elle yazılmaz: anahtar adları, dolu/boş ve eksikler için nightshift env keys | nightshift env check")
        core = _gb().unwrap(list(tokens))
        grep = bool(core) and os.path.basename(core[0]) in ("grep", "egrep", "fgrep")
        # kabuk {a,b}'yi argümana açar (--include=*.{py,env}); rg glob'u kendisi açar, ham hâli denetlenir
        expanded = [y for t in core for y in _gb().braces(t)] if grep else core
        leak = recursive_env_leak(expanded, None if moved else cwd)
        if leak:
            raise _gb().Deny(leak)
        for head in _gb().command_heads(core) if core else []:   # timeout 5 bash -c, uv run sh -c, find -exec sh -c
            if os.path.basename(head[0]) in _gb().SHELLS:
                text = shell_text(head)
                if text is not None:
                    env_guard(_gb().split_segments(text), None if moved else cwd)
        moved = moved or (bool(core) and core[0] in ("cd", "pushd", "popd"))




def is_nightshift_env(tokens: list[str]) -> bool:
    t = [x for x in tokens if not x.startswith("python")]
    return len(t) > 1 and (t[0] in _gb().NAMES or os.path.basename(t[0]) in _gb().NAMES) and t[1] == "env"


def check_git_write(tokens: list[str]) -> None:
    """Yazar ve deployer: git yalnız iş worktree'sinde; push ve uzak işlemler kapalı."""
    rest = tokens[1:]
    while rest and rest[0].startswith("-"):   # genel seçenekler: -C <yol>, -c <ayar>, --git-dir=..., --work-tree ...
        opt = rest[0]
        if opt in ("-C", "--git-dir", "--work-tree") or opt.startswith(("--git-dir=", "--work-tree=")):
            target = opt.split("=", 1)[1] if "=" in opt else (rest[1] if len(rest) > 1 else "")
            if not re.search(r"-wt/W-\d{4}(/|$)", target):
                raise _gb().Deny(f"git {opt.split('=')[0]} yalnız iş worktree'sine (…-wt/W-xxxx); ana checkout'a ve başka depoya yazma yazara kapalı")
        rest = rest[1:] if "=" in opt or opt not in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else rest[2:]
    if rest and rest[0] in ("push", "remote", "send-email", "request-pull", "fetch", "pull", "clone", "submodule"):
        raise _gb().Deny(f"git {rest[0]} kapalı; dışa açık işlem ana oturumun ve kullanıcının")


def check_compose(tokens: list[str]) -> None:
    """docker yalnız 'docker compose [-f ...] [--env-file ...] config --quiet': dosyayı doğrular, hiçbir şey basmaz ve
    başlatmaz. Container başlatmak deployer'a kapalı: compose dosyasını kendisi yazdığından bu kod koşturmak olurdu."""
    if len(tokens) < 2 or tokens[1] != "compose":
        raise _gb().Deny("docker yalnız 'docker compose ... config --quiet' ile (run, exec, push, login, context ve uzak host kapalı)")
    i = 2
    while i < len(tokens) and tokens[i].startswith("-"):
        name, eq, _ = tokens[i].partition("=")
        if name not in _gb().COMPOSE_VALUE_OPTS:
            raise _gb().Deny(f"docker compose {name} seçeneği deployer'a kapalı")
        i += 1 if eq else 2
    if i >= len(tokens) or tokens[i] != "config":
        raise _gb().Deny("docker compose yalnız 'config --quiet' (doğrulama); container başlatmak, kurmak ve çekmek kullanıcının ya da tester'ın")
    rest = tokens[i + 1:]
    if not {"-q", "--quiet"} & set(rest):
        raise _gb().Deny("docker compose config yalnız --quiet ile (çıktı .env değerlerini açar)")
    if any(r not in ("-q", "--quiet", "--no-interpolate", "--no-normalize", "--no-path-resolution", "--no-consistency") for r in rest):
        raise _gb().Deny("docker compose config yalnız --quiet (ve --no-interpolate gibi doğrulama bayrakları) alır")

