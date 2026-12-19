"""Bash koruması: yorumlayıcı, koşucu ve yazar git.
guard_bash.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import os
import subprocess
import re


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
                raise _gb().Deny(f"{name} -c kabuk metni koşturur: komutu doğrudan yaz")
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
            raise _gb().Deny(f"{name} - kodu stdin'den koşturur: komutu dosyadan koştur")
        t = _gb().unwrap(nxt) if nxt else []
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


LOCAL_REF = re.compile(r"(HEAD|@|ORIG_HEAD|HEAD@\{\d+\}|[0-9a-f]{7,40})([~^]\d*)*")


_CWD: str | None = None   # decide() komutun klasörünü buraya koyar: argümanın yol mu dal mı olduğu git'e sorulur


def _ref_like(a: str) -> bool:
    """git'e sorulamazsa (klasör depo değil): nokta, sonda / ya da joker olmayan argüman dal sayılır."""
    return bool(a) and not a.startswith("-") and "." not in a and not a.endswith("/") and not any(c in a for c in "*?[:")


def _foreign(arg: str, surely_ref: bool) -> bool:
    """Argüman başka bir dalı ya da etiketi gösteriyor mu? HEAD'e göre, ORIG_HEAD ve commit kimliği yereldir. Yol mu
    dal mı belirsizse önce disk (var olan dosya ya da klasör yoldur), sonra git'in kendisi karar verir."""
    if not arg or LOCAL_REF.fullmatch(arg):
        return False
    if surely_ref:
        return True
    if _gb()._CWD and os.path.exists(os.path.join(_gb()._CWD, arg)):
        return False
    try:
        rc = subprocess.run(["git", "-C", _gb()._CWD or ".", "rev-parse", "--verify", "-q", "--end-of-options", f"{arg}^{{commit}}"],
                            capture_output=True, timeout=5).returncode
        inside = subprocess.run(["git", "-C", _gb()._CWD or ".", "rev-parse", "--git-dir"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        rc, inside = 1, False
    return rc == 0 if inside else _ref_like(arg)


RESET_MODES = ("--hard", "--soft", "--mixed", "--keep", "--merge")


def foreign_ref(rest: list[str]) -> str | None:
    """Başka dalın içeriğini iş dalına alan biçimler: checkout <ref> <yol>, restore --source <ref>, reset <ref>.
    Ref HEAD'e göre ya da commit kimliği değilse (main, release-1.4.0, nightshift/W-0002) onu döner. Bu bir ret
    listesidir: olağan biçimleri durdurur; asıl güvence kapanışın kapsam ve türetilen dosya denetimidir."""
    if not rest:
        return None
    sub, args = rest[0], rest[1:]
    head = args[:args.index("--")] if "--" in args else args
    pos = [a for a in head if not a.startswith("-")]
    if sub == "checkout" and pos and ("--" in args or len(pos) >= 2):
        return pos[0] if _foreign(pos[0], "--" in args) else None
    if sub == "restore":
        for i, a in enumerate(args):
            key = a.split("=", 1)[0]
            val = None
            if len(key) >= 4 and "--source".startswith(key):          # --sou, --source=…
                val = a.split("=", 1)[1] if "=" in a else (args[i + 1] if i + 1 < len(args) else "")
            else:
                m = re.fullmatch(r"-([A-Za-z]*?)s(.*)", a)           # -s main, -smain, -Ws main, -sorigin/main
                if m and not a.startswith("--"):
                    val = m.group(2) or (args[i + 1] if i + 1 < len(args) else "")
            if val and _foreign(val, True):
                return val
        return None
    if sub == "reset" and pos:
        mode = any(len(a) >= 4 and any(m.startswith(a) for m in RESET_MODES) for a in head if a.startswith("--"))
        return pos[0] if _foreign(pos[0], mode or "--" in args) else None
    return None


def check_writer_git(t: list[str]) -> None:
    """Yazarın git'i: komut koşturan ayarlar (alias, pager, external diff, hook yolu…) kapalı; -c yalnız güvenli anahtarlar."""
    k = 1
    while k < len(t) and t[k].startswith("-"):
        opt = t[k]
        if opt in ("-c", "--config-env") or opt.startswith(("-c", "--config-env=")):
            val = opt.split("=", 1)[1] if opt.startswith("--config-env=") else (opt[2:] if opt.startswith("-c") and len(opt) > 2
                                                                                 else (t[k + 1] if k + 1 < len(t) else ""))
            if not val.lower().startswith(GIT_C_SAFE):
                raise _gb().Deny(f"git -c {val.split('=')[0]} yazara kapalı (takma ad ve komut koşturan ayarlar); izinli: user.*, color.*, core.quotepath …")
        k += 2 if opt in ("-c", "-C", "--config-env", "--git-dir", "--work-tree", "--namespace") else 1
    if k < len(t) and t[k] == "config":
        args = [a for a in t[k + 1:] if not a.startswith("-")]
        reading = any(a in ("--get", "--get-all", "--get-regexp", "--list", "-l", "--show-origin") for a in t[k + 1:]) \
            or (args[:1] == ["get"]) or (len(args) == 1 and args[0] not in ("set", "unset", "edit"))
        if not reading:
            raise _gb().Deny("git config yazmak yazara kapalı (takma ad, pager, hook yolu komut koşturabilir); okuma serbest")

