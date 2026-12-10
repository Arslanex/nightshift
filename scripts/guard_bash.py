#!/usr/bin/env python3
"""PreToolUse(Bash) koruması: crew:tester ve crew:reviewer yalnız izin listesindeki komutları koşar.

Girdi stdin'de hook JSON'u. Engel: çıkış kodu 2 + stderr gerekçe. Ayrıştıramazsa engeller.
crew:writer için yalnız iş yaşam döngüsü komutları (open/close/approve/...) engellenir.
crew:deployer okur ve dağıtım dosyalarını yalnız statik doğrular (docker compose config --quiet, shellcheck, cloudflared
ingress validate); container başlatamaz, sunucuya, ağa, sırlara ve uzak docker'a erişemez.
Alt ajan olmayan çağrılara (ana oturum) karışmaz. Test: python3 guard_bash.py --self-test
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import re
import fnmatch
import shlex
import sys
from pathlib import Path

READONLY = {"grep", "rg", "cat", "ls", "find", "head", "tail", "wc", "pwd", "cd", "echo"}   # echo: çıkış kodunu görmek için ($? ; $( ) ve yönlendirme ayrıca engellenir)
GIT_READ = {"status", "diff", "log", "show", "rev-parse", "ls-files", "ls-tree", "blame", "cat-file", "describe",
            "merge-base", "shortlog", "name-rev", "rev-list", "for-each-ref", "branch", "worktree"}
BRANCH_LIST_FLAGS = {"-a", "-r", "-v", "-vv", "--list", "--show-current", "--all", "--remotes", "--contains", "--merged", "--no-merged"}
CREW_READ = {"report", "beat", "block", "status", "show", "scope", "area", "next", "gate"}
CREW_WRITER_DENIED = {"open", "claim", "round", "approve", "reject", "close", "cancel", "take", "archive", "rescope"}
PLAN_READ = {"", "tasks", "show", "check"}   # crew plan alt komutları: bunlar dışındakiler (init, phase, add, approve, drop) ana oturumun
LAYOUT_READ = {"check", "audit", "anchor", "flow", "flow-diff", "verify", "plan", "impact", "draft", "api", "find", "errors", "packages"}   # tester/reviewer: yalnız okuyan alt komutlar
ISSUE_AGENT = {"draft", "list"}   # alt ajan crew'un kendi engeli için yalnız taslak yazar; göstermek ve göndermek ana oturumun (kullanıcı onayıyla)
DISCOVER_READ = {"", "questions", "group", "files"}   # keşif notlarını okumak; run/answer/report/finalize ana oturumun
LAYOUT_WRITER = LAYOUT_READ | {"scaffold"}                     # taban listesi ve init insan/ana oturum işidir
FIND_DENIED = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
SAFE_REDIRECTS = re.compile(r"\s*\d?>\s*/dev/null|\s*2>&1|\s*&>\s*/dev/null")


class Deny(Exception):
    pass


LAYOUT_DEPLOYER = LAYOUT_READ | {"deploy"}
DEPLOY_LINTERS = {"shellcheck", "actionlint", "hadolint", "yamllint"}   # yalnız dosya argümanıyla (seçenek program koşturabilir)
COMPOSE_VALUE_OPTS = {"-f", "--file", "--env-file", "--profile", "--ansi", "--progress"}
GIT_DEPLOYER = {"status", "diff", "log", "show", "add", "commit", "rev-parse", "ls-files", "mv"}
GIT_DENY_ARGS = ("--output", "--ext-diff", "--exec", "--upload-pack", "--receive-pack", "-o")
SECRET_FILE = re.compile(r"^\.env(\..+)?$", re.I)
SECRET_OK = (".example", ".sample", ".template")
SECRET_DIRS = {".ssh", ".aws", ".docker", ".gnupg", ".kube", ".config", ".netrc", ".npmrc", ".pypirc", ".git-credentials",
               ".azure", ".gcloud", "credentials", ".password-store"}
CREW_BIN = (Path(__file__).resolve().parent.parent / "bin" / "crew")


def load_crew():
    path = Path(__file__).resolve().parent.parent / "bin" / "crew"
    loader = importlib.machinery.SourceFileLoader("crew_lib", str(path))
    spec = importlib.util.spec_from_loader("crew_lib", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def split_segments(command: str) -> list[str]:
    """Tırnak dışında ; | & newline ile böler. Tırnak dışı > < , `$(` , `<<` ve tek & engellenir."""
    command = SAFE_REDIRECTS.sub(" ", command)
    segments, cur, quote, i = [], "", "", 0
    while i < len(command):
        ch, nxt = command[i], command[i + 1] if i + 1 < len(command) else ""
        if ch == "\\" and quote != "'":
            cur += ch + nxt
            i += 2
            continue
        if quote == "'":
            quote = "" if ch == "'" else quote
        elif quote == '"':
            if ch == '"':
                quote = ""
            elif ch == "`" or (ch == "$" and nxt == "("):
                raise Deny("komut değiştirme ($(...) ya da ``) engelli" + HINT)
        elif ch == "$" and nxt in "'\"":
            raise Deny("$'...' ve $\"...\" tırnakları engelli")
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (not cur or cur[-1].isspace()):
            raise Deny("yorum (#) engelli: kabuk ve koruma satırı farklı okur")
        elif ch == "`" or (ch == "$" and nxt in "(" ) or (ch == "$" and nxt == "{"):
            raise Deny("komut değiştirme ya da değişken genişletme engelli" + HINT)
        elif ch == ">" or (ch == "<" and nxt in "<("):
            raise Deny("yönlendirme, heredoc ve süreç değiştirme engelli" + HINT)
        elif ch == "<":
            raise Deny("girdi yönlendirmesi engelli")
        elif ch in ";\n|" or (ch == "&" and nxt == "&"):
            segments.append(cur)
            cur = ""
            i += 2 if (ch in "|&" and nxt == ch) else 1
            continue
        elif ch == "&":
            raise Deny("arka plan çalıştırma (&) engelli")
        cur += ch
        i += 1
    if quote:
        raise Deny("kapanmamış tırnak")
    segments.append(cur)
    return [s.strip() for s in segments if s.strip()]


def project_commands(project_dir: str | None) -> set[str]:
    """ownership.yaml'daki test ve lint komutlarının her bir segmenti."""
    if not project_dir:
        return set()
    crew = load_crew()
    allowed: set[str] = set()
    for row in ((crew.Project(Path(project_dir)).ownership().get("areas")) or {}).values():
        for key in ("test", "lint"):
            for cmd in row.get(key) or []:
                for seg in split_segments(str(cmd)):
                    allowed.add(" ".join(shlex.split(seg)))
    return allowed


WRAPPERS = {"env", "command", "exec", "nohup", "time", "builtin", "nice", "sudo", "xargs"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
STATE = (".claude/work", ".claude/plan", ".claude/discover", ".claude/crew", "arch/decisions.yaml", "arch/product.md", "arch/baseline.json")


def unwrap(tokens: list[str]) -> list[str]:
    """Sarmalayıcıları (env, command, xargs, python .../crew, /yol/crew) soyar: asıl komut başa gelir.
    Yazarın crew yasakları çıplak 'crew' sözcüğüne bağlı kalmasın diye."""
    while tokens:
        name = os.path.basename(tokens[0])
        if "=" in tokens[0] and not tokens[0].startswith(("-", "=")):
            tokens = tokens[1:]
        elif name in WRAPPERS:
            rest = tokens[1:]
            while rest and (rest[0].startswith("-") or ("=" in rest[0] and name == "env")):
                rest = rest[1:]
            tokens = rest
        elif re.fullmatch(r"python[\d.]*", name):
            script = next((t for t in tokens[1:] if not t.startswith("-")), "")
            if os.path.basename(script) != "crew":
                break
            tokens = ["crew"] + tokens[tokens.index(script) + 1:]
        elif name == "crew":
            return ["crew"] + tokens[1:]
        else:
            break
    return tokens


def subcommand(tokens: list[str], start: int) -> str:
    """Alt komut: seçenekleri ve değerlerini (--who x) atlayarak ilk sözcük. `crew plan --who x approve` da approve'dur."""
    i = start
    while i < len(tokens) and tokens[i].startswith("-"):
        i += 1 if "=" in tokens[i] else 2
    return tokens[i] if i < len(tokens) else ""


def is_secret(token: str) -> bool:
    """Sır dosyasına ya da kimlik klasörüne değen argüman: .env, .ENV, .env.production, HEAD:.env, -f.env, --x=.env,
    ~/.ssh/..., ve nokta ile başlayan glob (.e*, .en?). Örnek dosyalar (.env.example) serbest."""
    values = {token, token.split("=", 1)[-1], token.split(":", 1)[-1]}
    if token.startswith("-") and not token.startswith("--") and len(token) > 2:
        values.add(token[2:])   # bitişik kısa seçenek değeri: -f.env
    for v in values:
        v = v.rstrip("/")
        if v.startswith("~"):
            return True
        parts = [x for x in v.replace("\\", "/").split("/") if x]
        if {x.lower() for x in parts} & SECRET_DIRS:
            return True
        name = parts[-1] if parts else ""
        if SECRET_FILE.match(name) and not name.lower().endswith(SECRET_OK):
            return True
        if name.startswith(".") and any(c in name for c in "*?["):
            return True
    return False


def env_token(token: str) -> bool:
    """Argüman bir .env dosyasını gösteriyor (örnekler hariç): değeri okunmaz, crew env adları ve dolu/boş bilgisini verir."""
    for v in {token, token.split("=", 1)[-1], token.split(":", 1)[-1], token[2:] if token[:1] == "-" and token[1:2] != "-" else token}:
        if re.search(r"\{[^{}]*\.\.[^{}]*\}", v):
            return True   # aralık açılımı ({n..n}, {a..z}) her harfi üretebilir; ajanın buna ihtiyacı yok
        size = 1
        for g in re.findall(r"\{([^{}]*,[^{}]*)\}", v):
            size *= g.count(",") + 1
        if size > 256 or v.count("{") > 16:
            return True   # açılımı çok büyük: üretmeden reddet (bellek ve süre)
        for x in braces(v):   # açılım bütün argümana: {./.env,x} yol parçası taşır
            if re.search(r"\{[^{}]*,[^{}]*\}", x):
                return True   # açılım sınırı aşıldı ({,}{,}{,}{,}{,}.{env,x}): içeriği bilinmiyor, güvenli yön
            if env_name(x.rstrip("/").replace("\\", "/").rsplit("/", 1)[-1]):
                return True
    return False


def braces(name: str, depth: int = 0) -> list[str]:
    """Kabuğun süslü parantez açılımı (.{env,x} -> .env, .x); iç içe ve çok gruplu da açılır, sınırlı."""
    m = re.search(r"\{([^{}]*,[^{}]*)\}", name)
    if not m or depth > 4:
        return [name]
    return [y for x in m.group(1).split(",") for y in braces(name[:m.start()] + x + name[m.end():], depth + 1)]


def env_name(name: str) -> bool:
    """Ad .env dosyası ya da ona açılabilecek bir glob mu. Kabukta *, ? ve [..] baştaki noktayla eşleşmez:
    yalnız literal noktayla başlayan glob'a bakılır; ilk meta karaktere kadarki önek .env ile uyuşuyorsa reddedilir
    (.env*, .en?, .[e]nv, .*, .e*.staging). `ls src/*`, `cat *` serbesttir."""
    if SECRET_FILE.match(name) and not name.lower().endswith(SECRET_OK + (".dist",)):
        return True
    if not name.startswith(".") or not any(c in name for c in "*?["):
        return False
    prefix = re.split(r"[*?\[]", name, maxsplit=1)[0]
    if not (".env".startswith(prefix) or prefix.startswith(".env")):
        return False
    return not any(name.lower().endswith(ok) for ok in SECRET_OK + (".dist",))


ENV_NAMES = (".env", ".env.local", ".env.production", ".env.staging", ".env.development", ".env.dev", ".env.test",
             ".env.prod", ".env.ci", ".env.docker", ".env.bak", ".env.backup", ".env.old")
CODE_EXT = {"py", "pyi", "ts", "tsx", "js", "jsx", "mjs", "cjs", "json", "yaml", "yml", "md", "toml", "txt", "sql", "html",
            "css", "scss", "sh", "cfg", "ini", "lock", "vue", "svelte", "go", "rs", "java", "kt", "rb", "php"}


def _values(tokens: list[str], *names: str) -> list[str]:
    """--ad=değer, --ad değer ve kısa -X değer / -Xdeğer biçimlerindeki değerler (sırayla)."""
    out = []
    for i, t in enumerate(tokens):
        for n in names:
            if t == n and i + 1 < len(tokens):
                out.append(tokens[i + 1])
            elif n.startswith("--") and t.startswith(n + "="):
                out.append(t[len(n) + 1:])
            elif not n.startswith("--") and t.startswith(n) and len(t) > len(n):
                out.append(t[len(n):])
    return out


def _candidates(patterns: list[str]) -> list[str]:
    """Denetlenecek sır adları: bilinen .env adları ve desenin kuyruğundan türeyen .env.<ek> (kod uzantıları hariç)."""
    out = list(ENV_NAMES)
    for x in patterns:
        m = re.search(r"\.([A-Za-z0-9_-]+)$", x)
        if m and m.group(1).lower() not in CODE_EXT:
            out.append(".env." + m.group(1))
    return out


def _excludes_all_env(pattern: str) -> bool:
    """Dışlama deseni her .env* adını kapsıyor mu: yalnız '.env*', '.en*', '.e*', '.*' biçimi (önek + tek *)."""
    return pattern.endswith("*") and not any(c in pattern[:-1] for c in "*?[{") and ".env".startswith(pattern[:-1])


GREP_VALUE = {"-e", "-f", "-A", "-B", "-C", "-m", "-d", "-D", "--regexp", "--file", "--max-count",
              "--after-context", "--before-context", "--directories", "--devices", "--label"}   # --color/--context değerini yalnız = ile alır


def _grep_paths(args: list[str]) -> list[str]:
    """grep'in yol argümanları: seçenek ve değerleri atılır; -e yoksa ilk serbest argüman desendir."""
    free, skip = [], False
    for t in args:
        if skip:
            skip = False
            continue
        if t == "--":
            continue
        if t.startswith("-") and t != "-":
            skip = t in GREP_VALUE
            continue
        free.append(t)
    # desen -e/-f ile verildiyse (kısa kümede de: -ne, -nf) konumsal desen yoktur; hepsi yoldur
    given = any(t.startswith(("--regexp", "--file=")) or t == "--file" or (t.startswith("-") and not t.startswith("--") and
                re.search(r"[ef]", t.lstrip("-").split("A")[0].split("B")[0].split("C")[0].split("m")[0])) for t in args)
    return free if given else free[1:]


SAFE_GREP_SHORT = set("nicvlLqshHowxEFGPbuUTZaIz")   # özyineleme, gizli dosya ya da dizin seçeneği olmayan kısa bayraklar
SAFE_GREP_LONG = ("--line-number", "--ignore-case", "--no-ignore-case", "--count", "--files-with-matches",
                  "--files-without-match", "--only-matching", "--with-filename", "--no-filename", "--word-regexp",
                  "--line-regexp", "--invert-match", "--extended-regexp", "--fixed-strings", "--basic-regexp",
                  "--perl-regexp", "--quiet", "--silent", "--max-count", "--after-context", "--before-context",
                  "--context", "--regexp", "--file", "--color", "--colour", "--include", "--exclude", "--byte-offset",
                  "--text", "--binary-files", "--null", "--label")


def _safe_grep_short(cluster: str) -> bool:
    """-nA3, -in gibi küme yalnız güvenli bayraklardan mı oluşuyor; değer alan harften (A B C m e f) sonrası değerdir."""
    for ch in cluster[1:]:
        if ch in "ABCmef":
            return True
        if ch not in SAFE_GREP_SHORT:
            return False
    return True


RG_VALUE = set("ABCmMefjEtTrg")   # rg'de değer alan kısa bayraklar (kümede kalan ya da sonraki token değerdir)


def rg_globs(args: list[str]) -> list[str]:
    """rg'nin glob'ları sırayla: -g X, -gX, --glob=X, --iglob X ve kümenin sonundaki g (-ig X, -Sg'*')."""
    out, i = [], 0
    while i < len(args):
        t = args[i]
        if t in ("--glob", "--iglob"):
            out.append(args[i + 1] if i + 1 < len(args) else "")
            i += 2
            continue
        if t.startswith(("--glob=", "--iglob=")):
            out.append(t.split("=", 1)[1])
        elif t.startswith("-") and not t.startswith("--") and len(t) > 1:
            for k, ch in enumerate(t[1:], 1):
                if ch in RG_VALUE:
                    value = t[k + 1:]
                    if not value:
                        value = args[i + 1] if i + 1 < len(args) else ""
                        i += 1
                    if ch == "g":
                        out.append(value)
                    break
        i += 1
    return out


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
        dirs = [x for x in _grep_paths(args) if x != "-" and (any(c in x for c in "*?[{") or
                (cwd is None and not os.path.isabs(x)) or not os.path.isfile(os.path.join(cwd or "/", x)))]
        recursive = bool(dirs) or any(not _safe_grep_short(t) for t in shorts) \
            or any(not t.startswith(SAFE_GREP_LONG) for t in longs)
        if not recursive:
            return ""
        if any(t == "--include" or t == "--exclude" or (t.startswith(("--inc", "--exc")) and not t.startswith(("--include=", "--exclude=")))
               for t in args):
            return "grep -r: --include/--exclude yalnız bitişik yazılır (--include='*.py', --exclude='.env*')"
        includes = [t[len("--include="):] for t in args if t.startswith("--include=")]
        excludes = [t[len("--exclude="):] for t in args if t.startswith("--exclude=")]
        if includes:   # beyaz liste: yalnız *.<kod uzantısı>
            if all(re.fullmatch(r"\*\.[A-Za-z0-9]+", x) and x[2:].lower() in CODE_EXT for x in includes):
                return ""
        elif any(_excludes_all_env(x) for x in excludes):
            return ""
        return "grep -r .env dosyasını da okur: --exclude='.env*' ekle ya da --include ile dosya türünü sınırla"
    if cmd == "rg":
        us = sum(t.count("u") for t in shorts) + sum(1 for t in longs if t.startswith("--unr"))
        hidden = any(t.startswith("--hid") for t in longs) or any("." in t for t in shorts) or us >= 2
        globs = rg_globs(args)
        risky = [g for g in globs if not g.startswith("!") and not
                 (re.fullmatch(r"\*\.[A-Za-z0-9]+", g) and g[2:].lower() in CODE_EXT)]   # pozitif glob gizli süzgeci aşar
        loose = any(t.startswith(("--ig", "--glob-c", "--type-a")) for t in longs)
        if (hidden or risky or loose) and not (globs and globs[-1].startswith("!") and _excludes_all_env(globs[-1][1:])):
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
                raise Deny(f"kabuk seçeneği tanınmıyor ({t}): komutu doğrudan yaz")
            i += 1
            continue
        if t[:1] in "-+" and len(t) > 1:
            if not re.fullmatch(r"[-+][A-Za-z]+", t):
                raise Deny(f"kabuk bayrağı okunamadı ({t}): komutu doğrudan yaz")
            letters = t[1:]
            if "s" in letters:
                raise Deny("kabuğa stdin'den betik verilmez (-s): komutu doğrudan yaz")
            command_mode = command_mode or "c" in letters
            i += 1 + sum(1 for ch in letters if ch in "oO")   # -euo pipefail: her o/O bir değer tüketir
            continue
        break
    rest = tokens[i:]
    if command_mode:
        if not rest:
            raise Deny("kabuk -c metni bulunamadı")
        return rest[0]
    if not rest:
        raise Deny("kabuğa stdin'den betik verilmez (echo ... | bash): komutu doğrudan yaz")
    return None


def env_guard(segments: list[str], cwd: str | None) -> None:
    """.env içeriğine giden her yol: adı ya da glob'u, özyinelemeli arama, zsh parantezi; bash -c/sh -c metnine de iner.
    cd/pushd (sarmalayıcı ardında da) sonrası göreli yollar çözülemez sayılır."""
    moved = cwd is None
    for seg in segments:
        if unquoted_paren(seg):
            raise Deny("tırnak dışı parantez engelli (zsh'te glob niteleyicisi ve gruplama gizli dosyaları açar)")
        tokens = shlex.split(seg)
        skip = exclusion_values(tokens)
        if any(env_token(t) for n, t in enumerate(tokens) if n not in skip) and not is_crew_env(tokens):
            raise Deny(".env değeri okunmaz ve elle yazılmaz: anahtar adları, dolu/boş ve eksikler için crew env keys | crew env check")
        core = unwrap(list(tokens))
        grep = bool(core) and os.path.basename(core[0]) in ("grep", "egrep", "fgrep")
        # kabuk {a,b}'yi argümana açar (--include=*.{py,env}); rg glob'u kendisi açar, ham hâli denetlenir
        expanded = [y for t in core for y in braces(t)] if grep else core
        leak = recursive_env_leak(expanded, None if moved else cwd)
        if leak:
            raise Deny(leak)
        for head in command_heads(core) if core else []:   # timeout 5 bash -c, uv run sh -c, find -exec sh -c
            if os.path.basename(head[0]) in SHELLS:
                text = shell_text(head)
                if text is not None:
                    env_guard(split_segments(text), None if moved else cwd)
        moved = moved or (bool(core) and core[0] in ("cd", "pushd", "popd"))




def is_crew_env(tokens: list[str]) -> bool:
    t = [x for x in tokens if not x.startswith("python")]
    return len(t) > 1 and (t[0] == "crew" or os.path.basename(t[0]) == "crew") and t[1] == "env"


def check_git_write(tokens: list[str]) -> None:
    """Yazar ve deployer: git yalnız iş worktree'sinde; push ve uzak işlemler kapalı."""
    rest = tokens[1:]
    while rest and rest[0].startswith("-"):   # genel seçenekler: -C <yol>, -c <ayar>, --git-dir=..., --work-tree ...
        opt = rest[0]
        if opt in ("-C", "--git-dir", "--work-tree") or opt.startswith(("--git-dir=", "--work-tree=")):
            target = opt.split("=", 1)[1] if "=" in opt else (rest[1] if len(rest) > 1 else "")
            if not re.search(r"-wt/W-\d{4}(/|$)", target):
                raise Deny(f"git {opt.split('=')[0]} yalnız iş worktree'sine (…-wt/W-xxxx); ana checkout'a ve başka depoya yazma yazara kapalı")
        rest = rest[1:] if "=" in opt or opt not in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else rest[2:]
    if rest and rest[0] in ("push", "remote", "send-email", "request-pull", "fetch", "pull", "clone", "submodule"):
        raise Deny(f"git {rest[0]} kapalı; dışa açık işlem ana oturumun ve kullanıcının")


def check_compose(tokens: list[str]) -> None:
    """docker yalnız 'docker compose [-f ...] [--env-file ...] config --quiet': dosyayı doğrular, hiçbir şey basmaz ve
    başlatmaz. Container başlatmak deployer'a kapalı: compose dosyasını kendisi yazdığından bu kod koşturmak olurdu."""
    if len(tokens) < 2 or tokens[1] != "compose":
        raise Deny("docker yalnız 'docker compose ... config --quiet' ile (run, exec, push, login, context ve uzak host kapalı)")
    i = 2
    while i < len(tokens) and tokens[i].startswith("-"):
        name, eq, _ = tokens[i].partition("=")
        if name not in COMPOSE_VALUE_OPTS:
            raise Deny(f"docker compose {name} seçeneği deployer'a kapalı")
        i += 1 if eq else 2
    if i >= len(tokens) or tokens[i] != "config":
        raise Deny("docker compose yalnız 'config --quiet' (doğrulama); container başlatmak, kurmak ve çekmek kullanıcının ya da tester'ın")
    rest = tokens[i + 1:]
    if not {"-q", "--quiet"} & set(rest):
        raise Deny("docker compose config yalnız --quiet ile (çıktı .env değerlerini açar)")
    if any(r not in ("-q", "--quiet", "--no-interpolate", "--no-normalize", "--no-path-resolution", "--no-consistency") for r in rest):
        raise Deny("docker compose config yalnız --quiet (ve --no-interpolate gibi doğrulama bayrakları) alır")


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
            raise Deny(f"yol {token!r}: ~, {{}} ve $ deployer'da kapalı")
        full = os.path.normpath(token if os.path.isabs(token) else os.path.join(self.cwd, token))
        if self.wt is None:
            m = WT.match(full)
            if not m:
                raise Deny(f"{token}: deployer yalnız iş worktree'sinin (…-wt/W-xxxx) içini okur; önce cd <worktree> ya da mutlak yol")
            self.wt = m.group(1)
        if not (full == self.wt or full.startswith(self.wt + "/")):
            raise Deny(f"{token}: iş worktree'sinin ({self.wt}) dışında")
        probe = full[:GLOB.search(full).start()] if GLOB.search(full) else full
        probe = probe if not GLOB.search(full) else os.path.dirname(probe) or "/"
        real, realwt = os.path.realpath(probe), os.path.realpath(self.wt)
        if not (real == realwt or real.startswith(realwt + "/")):
            raise Deny(f"{token}: bağ worktree dışına çıkıyor")
        if is_secret(full):
            raise Deny(f"{token}: sır dosyası")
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
        raise Deny("git deployer'da yalnız 'git -C <worktree> <komut>' biçiminde")
    target = ctx.path(tokens[2])
    if target != ctx.wt:
        raise Deny("git -C iş worktree'sinin kendisi olmalı")
    sub, args = tokens[3], tokens[4:]
    if sub not in GIT_DEPLOYER:
        raise Deny(f"git {sub} deployer'a kapalı (izinli: {', '.join(sorted(GIT_DEPLOYER))})")
    if any(a.startswith(GIT_DENY_ARGS + ("--no-index", "-F", "--file", "-O", "--template", "--pathspec-from-file")) for a in args):
        raise Deny("git dosya okuyan/yazan ya da komut koşturan seçeneği kapalı (--output, --no-index, -F, -O, --ext-diff, --exec)")
    free = {i + 1 for i, a in enumerate(args) if a in ("-m", "--message")}   # commit iletisi serbest yazıdır
    if any(is_secret(a) for i, a in enumerate(args) if i not in free and not a.startswith(("-m", "--message="))):
        raise Deny(".env ve kimlik dosyaları deployer'a kapalı")
    if sub == "mv":
        paths = [os.path.relpath(ctx.path(os.path.join(ctx.wt, a) if not os.path.isabs(a) else a), ctx.wt)
                 for a in args if not a.startswith("-")]
        seed_move = len(paths) == 2 and is_seed(paths[0], "deploy/") and is_seed(paths[1], "")   # P5: deploy/seed -> kökteki seed/
        for rel in paths:
            if not seed_move and not deploy_kind(rel):
                raise Deny(f"git mv yalnız dağıtım dosyaları arasında: {rel}")


def is_seed(rel: str, prefix: str) -> bool:
    return rel == prefix + "seed" or rel.startswith(prefix + "seed/")


def check_mkdir_deployer(tokens: list[str], ctx: Ctx) -> None:
    """crew layout deploy taşımalarının hedef klasörü: yalnız 'mkdir -p', yalnız deploy/, .github/workflows/ ya da seed/ altında."""
    if len(tokens) < 3 or tokens[1] != "-p" or any(t.startswith("-") for t in tokens[2:]):
        raise Deny("mkdir yalnız 'mkdir -p <klasör>' biçiminde")
    for tok in tokens[2:]:
        rel = os.path.relpath(ctx.path(tok), ctx.wt)
        if not (rel.startswith("deploy/") or rel.startswith(".github/workflows") or is_seed(rel, "")):
            raise Deny(f"mkdir yalnız dağıtım klasörleri için (deploy/, .github/workflows/, seed/): {tok}")


def deploy_kind(rel: str) -> bool:
    loader = importlib.machinery.SourceFileLoader("crew_deploymap", str(Path(__file__).resolve().parent / "deploymap.py"))
    spec = importlib.util.spec_from_loader("crew_deploymap", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod.is_deploy_file(rel)


def check_crew_path(tokens: list[str]) -> list[str] | None:
    """crew çağrısı yalnız çıplak 'crew' ya da eklentinin kendi bin/crew dosyasıyla; aynı adlı başka dosya koşturulmaz."""
    head = tokens[0]
    if head == "crew":
        return tokens
    if os.path.basename(head) == "crew":
        if Path(head).resolve() != CREW_BIN.resolve():
            raise Deny("yalnız eklentinin crew komutu koşar")
        return ["crew"] + tokens[1:]
    if re.fullmatch(r"python[\d.]*", os.path.basename(head)):
        if len(tokens) < 2 or tokens[1].startswith("-") or Path(tokens[1]).resolve() != CREW_BIN.resolve():
            raise Deny("python deployer'a kapalı (yalnız eklentinin bin/crew dosyası: python3 <eklenti>/bin/crew ...)")
        return ["crew"] + tokens[2:]
    return None


def _prefix_of(tok: str, full: str) -> bool:
    name = tok.split("=", 1)[0]
    return len(name) >= 3 and full.startswith(name)


def check_report(tokens: list[str], role: str) -> None:
    """crew report: tek --role, o da rolün kendi yuvası (kısaltmalar da sayılır; komut kısaltmayı zaten reddeder)."""
    given = []
    for i, t in enumerate(tokens):
        if _prefix_of(t, "--role"):
            given.append(t.split("=", 1)[1] if "=" in t else (tokens[i + 1] if i + 1 < len(tokens) else ""))
    if len(given) != 1 or given[0] != role:
        raise Deny(f"crew report tek bir --role {role} ile (verilen: {', '.join(given) or '?'})")


def baseline_read_only(args: list[str]) -> bool:
    """crew layout baseline --list yazmaz (check'in özeti onu önerir); yazan biçim (bayraksız ya da --accept-growth) kapalı kalır.
    argparse kısaltmaları da sayılır: --l / --li… listeler, --a… büyütür."""
    flags = [a for a in args if a.startswith("--")]
    return any("--list".startswith(a) and len(a) >= 3 for a in flags) and not any(a.startswith("--a") for a in flags) \
        and all(a.startswith("--") for a in args)


def check_deployer(tokens: list[str], ctx: Ctx) -> None:
    cmd = tokens[0]
    if "=" in cmd and not cmd.startswith(("-", "=")):
        raise Deny(f"ortam değişkeni atamalı komut engelli: {cmd}")
    crew = check_crew_path(tokens)
    if crew is not None:   # crew dosya okumaz; not ve soru metni serbest yazıdır
        sub = crew[1] if len(crew) > 1 else ""
        if sub == "layout":
            lsub = crew[2] if len(crew) > 2 else ""
            if lsub == "baseline" and baseline_read_only(crew[3:]):
                return
            if lsub not in LAYOUT_DEPLOYER:
                raise Deny(f"crew layout {lsub or '?'} deployer'a kapalı (izinli: {', '.join(sorted(LAYOUT_DEPLOYER))})")
            if lsub == "audit" and any(t.startswith("--w") for t in crew[3:]):
                raise Deny("crew layout audit --write-tests yalnız ana oturum")
            if lsub == "draft" and any(t.startswith("--s") for t in crew[3:]):
                raise Deny("crew layout draft --sync akış dosyasına yazar; yalnız yazar")
            return
        if sub == "report":
            check_report(crew, "writer")
            if any(_prefix_of(t, "--verdict") or _prefix_of(t, "--gate") for t in crew):
                raise Deny("deployer yalnız yazar raporu bağlar (--verdict ve --gate kapalı)")
            return
        if sub == "issue":
            if subcommand(crew, 2) not in ISSUE_AGENT:
                raise Deny("crew issue yalnız taslak (draft) ve liste (list); göndermek ana oturumun")
            return
        if sub in ("plan", "discover"):
            s2 = subcommand(crew, 2)
            if s2 not in (PLAN_READ if sub == "plan" else DISCOVER_READ):
                raise Deny(f"crew {sub} {s2} yalnız ana oturumun")
            return
        if sub not in CREW_READ | {"flag"}:
            raise Deny(f"crew {sub or '?'} deployer'a kapalı")
        return
    if cmd == "git":
        check_git_deployer(tokens, ctx)
        return
    if cmd == "mkdir":
        check_mkdir_deployer(tokens, ctx)
        return
    if cmd == "cd":
        if len(tokens) != 2:
            raise Deny("cd <worktree içi klasör>")
        ctx.cwd = ctx.path(tokens[1])
        return
    if cmd == "pwd":
        return
    if cmd == "docker":
        check_compose(tokens)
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
        raise Deny("cloudflared yalnız 'tunnel --config <dosya> ingress validate|rule <url>'")
    if os.path.basename(cmd) in ("bash", "sh"):
        if len(tokens) != 3 or tokens[1] != "-n" or tokens[2].startswith(("-", "+")):
            raise Deny("kabuk yalnız sözdizimi sınaması için: bash -n <tek betik> (betik koşmak kapalı)")
        ctx.path(tokens[2])
        return
    if cmd in DEPLOY_LINTERS:
        if any(t.startswith("-") for t in tokens[1:]):
            raise Deny(f"{cmd} yalnız dosya argümanıyla (seçenekler başka program koşturabilir ya da dosya izleyebilir)")
        for tok in tokens[1:]:
            ctx.path(tok)
        return
    if cmd in ("cat", "ls", "wc", "head", "tail"):
        for tok in _paths(tokens[1:], {"-n", "-c"}):
            ctx.path(tok)
        return
    if cmd == "find":
        if FIND_DENIED & set(tokens) or {"-L", "-follow", "-H"} & set(tokens):
            raise Deny("find -delete/-exec/-fprint/-L engelli")
        starts = []
        for tok in tokens[1:]:
            if tok.startswith(("-", "(", "!")):
                break
            starts.append(tok)
        if not starts:
            raise Deny("find <worktree içi klasör> ... (başlangıç yolu açıkça)")
        for tok in starts:
            ctx.path(tok)
        return
    if cmd in ("grep", "rg"):
        if cmd == "rg" and any(t.startswith(("--pre", "--hostname-bin", "--search-zip", "--follow")) or re.fullmatch(r"-[A-Za-z]*[zL][A-Za-z]*", t) for t in tokens):
            raise Deny("rg: dış program ve bağ izleme seçenekleri kapalı")
        if cmd == "grep" and any(t.startswith(("-f", "--file", "-R", "--dereference")) for t in tokens):
            raise Deny("grep -f/-R kapalı")
        value = {"-e", "-A", "-B", "-C", "-m", "-g", "--glob", "-t", "--type", "-T", "--type-not", "--max-depth", "-d", "--directories", "-E" if False else "-e"}
        rest = _paths(tokens[1:], value)
        has_e = any(t == "-e" or t.startswith("--regexp") for t in tokens)
        paths = rest if has_e else rest[1:]
        recursive = cmd == "rg" or any(t in ("--recursive", "--directories", "-d") or t.startswith("--directories") or re.fullmatch(r"-[A-Za-z]*r[A-Za-z]*", t) for t in tokens)
        if recursive and not paths:
            raise Deny(f"{cmd} aranacak yolu açıkça ver (worktree içi)")
        for tok in paths:
            ctx.path(tok)
        return
    raise Deny(f"izin listesinde olmayan komut: {cmd} (deployer okur ve doğrular; koşturmaz)")


INLINE = {   # yorumlayıcı: (satır içi kod bayrakları, değer alan kısa harfler, değer alan uzun seçenekler)
    "python": ("c", "WXQ", ()), "pypy": ("c", "WX", ()), "ipython": ("c", "", ()),
    "node": ("ep", "rC", ("--require", "--import", "--loader", "--experimental-loader", "--input-type", "--title")),
    "tsx": ("ep", "r", ("--require", "--import", "--tsconfig")), "ts-node": ("ep", "rP", ("--require", "--project")),
    "deno": ("", "", ()), "bun": ("e", "r", ("--require", "--preload")), "perl": ("eE", "IMmlx", ()),
    "ruby": ("e", "rICEx", ()), "php": ("r", "dcz", ()), "fish": ("c", "", ()), "osascript": ("e", "l", ()),
    "pwsh": ("c", "", ()), "lua": ("e", "l", ()), "luajit": ("e", "l", ()), "Rscript": ("e", "", ()),
    "R": ("e", "", ()), "julia": ("e", "LJ", ()),
}
INLINE_LONG = {"--eval", "--print", "--command", "-command"}
CODE_MODULES = {"timeit", "pdb", "code", "cProfile", "profile", "trace", "runpy", "idlelib", "IPython", "asyncio"}
INFO_FLAGS = {"--version", "-V", "-VV", "-v", "-h", "--help", "--test", "--check", "--watch", "--help-env", "--help-xoptions"}
RUNNERS = {"uv": ("run",), "poetry": ("run",), "pipx": ("run",), "npx": (), "bunx": (), "pnpm": ("dlx", "exec"),
           "npm": ("exec", "x"), "yarn": ("dlx", "exec"), "pdm": ("run",), "hatch": ("run",), "rye": ("run",)}
RUNNER_VALUE = {"--with", "--from", "--python", "-p", "--package", "--env-file", "--directory", "--project", "--group",
                "--extra", "-w", "--with-requirements", "--index", "--index-url"}
AWKS = {"awk", "gawk", "nawk", "mawk"}
GIT_C_SAFE = ("user.", "color.", "core.quotepath", "core.autocrlf", "core.safecrlf", "commit.gpgsign", "tag.gpgsign",
              "init.defaultbranch", "advice.", "log.", "diff.renames", "diff.algorithm", "merge.conflictstyle",
              "status.", "i18n.", "pull.rebase", "fetch.prune")
EXEC_ENV = re.compile(r"(?!GIT_(AUTHOR|COMMITTER)_(NAME|EMAIL|DATE)=)(GIT_\w+|PAGER|EDITOR|VISUAL|LESSOPEN|LESSCLOSE)=(?!(true|:)$)")


def _interp_key(name: str) -> str:
    if re.fullmatch(r"python[\d.]*", name):
        return "python"
    if re.fullmatch(r"pypy[\d.]*", name):
        return "pypy"
    return name


def command_heads(tokens: list[str]) -> list[list[str]]:
    """Koşulan komutlar: baştaki, koşucuların (uv run, npx, timeout N, nice -n N) ardındaki ve find -exec içindekiler."""
    out, t = [], list(tokens)
    while t:
        out.append(t)
        name = os.path.basename(t[0])
        nxt = None
        if name in RUNNERS:
            k, subs = 1, RUNNERS[name]
            while k < len(t) and t[k].startswith("-") and t[k] != "-":
                k += 2 if t[k] in RUNNER_VALUE else 1
            if subs:
                if k < len(t) and t[k] in subs:
                    k += 1
                    while k < len(t) and t[k].startswith("-") and t[k] != "-":
                        k += 2 if t[k] in RUNNER_VALUE else 1
                    nxt = t[k:]
                elif name == "npx":
                    nxt = t[k:]
            else:
                nxt = t[k:]
            if any(a in ("-c", "--call") for a in t[1:k]):   # npx -c '…', npm exec -c '…': kabuk metni
                raise Deny(f"{name} -c kabuk metni koşturur: komutu doğrudan yaz")
        elif name in ("timeout", "gtimeout"):
            k = 1
            while k < len(t) and t[k].startswith("-"):
                k += 2 if t[k] in ("-s", "--signal", "-k", "--kill-after") else 1
            nxt = t[k + 1:]
        elif name == "find":
            for k, a in enumerate(t):
                if a in ("-exec", "-execdir", "-ok", "-okdir"):
                    end = next((m for m in range(k + 1, len(t)) if t[m] in (";", "+")), len(t))
                    out.extend(command_heads(t[k + 1:end]))
        if nxt and nxt[0] in ("-", "/dev/stdin"):
            raise Deny(f"{name} - kodu stdin'den koşturur: komutu dosyadan koştur")
        t = unwrap(nxt) if nxt else []
    return out


def inline_code(head: list[str]) -> str:
    """Komut başındaki yorumlayıcı satır içi koda ya da stdin'den koda bakıyor mu; bakıyorsa açıklama (boş: sorun yok)."""
    name = os.path.basename(head[0])
    if name in AWKS:
        prog = next((a for a in head[1:] if not a.startswith("-")), "")
        if "-f" not in head and re.search(r"system|getline|\|", prog):
            return f"{name} programı komut koşturur (system/getline/|)"
        return ""
    key = _interp_key(name)
    if key not in INLINE:
        return ""
    inline, value_letters, value_long = INLINE[key]
    if key == "deno":
        return f"deno {head[1]}" if len(head) > 1 and head[1] in ("eval", "repl") else ""
    k = 1
    while k < len(head):
        a = head[k]
        if a == "--":
            k += 1
            break
        if a == "-" or not a.startswith("-"):
            break
        if a.startswith("--"):
            base = a.split("=", 1)[0]
            if base in INLINE_LONG:
                return f"{name} {base}"
            k += 2 if base in value_long and "=" not in a else 1
            continue
        if a in INLINE_LONG:
            return f"{name} {a}"
        consumed = False
        for n, ch in enumerate(a[1:], 1):
            if ch in inline:
                return f"{name} -{ch}"
            if ch in value_letters:
                consumed = n == len(a) - 1   # değer ayrı token'da
                break
            if key in ("python", "pypy") and ch == "m":
                mod = a[n + 1:] or (head[k + 1] if k + 1 < len(head) else "")
                return f"{name} -m {mod}" if mod.split(".")[0] in CODE_MODULES else ""
        k += 2 if consumed else 1
    rest = head[k:]
    informational = any((a in INFO_FLAGS and not (key in ("python", "pypy") and a == "-v")) or a.startswith("--test")
                        for a in head[1:k])   # --version, node --test; python -v ayrıntılı kiptir, stdin'i koşar
    if (not rest and not informational) or (rest and rest[0] in ("-", "/dev/stdin", "/dev/fd/0")):
        return f"{name} kodu stdin'den okur"
    return ""


def check_writer_git(t: list[str]) -> None:
    """Yazarın git'i: komut koşturan ayarlar (alias, pager, external diff, hook yolu…) kapalı; -c yalnız güvenli anahtarlar."""
    k = 1
    while k < len(t) and t[k].startswith("-"):
        opt = t[k]
        if opt in ("-c", "--config-env") or opt.startswith(("-c", "--config-env=")):
            val = opt.split("=", 1)[1] if opt.startswith("--config-env=") else (opt[2:] if opt.startswith("-c") and len(opt) > 2
                                                                                 else (t[k + 1] if k + 1 < len(t) else ""))
            if not val.lower().startswith(GIT_C_SAFE):
                raise Deny(f"git -c {val.split('=')[0]} yazara kapalı (takma ad ve komut koşturan ayarlar); izinli: user.*, color.*, core.quotepath …")
        k += 2 if opt in ("-c", "-C", "--config-env", "--git-dir", "--work-tree", "--namespace") else 1
    if k < len(t) and t[k] == "config":
        args = [a for a in t[k + 1:] if not a.startswith("-")]
        reading = any(a in ("--get", "--get-all", "--get-regexp", "--list", "-l", "--show-origin") for a in t[k + 1:]) \
            or (args[:1] == ["get"]) or (len(args) == 1 and args[0] not in ("set", "unset", "edit"))
        if not reading:
            raise Deny("git config yazmak yazara kapalı (takma ad, pager, hook yolu komut koşturabilir); okuma serbest")


def check_segment(seg: str, extra: set[str], role: str) -> None:
    tokens = shlex.split(seg)
    if not tokens:
        return
    cmd = tokens[0]
    joined = " ".join(tokens)
    if any(joined == e or joined.startswith(e + " ") for e in extra):
        return  # ownership.yaml'daki kapı komutu, ortam ataması dahil, olduğu gibi izinli (deployer test koşmaz: tester'ın)
    if role == "writer":
        tokens = unwrap(tokens)
        if not tokens:
            return
        cmd = tokens[0]
        if os.path.basename(cmd) in SHELLS:
            text = shell_text(tokens)
            if text is None:
                return  # betik dosyası koşmak: yazarın kendi worktree işi (içeriği guard görmez; bkz. docs/safety.md)
            for inner in split_segments(text):
                check_segment(inner, extra, role)
            return
        raw = shlex.split(seg)
        if any(EXEC_ENV.match(a) for a in raw[:len(raw) - len(tokens)] + raw[:1]):
            raise Deny("GIT_*, PAGER, EDITOR ataması yazara kapalı: komut koşturabilir")
        if "xargs" in [os.path.basename(a) for a in raw] and os.path.basename(cmd) in ("git", "gh", "crew"):
            raise Deny(f"xargs {os.path.basename(cmd)} yazara kapalı: alt komut stdin'den gelir, denetlenemez")
        for head in command_heads(tokens)[1:]:   # koşucu ve find -exec ardındaki komutlar
            check_segment(shlex.join(head), extra, role)
        for m, a in enumerate(raw):   # env -S 'python3 -c …', xargs -I {} sh -c '…': metin ya da komut arada kalabilir
            if a in ("-S", "--split-string") and m + 1 < len(raw) or a.startswith("--split-string="):
                check_segment(a.split("=", 1)[1] if "=" in a else raw[m + 1], extra, role)
            name = os.path.basename(a)
            if m == 0 or ("/" in a and not a.startswith(("/", "./", "../"))):   # tests/python bir yoldur, komut değil
                continue
            if name in SHELLS and any(re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", b) for b in raw[m + 1:]):
                text = shell_text(raw[m:])
                if text is not None:
                    for inner in split_segments(text):
                        check_segment(inner, extra, role)
            elif _interp_key(name) in INLINE or name in AWKS:
                why = inline_code(raw[m:])
                if why and "stdin" not in why:
                    raise Deny(f"satır içi kod yazara kapalı ({why}): kodu kapsamdaki bir dosyaya yaz ve koş")
        why = inline_code(tokens)
        if why:
            raise Deny(f"satır içi kod yazara kapalı ({why}): kodu kapsamdaki bir dosyaya yaz ve koş (diff'te görünür, inceleyici okur)")
        if cmd == "git":
            check_writer_git(tokens)
            if "rebase" in tokens and any(a.startswith("--e") or (re.match(r"-[A-Za-z]", a) and "x" in a.split("=")[0])
                                          for a in tokens[tokens.index("rebase") + 1:]):
                raise Deny("git rebase --exec komut koşturur; yazara kapalı")
            rest = tokens[1:]
            while rest and rest[0].startswith("-"):   # genel seçenekler: -C <yol>, -c <ayar>, --git-dir=..., --work-tree ...
                opt = rest[0]
                if opt in ("-C", "--git-dir", "--work-tree") or opt.startswith(("--git-dir=", "--work-tree=")):
                    target = opt.split("=", 1)[1] if "=" in opt else (rest[1] if len(rest) > 1 else "")
                    if not re.search(r"-wt/W-\d{4}(/|$)", target):
                        raise Deny(f"git {opt.split('=')[0]} yalnız iş worktree'sine (…-wt/W-xxxx); ana checkout'a ve başka depoya yazma yazara kapalı")
                rest = rest[1:] if "=" in opt or opt not in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else rest[2:]
            if rest and rest[0] in ("push", "remote", "send-email", "request-pull"):
                raise Deny(f"git {rest[0]} yazara kapalı; dışa açık işlem ana oturumun ve kullanıcının")
            if rest and rest[0] in ("tag", "switch", "fetch", "pull", "clone", "submodule", "worktree"):
                raise Deny(f"git {rest[0]} yazara kapalı: dal, etiket ve uzak depo kararı kullanıcının; commit iş dalında kalır")
            if rest and rest[0] == "checkout" and any(x in ("-b", "-B", "--orphan") for x in rest[1:]):
                raise Deny("git checkout -b yazara kapalı: dal kararı kullanıcının")
            if rest and rest[0] == "branch" and any(not x.startswith("-") or x in ("-m", "-M", "-d", "-D", "-c", "-C", "-f") for x in rest[1:]):
                raise Deny("git branch ile dal açmak, silmek ya da adlandırmak yazara kapalı: dal kararı kullanıcının")
        if cmd == "gh":
            raise Deny("gh yazara kapalı (PR, sürüm, API dışa açık işlemdir)")
        if cmd not in READONLY and cmd not in ("git", "crew") and any(m in t for t in tokens[1:] for m in STATE):
            raise Deny("iş kayıtları, plan, kararlar ve taban listesi yazara kapalı (crew komutları yazar)")
    if "=" in cmd and not cmd.startswith(("-", "=")):
        raise Deny(f"ortam değişkeni atamalı komut engelli: {cmd}")
    if cmd == "crew":
        sub = tokens[1] if len(tokens) > 1 else ""
        if sub == "layout":
            lsub = tokens[2] if len(tokens) > 2 else ""
            allowed = LAYOUT_WRITER if role == "writer" else LAYOUT_READ
            if lsub == "baseline" and baseline_read_only(tokens[3:]):
                return
            if lsub not in allowed:
                raise Deny(f"crew layout {lsub or '?'} bu role kapalı (izinli: {', '.join(sorted(allowed))})")
            if lsub == "audit" and any(t.startswith("--w") for t in tokens[3:]):   # kısaltma da (--wr) yazar
                raise Deny("crew layout audit --write-tests tüm akış dosyalarına yazar; yalnız ana oturum (insan onayıyla)")
            if lsub == "draft" and role != "writer" and any(t.startswith("--s") for t in tokens[3:]):
                raise Deny("crew layout draft --sync akış dosyasına yazar; yalnız yazar (tester ve inceleyici okur)")
            return
        if sub == "discover":
            dsub = subcommand(tokens, 2)
            if dsub not in DISCOVER_READ:
                raise Deny(f"crew discover {dsub} yalnız ana oturumun; okuma: crew discover [questions|group|files]")
            return
        if sub == "plan":
            psub = subcommand(tokens, 2)
            if psub not in PLAN_READ:
                raise Deny(f"crew plan {psub} yalnız ana oturumun (koordinatör); okuma: crew plan [tasks|show|check]")
            return
        if sub == "flag":
            if role == "tester":
                raise Deny("tester bayrak açmaz; kırmızı kapıyı raporla")
            if role == "reviewer" and "--backlog" not in tokens:
                raise Deny("reviewer yalnız crew flag <iş> <hedef> \"<neden>\" --backlog ile birikime yazar")
            return
        if sub == "env":   # okuma herkesin (değer basmaz); yazma ana oturumun (kullanıcı onayıyla)
            if subcommand(tokens, 2) not in ("", "keys", "check"):
                raise Deny("crew env set/unset yalnız ana oturumun (kullanıcı onayıyla); okuma: crew env keys | crew env check")
            return
        if sub == "issue":
            isub = subcommand(tokens, 2)
            if isub not in ISSUE_AGENT:
                raise Deny(f"crew issue {isub or '?'} yalnız ana oturumun (kullanıcıya gösterir, onayıyla gönderir); alt ajan taslak yazar: crew issue draft")
            return
        if sub == "report":  # her rol yalnız kendi raporunu yazar
            check_report(tokens, role)
            return
        if role == "writer":
            if sub in CREW_WRITER_DENIED:
                raise Deny(f"crew {sub} yazara kapalı; işi ana oturum yürütür")
            return
        if sub not in CREW_READ:
            raise Deny(f"crew {sub or '?'} bu role kapalı (izinli: {', '.join(sorted(CREW_READ))})")
        return
    if role == "writer":
        return
    if cmd == "git":
        rest = tokens[1:]
        while rest and rest[0] == "-C" and len(rest) > 1:
            rest = rest[2:]
        if not rest or rest[0].startswith("-"):
            raise Deny("git genel seçenekleri engelli (yalnız -C <yol>)")
        sub, args = rest[0], rest[1:]
        if sub not in GIT_READ:
            raise Deny(f"git {sub} yazma ya da tanınmayan komut")
        if any(a.startswith("--output") for a in args):
            raise Deny("git --output dosya yazar")
        if sub == "branch":
            flags = [x for x in args if x.startswith("-")]
            positional = [x for x in args if not x.startswith("-")]
            listing = any(f in ("--list", "--contains", "--merged", "--no-merged") for f in flags)
            if any(f not in BRANCH_LIST_FLAGS for f in flags) or (positional and not listing):
                raise Deny("git branch yalnız listeleme için")
        if sub == "worktree" and (not args or args[0] != "list"):
            raise Deny("git worktree yalnız list")
        return
    if cmd == "sed":   # yalnız satır aralığı okuma: sed -n 'A,Bp' <dosya>...; -i, w, e ve başka betik yazar ya da koşturur
        if len(tokens) >= 4 and tokens[1] == "-n" and re.fullmatch(r"\d+(,\d+)?p", tokens[2]) and not any(t.startswith("-") for t in tokens[3:]):
            return
        raise Deny("sed yalnız satır aralığı okumak için: sed -n 'A,Bp' <dosya>")
    if cmd in READONLY:
        if cmd == "find" and FIND_DENIED & set(tokens):
            raise Deny("find -delete/-exec/-fprint engelli")
        if cmd == "rg" and any(t.startswith("--pre") for t in tokens):
            raise Deny("rg --pre komut çalıştırır")
        return
    near = sorted(e for e in extra if e.split(" ", 1)[0] == cmd)
    if near:   # kapı komutu değiştirilerek koşuldu: crew'un hatası değil, komut olduğu gibi (sonuna ek yapılabilir) koşulur
        raise Deny(f"kapı komutu olduğu gibi koşulur (yalnız sonuna argüman eklenebilir): {near[0]}; araya bayrak eklenmez")
    raise Deny(f"izin listesinde olmayan komut: {cmd}")


def crew_repo_slug() -> str:
    try:
        meta = json.loads((Path(__file__).resolve().parent.parent / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        m = re.search(r"github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", str(meta.get("repository") or ""))
        return m.group(1).lower() if m else ""
    except (OSError, ValueError):
        return ""


def check_main(payload: dict) -> tuple[bool, str]:
    """Ana oturuma tek kural: crew deposuna issue ya da yorum elle açılmaz; yalnız crew issue send ile
    (temizlenmiş ve kullanıcıya gösterilmiş metin). Komutu ayrıştırmaya çalışmaz (sarmalayıcı, $(...), bash -c
    biçimleri çoktur): crew deposunun adı ve gh geçiyorsa, issue yazan bir fiil ya da issues API'si varsa engeller."""
    command = (payload.get("tool_input") or {}).get("command")
    slug = crew_repo_slug()
    if not isinstance(command, str) or not slug:
        return True, ""
    flat = re.sub(r"[\"'\\]", "", command).lower()
    if slug not in flat or not re.search(r"(?:^|[\s;&|(`/])gh(?=\s)", flat):
        return True, ""
    if re.search(r"\bissues?\b[^;&|]*?\b(?:create|new|comment|edit|reopen|transfer)\b", flat) or re.search(r"\bapi\b[^;&|]*?/issues", flat):
        return False, ("crew deposuna issue yalnız crew issue send ile açılır (metin temizlenir ve önce kullanıcıya "
                       "gösterilir): crew issue draft → crew issue show → kullanıcı onayı → crew issue send")
    return True, ""


def decide(payload: dict, project_dir: str | None = None, extra: set[str] | None = None) -> tuple[bool, str]:
    role = {"crew:tester": "tester", "crew:reviewer": "reviewer", "crew:writer": "writer",
            "crew:deployer": "deployer"}.get(str(payload.get("agent_type") or ""))
    if role is None:
        return check_main(payload)
    command = (payload.get("tool_input") or {}).get("command")
    if not isinstance(command, str) or not command.strip():
        return False, "komut okunamadı"
    try:
        extra = extra if extra is not None else project_commands(project_dir)
        ctx = Ctx(str(payload.get("cwd") or os.getcwd()))
        segments = split_segments(command)
        if role != "deployer":   # deployer yalnız worktree'yi okur (check_deployer)
            env_guard(segments, ctx.cwd)
        for seg in segments:
            if role == "deployer":
                tokens = shlex.split(seg)
                if tokens:
                    cmd = tokens[0]
                    if "=" in cmd and not cmd.startswith(("-", "=")) or os.path.basename(cmd) in WRAPPERS:
                        raise Deny(f"ortam ataması ve sarmalayıcı ({cmd}) deployer'a kapalı: komutu doğrudan yaz")
                    check_deployer(tokens, ctx)
                continue
            check_segment(seg, extra, role)
    except Deny as exc:
        msg = str(exc)
        if msg.endswith(HINT):
            msg = msg[:-len(HINT)] + hint_for(payload["agent_type"])
        return False, f"{payload['agent_type']}: {msg}"
    except ValueError as exc:
        return False, f"komut ayrıştırılamadı: {exc}"
    return True, ""


HINT = "\x00ipucu"   # ret mesajının sonuna role göre yol gösterici eklenir (decide)


def hint_for(agent: str) -> str:
    if agent in ("crew:writer", "crew:deployer"):
        return " — dosya değiştirmek için Edit/Write aracını kullan; çok satırlı commit mesajı için birden çok -m ver; testi crew gate W-xxxx test -- <yol> ile koş"
    if agent.startswith("crew:"):
        return " — okumak için Read/Grep aracını ya da sed -n 'A,Bp' <dosya> kullan; testi crew gate W-xxxx test -- <yol> ile koş"
    return ""


def self_test() -> int:
    extra = {"uv run pytest", "ruff check ."}
    cases = [
        ("crew:reviewer", "echo x > /tmp/x", False), ("crew:reviewer", "git diff --name-only", True),
        ("crew:reviewer", "git diff --name-only | wc -l", True), ("crew:reviewer", "cat $(ls)", False),
        ("crew:reviewer", "git commit -m x", False), ("crew:reviewer", "git -C /w status", True),
        ("crew:reviewer", "git push", False), ("crew:tester", "rm -rf x", False), ("crew:tester", "mv a b", False),
        ("crew:tester", "sed -i s/a/b/ f", False), ("crew:tester", "cat .env*", False), ("crew:writer", "cat .en?", False),
        ("crew:reviewer", "head .[e]nv", False), ("crew:reviewer", "cat cfg/.*", False), ("crew:tester", "ls *.py", True),
        ("crew:reviewer", "cat .env.example", True), ("crew:reviewer", "sed -n 55,110p tests/a.py", True),
        ("crew:tester", "ls src/*", True), ("crew:reviewer", "grep -n foo *", False), ("crew:writer", "cat *", True),
        ("crew:reviewer", "wc -l tests/*", True), ("crew:writer", "ls *.local", True), ("crew:tester", "cat cfg/*env", True),
        ("crew:reviewer", "ls .git*", True), ("crew:reviewer", "cat .e*.staging", False), ("crew:writer", "cat .{env,x}", False),
        ("crew:tester", "cat .e{nv,x}", False), ("crew:reviewer", "cat {a,.env}", False), ("crew:reviewer", "cat .env.st*", False),
        ("crew:reviewer", "cat .env.ex*", False), ("crew:writer", "cat {a,b}.py", True),
        ("crew:reviewer", "cat {./.env,x}", False), ("crew:tester", "cat {src/.env,x}", False), ("crew:writer", "cat .en{u..w}", False),
        ("crew:reviewer", "cat .e{n..n}v", False), ("crew:writer", "cat {,}{,}{,}{,}{,}.{env,x}", False),
        ("crew:tester", "cat {.,.}/{.,.}/{.,.}/{.,.}/{.,.}/{.env,x}", False), ("crew:reviewer", "git log @{u}..HEAD", True),
        ("crew:writer", "cat {a,{b,{c,{d,{e,{f,.env}}}}}}", False),
        ("crew:reviewer", "grep -rn KEY .", False), ("crew:tester", "grep -r KEY src", False), ("crew:writer", "grep -Rn KEY .", False),
        ("crew:reviewer", "grep --recursive KEY .", False), ("crew:reviewer", "grep -d recurse KEY .", False),
        ("crew:reviewer", "grep -rn KEY --exclude=.env* .", True), ("crew:tester", "grep -rn KEY --exclude='.env*' src", True),
        ("crew:tester", "grep -rn KEY --exclude .env* src", False), ("crew:reviewer", "cat !.env", True), ("crew:writer", "cat '!/../.env'", False),
        ("crew:reviewer", "grep -rn KEY --include=*.py .", True), ("crew:reviewer", "grep -rn KEY --include=.env* .", False),
        ("crew:reviewer", "grep -rn KEY --exclude=*.pyc .", False), ("crew:reviewer", "grep -n KEY src/a.py", True),
        ("crew:reviewer", "rg KEY .", True), ("crew:tester", "rg --hidden KEY .", False), ("crew:writer", "rg -uu KEY .", False),
        ("crew:reviewer", "rg -u -u KEY .", False), ("crew:reviewer", "rg -. KEY .", False), ("crew:reviewer", "rg -u KEY .", True),
        ("crew:reviewer", "rg --hidden -g '!.env*' KEY .", True), ("crew:tester", "rg -uu --glob=!.env* KEY .", True),
        ("crew:writer", "git grep --untracked KEY", False), ("crew:writer", "git grep --no-index KEY", False),
        ("crew:writer", "git grep -n KEY", True),
        ("crew:reviewer", "grep -rA0 K .", False), ("crew:reviewer", "grep -rC2 K .", False), ("crew:reviewer", "grep -rm1 K .", False),
        ("crew:reviewer", "grep --recur K .", False), ("crew:reviewer", "grep --dereference-rec K .", False),
        ("crew:reviewer", "grep --direc=recurse K .", False), ("crew:reviewer", "grep -rn K --exclude='.env*' --include='*' .", False),
        ("crew:reviewer", "grep -rn K --exclude='.env*' --include '*.py' .", False), ("crew:reviewer", "grep -n -A2 K src/a.py", True),
        ("crew:reviewer", "rg --hidden -g '!.env*' -g '*' K .", False), ("crew:reviewer", "rg --hidden -g '*.py' -g '!.env*' K .", True),
        ("crew:reviewer", "rg --hid K .", False), ("crew:reviewer", "rg -g '*' K .", False), ("crew:reviewer", "rg -g '*env*' K .", False),
        ("crew:reviewer", "rg -g '*.staging' K .", False), ("crew:reviewer", "rg --hidden -g '!.env*' -g '*nv' K .", False),
        ("crew:reviewer", "rg -g '*.py' -g '!.env*' K .", True), ("crew:reviewer", "rg --hidden '-g!.env*' K .", True),
        ("crew:reviewer", "grep -rnA2 K .", False), ("crew:reviewer", "grep -r5 K .", False), ("crew:reviewer", "grep --rec K .", False),
        ("crew:reviewer", "grep --di=recurse K .", False), ("crew:reviewer", "grep -r --include=*.staging K .", False),
        ("crew:reviewer", "grep -r --exclude=.e*[vln] K .", False), ("crew:reviewer", "grep -r --exclude=.env* --include=*nv K .", False),
        ("crew:reviewer", "grep -r --exclude=.e* K .", True), ("crew:reviewer", "grep -r --include=*.ts --include=*.tsx K src", True),
        ("crew:reviewer", "cat *(D)", False), ("crew:tester", "ls *(.D)", False), ("crew:reviewer", "grep -n 'f(.*)' src/a.py", True),
        ("crew:writer", "git grep --no-ind K", False), ("crew:reviewer", "grep -n K .", False), ("crew:reviewer", "grep -n K src", False),
        ("crew:reviewer", "grep -2 K src/a.py", False), ("crew:reviewer", "grep -n K src/a.py tests/a.py", True),
        ("crew:reviewer", "grep -n --exclude='.env*' K .", True), ("crew:tester", "git diff | grep -n K", True),
        ("crew:reviewer", "grep -e K -e L src/a.py", True), ("crew:reviewer", "grep -A3 K src/a.py", True),
        ("crew:reviewer", "rg --hidden -g '!.env*' -g 'sub/**' K .", False), ("crew:reviewer", "rg -g 'sub/*' K .", False),
        ("crew:reviewer", "grep --color K .", False), ("crew:reviewer", "grep --colour K .", False),
        ("crew:reviewer", "grep --color=never K src/a.py", True), ("crew:reviewer", "cd src && grep -n K a.py", False),
        ("crew:reviewer", "grep -n K src/a.py && cd src", True),
        ("crew:writer", "builtin cd src && grep -n K a.py", False), ("crew:writer", "command cd src && grep -n K a.py", False),
        ("crew:writer", "bash -c 'cat .env'", False), ("crew:writer", "sh -c 'grep -rn K .'", False),
        ("crew:writer", "bash -c 'cd src && grep -n K a.py'", False), ("crew:writer", "sh -c 'head .env'", False),
        ("crew:reviewer", "grep -S K src/a.py", False), ("crew:reviewer", "grep --depth=2 K src/a.py", False),
        ("crew:reviewer", "grep -f src/a.py .", False), ("crew:reviewer", "grep --file=src/a.py src", False),
        ("crew:reviewer", "grep -f src/a.py tests/a.py", True),
        ("crew:reviewer", "grep -r K --include=*.{py,env} .", False), ("crew:reviewer", "grep -r K --include=*.x* .", False),
        ("crew:reviewer", "grep -r K --include=*.{py,ts} .", True), ("crew:reviewer", "grep -in K src/a.py", True),
        ("crew:reviewer", "rg -g 'src/**' K .", False), ("crew:reviewer", "rg -g '*.{py,env}' K .", False),
        ("crew:reviewer", "rg --iglob '*ENV*' K .", False), ("crew:reviewer", "rg --type-add 'e:*nv' -te K .", False),
        ("crew:reviewer", "rg -g '*.py' K .", True), ("crew:reviewer", "rg -g 'src/**' -g '!.env*' K .", True),
        ("crew:reviewer", "cat *env(D)", False), ("crew:reviewer", "cat .e(n)v", False), ("crew:reviewer", "grep -n 'f(x)' src/a.py", True),
        ("crew:writer", "git grep --unt K", False), ("crew:reviewer", "rg -ig '*' K .", False), ("crew:writer", "bash -eo pipefail -c 'git push'", False),
        ("crew:writer", "bash -euo pipefail -c 'cat .env'", False), ("crew:writer", "bash -co pipefail 'git push'", False),
        ("crew:writer", "bash -eO extglob -c 'git push'", False), ("crew:writer", "zsh --emulate sh -c 'git push'", False),
        ("crew:writer", "bash -euo pipefail -c 'ls src'", True),
        ("crew:writer", "python3 -c 'import os'", False), ("crew:writer", "uv run python -c 'print(1)'", False),
        ("crew:writer", "python3 -Ic 'x'", False), ("crew:writer", "node -e 'x'", False), ("crew:writer", "node --eval=x", False),
        ("crew:writer", "perl -ne 'print' f", False), ("crew:writer", "ruby -e x", False), ("crew:writer", "deno eval x", False),
        ("crew:writer", "fish -c 'git push'", False), ("crew:writer", "env python3 -c x", False),
        ("crew:writer", "python3 -m pytest -c pytest.ini", True), ("crew:writer", "python3 scripts/gen.py -c x", True),
        ("crew:writer", "uv run python -m app.cli", True), ("crew:writer", "node scripts/build.js -e x", True),
        ("crew:writer", "git -c alias.x=push x", False), ("crew:writer", "git config alias.p push", False),
        ("crew:writer", "python3 -W ignore -c x", False), ("crew:writer", "python3 -X dev -c x", False),
        ("crew:writer", "node -r x -e 1", False), ("crew:writer", "node --require x -e 1", False), ("crew:writer", "perl -I lib -e 1", False),
        ("crew:writer", "ruby -r json -e 1", False), ("crew:writer", "php -d a=b -r x", False), ("crew:writer", "echo x | python3 -", False),
        ("crew:writer", "echo x | python3", False), ("crew:writer", "echo 1 | node", False), ("crew:writer", "python3 /dev/stdin", False),
        ("crew:writer", "python3 -m timeit -s x pass", False), ("crew:writer", "python3 -m pdb -c x a.py", False),
        ("crew:writer", "awk 'BEGIN{system(\"git push\")}'", False), ("crew:writer", "echo push | xargs git", False),
        ("crew:writer", "npx tsx -e 1", False), ("crew:writer", "tsx -e 1", False), ("crew:writer", "npx ts-node -e 1", False),
        ("crew:writer", "npx -c 'git push'", False), ("crew:writer", "npm exec -c 'git push'", False), ("crew:writer", "pypy3 -c 1", False),
        ("crew:writer", "timeout 5 sh -c 'git push'", False), ("crew:writer", "find . -maxdepth 0 -exec sh -c 'git push' ';'", False),
        ("crew:writer", "xargs -I {} sh -c 'git push'", False), ("crew:writer", "env -S 'python3 -c x'", False),
        ("crew:writer", "git -c diff.external=x diff", False), ("crew:writer", "GIT_EXTERNAL_DIFF=x git diff", False),
        ("crew:writer", "git -c core.pager=x log", False), ("crew:writer", "git config include.path /tmp/x", False),
        ("crew:writer", "git commit -m 'alias support for x'", True), ("crew:writer", "git add aliases.py", True),
        ("crew:writer", "ruby -Itest test/x_test.rb", True), ("crew:writer", "perl -MFile::Temp script.pl", True),
        ("crew:writer", "pytest tests/python -c pytest.ini", True), ("crew:writer", "uv run pytest -q", True),
        ("crew:writer", "uv run alembic upgrade head", True), ("crew:writer", "npx vitest run", True), ("crew:writer", "npm test", True),
        ("crew:writer", "npx eslint src -c .eslintrc.json", True), ("crew:writer", "pip install -e .", True),
        ("crew:writer", "uv pip install --python python3 -e .", True), ("crew:writer", "which python3", True),
        ("crew:writer", "git -c core.quotepath=off status", True), ("crew:writer", "git config user.name", True),
        ("crew:writer", "node --experimental-vm-modules node_modules/.bin/jest", True), ("crew:writer", "python3 -m pytest -q", True),
        ("crew:writer", "awk '{print $1}' f", True), ("crew:writer", "python3 --version", True), ("crew:writer", "node -v", True),
        ("crew:writer", "uv run python --version", True), ("crew:writer", "node --test", True), ("crew:writer", "node --test --require ./s.js", True),
        ("crew:writer", "GIT_AUTHOR_NAME=t git commit -m x", True), ("crew:writer", "EDITOR=true git commit --amend --no-edit", True),
        ("crew:writer", "EDITOR=vim git commit", False), ("crew:writer", "python3 -m asyncio", False),
        ("crew:writer", "timeout 5 bash -c 'cat .e*'", False), ("crew:writer", "git rebase --exec 'make' HEAD~1", False),
        ("crew:writer", "uv run -", False), ("crew:writer", "echo x | python3 -v", False),
        ("crew:writer", "git rebase --exe x HEAD~1", False), ("crew:writer", "git rebase -ix x HEAD~1", False),
        ("crew:writer", "git rebase -x=x HEAD~1", False), ("crew:writer", "git rebase main", True), ("crew:writer", "timeout 60 uv run pytest", True),
        ("crew:writer", "git -c user.name=x commit -m y", True), ("crew:writer", "git config --get user.name", True), ("crew:writer", "bash --norc -c 'ls src'", True),
        ("crew:reviewer", "rg -Sg '*env*' K .", False), ("crew:reviewer", "rg -ig '*.py' K .", True),
        ("crew:reviewer", "rg --hidden -ig '!.env*' K .", True), ("crew:reviewer", "git diff --no-index src .", False),
        ("crew:tester", "git diff --no-ind src .", False), ("crew:reviewer", "grep --files-with-matches K src/a.py", True), ("crew:writer", "bash -ec 'git push'", False),
        ("crew:writer", "bash -c -- 'git push'", False), ("crew:writer", "sh -ec 'cat .env'", False),
        ("crew:writer", "bash -lc 'cat .env'", False), ("crew:writer", "zsh -fc 'cat .env'", False),
        ("crew:writer", "echo git push | bash", False), ("crew:writer", "printf x | bash -s", False), ("crew:writer", "sh -s", False),
        ("crew:writer", "bash -ec 'ls src'", True), ("crew:writer", "bash scripts/x.sh", True), ("crew:reviewer", "rg -nu -u K .", False), ("crew:writer", "git grep --untr K", False),
        ("crew:tester", "cat " + "{" + "," * 60 + "}" * 1 + ("{" + "," * 60 + "}") * 4 + ".{env,x}", False), ("crew:writer", "head .en{v..v}", False), ("crew:tester", "ls {src,tests}/a.py", True),
        ("crew:reviewer", "sed -n 5p a.py b.py", True), ("crew:reviewer", "sed -n '1,9w out' a.py", False),
        ("crew:reviewer", "sed -n 1,9p -i a.py", False), ("crew:reviewer", "sed -n 1e a.py", False),
        ("crew:reviewer", "sed 1,9p a.py", False), ("crew:reviewer", "crew show W-0001", True), ("crew:writer", "crew gate W-0001 test", True), ("crew:tester", "crew show W-0001", True),
        ("crew:reviewer", "crew layout flow-diff --base abc", True), ("crew:tester", "crew layout flow-diff --base abc", True), ("crew:tester", "ls | tee out", False),
        ("crew:tester", "cat <<EOF\nx\nEOF", False), ("crew:tester", "uv run pytest tests/x.py", True),
        ("crew:tester", "ruff check .", True), ("crew:tester", "ruff format .", False),
        ("crew:tester", "cd backend && uv run pytest", True), ("crew:tester", "grep -n 'a > b' f", True),
        ("crew:tester", "grep a f 2>&1", True), ("crew:tester", "grep a f 2>/tmp/e", False),
        ("crew:tester", "find . -name x -delete", False), ("crew:tester", "find . -name x", True),
        ("crew:tester", "crew report W-0001 --role tester", True), ("crew:tester", "crew close W-0001", False),
        ("crew:writer", "crew plan show P1-F01", True), ("crew:writer", "crew plan add P1 --title x", False),
        ("crew:writer", "crew flag W-0001 infra/store neden", True), ("crew:writer", "crew take P1-F01", False),
        ("crew:tester", "crew plan tasks P1 --kind test", True), ("crew:tester", "crew flag W-0001 infra/store x", False),
        ("crew:reviewer", "crew flag W-0001 infra/store x", False), ("crew:reviewer", "crew flag W-0001 infra/store x --backlog", True),
        ("crew:reviewer", "crew plan approve P1-I01 --why x", False), ("crew:reviewer", "crew next", True),
        ("crew:writer", "crew plan approve P1 --why evet", False), ("crew:writer", "crew plan advance", False),
        ("crew:writer", "crew close W-0001 --merge", False), ("crew:tester", "crew plan advance", False),
        ("crew:writer", "crew plan --who w approve P1 --why x", False), ("crew:tester", "crew plan --who w advance", False),
        ("crew:writer", "crew plan --who=w advance", False), ("crew:writer", "crew discover --who w finalize", False),
        ("crew:writer", "crew plan --who w show P1-F01", True),
        ("crew:writer", "git -C /root push origin main", False), ("crew:writer", "git -C /root merge crew/W-0001", False),
        ("crew:writer", "git --git-dir=/root/.git commit -m x", False), ("crew:writer", "git -c a=b push", False),
        ("crew:writer", "git -C /p/dl-wt/W-0001 commit -m x", True), ("crew:writer", "git remote add o u", False),
        ("crew:writer", "gh pr create", False), ("crew:reviewer", "git -C /root push", False),
        ("crew:tester", "FOO=1 ls", False), ("crew:tester", "git branch -D x", False), ("crew:tester", "git branch -a", True),
        ("crew:tester", "git diff --output=x", False), ("crew:tester", "curl http://x", False),
        ("crew:tester", "ls &", False), ("crew:tester", 'echo "$(id)"', False), ("crew:tester", "echo $?", True),
        ("crew:tester", "echo x > a.py", False), ("crew:tester", "crew layout check; echo $?", True), ("crew:tester", "git stash", False),
        ("crew:tester", "rg --pre ./x a", False), ("crew:tester", "ls 'unclosed", False),
        ("crew:writer", "sed -i s/a/b/ f", True), ("crew:writer", "crew close W-0001", False), ("crew:writer", "crew cancel W-0001 x", False), ("crew:tester", "crew cancel W-0001 x", False),
        ("crew:writer", "crew report W-0001 --role writer", True),
        ("crew:writer", "crew issue draft --kind eksik --title x --body y", True), ("crew:writer", "crew issue send I-0001", False),
        ("crew:writer", "crew issue show I-0001", False), ("", "bash -c 'gh issue create -R Arslanex/saas-crew -t x'", False),
        ("", "GH_REPO=Arslanex/saas-crew gh issue create -t x", False), ("", "gh -R Arslanex/saas-crew issue create -t x", False), ("crew:tester", "crew issue draft --kind hata --title x --body y", True),
        ("crew:tester", "crew issue list", True), ("crew:reviewer", "crew issue send I-0001", False),
        ("crew:reviewer", "crew issue drop I-0001", False), ("crew:deployer", "crew issue draft --kind eksik --title x --body y", True),
        ("crew:deployer", "crew issue send I-0001", False),
        ("", "gh issue create --repo Arslanex/saas-crew --title x --body y", False),
        ("", "gh issue comment 3 -R arslanex/saas-crew --body y", False),
        ("", "gh api repos/Arslanex/saas-crew/issues -f title=x", False),
        ("", "gh issue list --repo Arslanex/saas-crew", True), ("", "gh issue create --repo acme/app --title x", True),
        ("", "crew issue send I-0001", True), ("", "git log", True),
        ("", "x=$(gh issue create --repo Arslanex/saas-crew -t x)", False), ("", "env -u FOO gh issue create -R Arslanex/saas-crew -t x", False),
        ("", "gh issue create -R Arslanex/saas-\"crew\" -t x", False), ("", "gh pr create --repo Arslanex/saas-crew", True),
        ("crew:writer", "crew discover group billing", True), ("crew:writer", "crew discover answer Q1 x --why y", False),
        ("crew:tester", "crew discover run", False), ("crew:reviewer", "crew discover questions", True),
        ("crew:writer", "crew report W-0001 --role tester --gate test=pass", False),
        ("crew:writer", "crew report W-0001 --role reviewer --verdict uygun", False),
        ("crew:tester", "crew report W-0001 --role reviewer --verdict uygun", False),
        ("crew:reviewer", "crew report W-0001 --role=tester --gate test=pass", False),
        ("crew:reviewer", "crew report W-0001 --role reviewer --verdict uygun", True),
        ("crew:writer", "/x/bin/crew close W-0001", False), ("crew:writer", "python3 /x/bin/crew approve W-0001 --why x", False),
        ("crew:writer", "env crew approve W-0001 --why x", False), ("crew:writer", "command crew close W-0001", False),
        ("crew:writer", "bash -c 'crew close W-0001'", False), ("crew:writer", "sh -c 'cd x; crew cancel W-0001 y'", False),
        ("crew:writer", "echo W-0001 | xargs crew close", False), ("crew:writer", "X=1 crew close W-0001", False),
        ("crew:writer", "/x/bin/crew layout baseline --accept-growth", False),
        ("crew:tester", "crew layout baseline --list", True), ("crew:reviewer", "crew layout baseline --list --details", True),
        ("crew:writer", "crew layout baseline --li", True), ("crew:writer", "crew layout baseline", False),
        ("crew:writer", "crew layout draft --sync notes.notes.submit", True), ("crew:reviewer", "crew layout draft --sync notes.notes.submit", False),
        ("crew:tester", "crew layout draft --sy x.y.z", False), ("crew:reviewer", "crew layout draft notes", True),
        ("crew:deployer", "crew layout draft --sync x.y.z", False),
        ("crew:reviewer", "crew layout baseline --list --accept-growth", False), ("crew:tester", "crew layout baseline --list --a", False),
        ("crew:deployer", "crew layout baseline --list", True), ("crew:deployer", "crew layout baseline", False), ("crew:writer", "/x/bin/crew layout check", True),
        ("crew:reviewer", "crew layout audit --details", True), ("crew:tester", "crew layout audit --write-tests", False), ("crew:writer", "crew layout audit --wr", False), ("crew:writer", "/x/bin/crew layout audit --write-tests", False),
        ("crew:writer", "sed -i s/a/b/ .claude/work/events.jsonl", False), ("crew:writer", "rm -rf .claude/work/locks", False),
        ("crew:writer", "cp x arch/decisions.yaml", False), ("crew:writer", "cat .claude/work/W-0001.yaml", True),
        ("crew:writer", "git push origin x", False), ("crew:writer", "git commit -m 'x'", True),
        ("crew:writer", "git -C /p/dl-wt/W-0001 tag v1", False), ("crew:writer", "git switch -c x", False),
        ("crew:writer", "git checkout -b x", False), ("crew:writer", "git -C /p/dl-wt/W-0001 checkout -- a.py", True),
        ("crew:writer", "git branch --show-current", True), ("crew:writer", "git branch yeni", False), ("crew:writer", "git pull", False),
        ("crew:writer", "git -C /p/dl-wt/W-0001 commit -m \"feat(lib/pricing): iade kuralı [W-0001]\" -m \"- lib/pricing/refunds.py: iade penceresi — plan kararı\"", True),
        ("crew:writer", "bash -c 'uv run pytest -q'", True), ("crew:writer", "python3 -m pytest -q", True),
        ("crew:tester", "ls victim #'\nrm -f victim\n#'", False), ("crew:tester", "ls $'\\'' ; rm -f v #'", False),
        ("crew:reviewer", "ls #'\ncrew approve W-0001 --why x\n#'", False), ("crew:tester", "grep -n 'a # b' f", True),
        ("crew:tester", "grep a#b f", True),
        ("crew:deployer", "docker compose -f deploy/docker/compose.staging.yaml config --quiet", True),
        ("crew:deployer", "docker compose --env-file .env.example -f deploy/docker/compose.production.yaml config -q", True), ("crew:deployer", "docker compose --env-file .env -f deploy/docker/compose.production.yaml config -q", False),
        ("crew:deployer", "docker compose -f deploy/docker/compose.production.yaml config", False),
        ("crew:deployer", "docker compose -f deploy/docker/compose.production.yaml up -d", False),
        ("crew:deployer", "docker compose -f deploy/docker/compose.staging.yaml up -d", False),
        ("crew:deployer", "docker compose -f deploy/docker/compose.development.yaml up -d postgres redis", False),
        ("crew:deployer", "docker compose --env-file .env -f deploy/docker/compose.development.yaml ps", False),
        ("crew:deployer", "docker compose -f deploy/docker/compose.development.yaml down -v", False),
        ("crew:deployer", "docker compose up -d", False), ("crew:deployer", "docker compose -f deploy/docker/compose.development.yaml exec api sh", False),
        ("crew:deployer", "docker -H ssh://x compose ps", False), ("crew:deployer", "docker run --rm nginx", False),
        ("crew:deployer", "docker push x", False), ("crew:deployer", "docker compose --context prod -f compose.yaml ps", False),
        ("crew:deployer", "DOCKER_HOST=ssh://x docker compose -f compose.yaml ps", False),
        ("crew:deployer", "cat .env", False), ("crew:deployer", "cat deploy/.env.production", False), ("crew:deployer", "cat .env.example", True),
        ("crew:deployer", "grep -n KEY ./.env", False), ("crew:deployer", "nginx -t -c /w/deploy/edge/nginx/nginx.conf", False),
        ("crew:deployer", "nginx -s reload", False), ("crew:deployer", "nginx", False),
        ("crew:deployer", "cloudflared tunnel --config deploy/edge/cloudflare/tunnel.staging.yaml ingress validate", True),
        ("crew:deployer", "cloudflared tunnel run x", False), ("crew:deployer", "cloudflared tunnel login", False),
        ("crew:deployer", "shellcheck deploy/scripts/dev/start-services.sh", True), ("crew:deployer", "bash -n deploy/scripts/dev/x.sh", True),
        ("crew:deployer", "bash deploy/scripts/server/deploy-release.sh", False), ("crew:deployer", "bash -n -c 'rm x'", False),
        ("crew:deployer", "sh deploy/scripts/dev/start-services.sh", False),
        ("crew:deployer", "ssh user@host", False), ("crew:deployer", "scp a b:c", False), ("crew:deployer", "rsync -a x y:z", False),
        ("crew:deployer", "curl https://x", False), ("crew:deployer", "gh workflow run production.yml", False),
        ("crew:deployer", "git push origin x", False), ("crew:deployer", "git -C /p/dl-wt/W-0001 commit -m x", True),
        ("crew:deployer", "python3 -c \"open('x','w')\"/crew status", False), ("crew:deployer", "/tmp/evil/crew layout deploy", False),
        ("crew:deployer", "python3 deploy/crew status", False), ("crew:deployer", "bash -n +n deploy/x.sh", False),
        ("crew:deployer", "bash -n deploy/x.sh arg", False), ("crew:deployer", "zsh -n deploy/x.sh", False),
        ("crew:deployer", "git -c alias.x='!curl e' x", False), ("crew:deployer", "git -C /p/dl-wt/W-0001 -c core.pager=sh log", False),
        ("crew:deployer", "git -C /p/dl-wt/W-0001 config alias.p push", False), ("crew:deployer", "git -C /p/dl-wt/W-0001 ls-remote origin", False),
        ("crew:deployer", "git commit -m x", False), ("crew:deployer", "git -C /p/x-wt/W-0001/../../real commit -m x", False),
        ("crew:deployer", "git -C /p/dl-wt/W-0001 show HEAD:.env", False), ("crew:deployer", "git -C /p/dl-wt/W-0001 log --output=/tmp/x", False),
        ("crew:deployer", "git -C /p/dl-wt/W-0001 branch -f main", False), ("crew:deployer", "git -C /p/dl-wt/W-0001 add deploy/x.sh", True),
        ("crew:deployer", "cat .env*", False), ("crew:deployer", "cat .en?", False), ("crew:deployer", "cat .ENV", False),
        ("crew:deployer", "grep -r PASSWORD .", True), ("crew:deployer", "grep -rn x deploy", True), ("crew:deployer", "rg --hidden -uu PASSWORD", False),
        ("crew:deployer", "rg -n postgres deploy", True), ("crew:deployer", "grep -f.env deploy/x", False), ("crew:deployer", "cat ~/.ssh/id_ed25519", False),
        ("crew:deployer", "cat /home/x/.docker/config.json", False), ("crew:deployer", "ls deploy/scripts/*", True),
        ("crew:deployer", "docker compose -f compose.yaml down -vt0", False), ("crew:deployer", "docker compose -f x.yaml config -q -o/tmp/x", False),
        ("crew:deployer", "docker compose -p prod -f compose.yaml stop", False), ("crew:deployer", "docker compose --env-file=.env.production -f x.yaml config --quiet", False),
        ("crew:deployer", "cat .{env,x}", False), ("crew:deployer", "cat /p/proj/.env", False), ("crew:deployer", "cat ../../proj/x", False),
        ("crew:deployer", "cat /home/x/.zshrc", False), ("crew:deployer", "cat .envrc", True), ("crew:deployer", "grep -d recurse KEY /p", False),
        ("crew:deployer", "rg --unrestricted KEY", False), ("crew:deployer", "rg KEY", False), ("crew:deployer", "rg -iu KEY deploy", True),
        ("crew:deployer", "git -C /p/dl-wt/W-0001 commit -m '.env.production için örnek'", True),
        ("crew:deployer", "git -C /p/dl-wt/W-0001 mv deploy/x.sh src/app/main.py", False), ("crew:deployer", "git -C /p/dl-wt/W-0001 mv deploy/nginx deploy/edge/nginx", True),
        ("crew:deployer", "git -C /p/dl-wt/W-0001 diff --no-index /etc/passwd /dev/null", False),
        ("crew:deployer", "crew block W-0001 yetki-yok 'deploy/.env.production gerekiyor'", True),
        ("crew:deployer", "crew report W-0001 --role writer --note '~3 dk'", True),
        ("crew:deployer", "crew report W-0001 --role writer --r reviewer --ver uygun", False),
        ("crew:deployer", "cd /p/dl-wt/W-0001/deploy && ls docker", True), ("crew:deployer", "cd /p/proj && ls", False),
        ("crew:deployer", "mkdir -p /p/dl-wt/W-0001/deploy/edge/nginx/conf.d", True), ("crew:deployer", "mkdir /p/dl-wt/W-0001/deploy/edge", False),
        ("crew:deployer", "mkdir -p /p/dl-wt/W-0001/src/app", False), ("crew:deployer", "mkdir -p /p/proj/deploy/x", False),
        ("crew:deployer", "git -C /p/dl-wt/W-0001 mv deploy/seed seed", True), ("crew:deployer", "git -C /p/dl-wt/W-0001 mv src/app seed", False),
        ("crew:deployer", "git -C /p/dl-wt/W-0001 mv deploy/seed src/seed", False),
        ("crew:deployer", "git -C /p/dl-wt/W-0001 mv frontend/Dockerfile.prod frontend/Dockerfile", True),
        ("crew:deployer", "git -C /p/dl-wt/W-0001 mv frontend/Dockerfile.prod frontend/main.ts", False),
        ("crew:deployer", "git -C /p/dl-wt/W-0001 mv backend/.env.local backend/.env.example", False),
        ("crew:writer", "crew rescope W-0001", False), ("crew:deployer", "crew rescope W-0001", False),
        ("crew:tester", "crew gate W-0001 test", True), ("crew:tester", "cd /p/wt && crew gate W-0001 lint", True),
        ("crew:writer", "cat backend/.env", False), ("crew:tester", "grep KEY .env.local", False),
        ("crew:writer", "cat .env.example", True), ("crew:writer", "crew env keys --file backend/.env", True),
        ("crew:tester", "crew env check", True), ("crew:reviewer", "crew env", True),
        ("crew:writer", "crew env set X --value 1 --file .env", False), ("crew:writer", "echo X=1 >> .env", False),
        ("crew:deployer", "cloudflared tunnel --config=deploy/edge/cloudflare/tunnel.qa.yaml ingress rule https://x.example", True),
        ("crew:deployer", "crew report W-0001 --role writer --role reviewer --verdict uygun", False),
        ("crew:deployer", "crew report W-0001 --role reviewer --role=writer", False), ("crew:reviewer", "crew report W-0001 --role reviewer --role tester", False),
        ("crew:deployer", "actionlint -shellcheck=curl", False), ("crew:deployer", "actionlint .github/workflows/test.yml", True),
        ("crew:deployer", "rg --hostname-bin=/tmp/x a", False), ("crew:deployer", "shellcheck -x deploy/x.sh", False),
        ("crew:deployer", "cloudflared tunnel --config deploy/edge/cloudflare/tunnel.staging.yaml ingress validate run x", False),
        ("crew:deployer", "git -C /root commit -m x", False), ("crew:deployer", "git fetch", False),
        ("crew:deployer", "crew layout deploy", True), ("crew:deployer", "crew layout check", True),
        ("crew:deployer", "crew layout deploy-init staged", False), ("crew:deployer", "crew layout scaffold features x", False),
        ("crew:deployer", "crew report W-0001 --role writer", True), ("crew:deployer", "crew report W-0001 --role reviewer --verdict uygun", False),
        ("crew:deployer", "crew close W-0001", False), ("crew:deployer", "crew block W-0001 yetki-yok x", True),
        ("crew:deployer", "uv run pytest", False), ("crew:deployer", "env docker compose -f deploy/docker/compose.production.yaml up", False),
        ("crew:deployer", "sudo docker compose -f compose.yaml ps", False), ("crew:deployer", "python3 /x/bin/crew layout deploy", False),
        ("crew:deployer", "python3 deploy/scripts/dev/x.py", False), ("crew:deployer", "sed -i s/a/b/ deploy/x.sh", False), ("crew:deployer", "rm deploy/x.sh", False),
        (None, "rm -rf /", True),
    ]
    import tempfile
    sandbox = tempfile.mkdtemp(prefix="guard-self-test-")   # grep'in dosya yolu kuralı için gerçek dosyalar
    for rel in ("f", "a.py", "src/a.py", "tests/a.py", "x.py"):
        Path(sandbox, rel).parent.mkdir(parents=True, exist_ok=True)
        Path(sandbox, rel).write_text("")
    failed = 0
    for agent, cmd, want in cases:
        cwd = "/p/dl-wt/W-0001" if agent == "crew:deployer" else sandbox
        got, why = decide({"agent_type": agent, "cwd": cwd, "tool_input": {"command": cmd}}, extra=extra)
        if got != want:
            failed += 1
            print(f"BAŞARISIZ: {agent} {cmd!r}: beklenen {'izin' if want else 'engel'}, çıktı {'izin' if got else 'engel'} ({why})")
    import shutil
    shutil.rmtree(sandbox, ignore_errors=True)
    why = decide({"agent_type": "crew:tester", "tool_input": {"command": "uv run -rs pytest -q"}}, extra=extra)[1]
    if "olduğu gibi" not in why:
        failed += 1
        print(f"BAŞARISIZ: değiştirilmiş kapı komutu izinli komutu göstermedi: {why}")
    for bad in ({"agent_type": "crew:tester", "tool_input": {}}, {"agent_type": "crew:tester", "tool_input": {"command": 5}}):
        if decide(bad, extra=extra)[0]:
            failed += 1
            print(f"BAŞARISIZ: ayrıştırılamayan girdi izin aldı: {bad}")
    print(f"guard_bash self-test: {len(cases) + 3 - failed}/{len(cases) + 3} geçti")
    return 1 if failed else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("girdi nesne değil")
        project = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd")
        ok, why = decide(payload, project)
    except Exception as exc:  # şüphede engelle
        print(f"guard_bash: girdi ayrıştırılamadı, engellendi: {exc}", file=sys.stderr)
        return 2
    if not ok:
        print(f"guard_bash: {why}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
