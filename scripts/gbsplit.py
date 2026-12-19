"""Bash koruması: segment, sarmalayıcı ve durum yolu.
guard_bash.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import os
import re
import shlex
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


def split_segments(command: str) -> list[str]:
    """Tırnak dışında ; | & newline ile böler. Tırnak dışı > < , `$(` , `<<` ve tek & engellenir."""
    command = _gb().SAFE_REDIRECTS.sub(" ", command)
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
                raise _gb().Deny("komut değiştirme ($(...) ya da ``) engelli" + _gb().HINT)
        elif ch == "$" and nxt in "'\"":
            raise _gb().Deny("$'...' ve $\"...\" tırnakları engelli")
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (not cur or cur[-1].isspace()):
            raise _gb().Deny("yorum (#) engelli: kabuk ve koruma satırı farklı okur")
        elif ch == "`" or (ch == "$" and nxt in "(" ) or (ch == "$" and nxt == "{"):
            raise _gb().Deny("komut değiştirme ya da değişken genişletme engelli" + _gb().HINT)
        elif ch == ">" or (ch == "<" and nxt in "<("):
            raise _gb().Deny("yönlendirme, heredoc ve süreç değiştirme engelli" + _gb().HINT)
        elif ch == "<":
            raise _gb().Deny("girdi yönlendirmesi engelli")
        elif ch in ";\n|" or (ch == "&" and nxt == "&"):
            segments.append(cur)
            cur = ""
            i += 2 if (ch in "|&" and nxt == ch) else 1
            continue
        elif ch == "&":
            raise _gb().Deny("arka plan çalıştırma (&) engelli")
        cur += ch
        i += 1
    if quote:
        raise _gb().Deny("kapanmamış tırnak")
    segments.append(cur)
    return [s.strip() for s in segments if s.strip()]


def project_commands(project_dir: str | None) -> set[str]:
    """ownership.yaml'daki test ve lint komutlarının her bir segmenti."""
    if not project_dir:
        return set()
    nightshift = _gb().load_nightshift()
    allowed: set[str] = set()
    for row in ((nightshift.Project(Path(project_dir)).ownership().get("areas")) or {}).values():
        for key in ("test", "lint"):
            for cmd in row.get(key) or []:
                for seg in split_segments(str(cmd)):
                    allowed.add(" ".join(shlex.split(seg)))
    return allowed


WRAPPERS = {"env", "command", "exec", "nohup", "time", "builtin", "nice", "sudo", "xargs", "stdbuf", "caffeinate", "ionice",
            "setsid", "doas", "arch", "unbuffer", "taskpolicy"}
# Değer alan seçenekler: `nice -n 5 x`, `stdbuf -o 0 x` gibi yazımlarda değer asıl komut sanılmasın.
WRAPPER_VALUE = {"nice": {"-n", "--adjustment"}, "stdbuf": {"-i", "-o", "-e", "--input", "--output", "--error"},
                 "caffeinate": {"-t", "-w"}, "ionice": {"-c", "-n", "-p", "-P", "-u", "--class", "--classdata"},
                 "sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U", "-R", "-T", "--user", "--group", "--close-from",
                          "--chdir", "--host", "--prompt", "--role", "--type", "--other-user", "--chroot", "--command-timeout"},
                 "exec": {"-a"}, "taskpolicy": {"-c", "-d", "-g", "-p", "-t", "-l"}, "arch": {"-e"}, "doas": {"-u", "-C"},
                 "env": {"-u", "-C", "--unset", "--chdir"}}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
STATE = (".claude/work", ".claude/plan", ".claude/discover", ".claude/nightshift", ".claude/crew", "arch/decisions.yaml", "arch/product.md", "arch/baseline.json", "arch/system.yaml", "arch/data.yaml", "arch/requirements.yaml", "arch/libs.yaml")
STATE_PATHS = (re.compile(r"(^|/)arch/contracts(/|$)"),)   # genel ad: alt dize değil yol sınırıyla (search/contracts.py yazılabilir)


def state_hit(token: str) -> bool:
    """Argüman iş kaydı, plan, karar ya da sözleşme dosyasına işaret ediyor mu (STATE alt dize; sözleşme klasörü yol sınırıyla)."""
    return any(m in token for m in STATE) or any(rx.search(token) for rx in STATE_PATHS)


# Argümanını komut olarak koşturmayan git alt komutları: içlerinde nightshift adı geçmesi serbest (git grep -n crew take)
GIT_PLAIN = {"grep", "log", "add", "commit", "diff", "show", "mv", "rm", "status", "blame", "restore"}


def known_heads() -> set[str]:
    return {*_gb().NAMES, *WRAPPERS, *SHELLS, *_gb().READONLY, *_gb().INLINE, *_gb().RUNNERS, *_gb().AWKS, "git", "gh", "xargs", "timeout", "find", "python", "python3"}


def unwrap(tokens: list[str]) -> list[str]:
    """Sarmalayıcıları (env, command, xargs, python .../nightshift, /yol/nightshift) soyar: asıl komut başa gelir.
    Yazarın nightshift yasakları çıplak 'nightshift' sözcüğüne bağlı kalmasın diye."""
    while tokens:
        name = os.path.basename(tokens[0])
        if name != name.lower() and (name.lower() in known_heads() or re.fullmatch(r"python[\d.]*", name.lower())):
            # macOS'ta dosya sistemi büyük-küçük harfe duyarsız: CREW, NightShift, NICE, Bash aynı programı koşar
            raise _gb().Deny(f"komut adı küçük harfle yazılır: {name}")
        if "=" in tokens[0] and not tokens[0].startswith(("-", "=")):
            tokens = tokens[1:]
        elif name in WRAPPERS:
            rest = tokens[1:]
            while rest and (rest[0].startswith("-") or ("=" in rest[0] and name == "env")):
                rest = rest[2:] if rest[0] in WRAPPER_VALUE.get(name, ()) else rest[1:]
            tokens = rest
        elif re.fullmatch(r"python[\d.]*", name):
            script = next((t for t in tokens[1:] if not t.startswith("-")), "")
            if os.path.basename(script).lower() not in _gb().NAMES:
                break
            tokens = ["nightshift"] + tokens[tokens.index(script) + 1:]
        elif name in _gb().NAMES:
            return ["nightshift"] + tokens[1:]
        else:
            break
    return tokens


def subcommand(tokens: list[str], start: int) -> str:
    """Alt komut: seçenekleri ve değerlerini (--who x) atlayarak ilk sözcük. `nightshift plan --who x approve` da approve'dur."""
    i = start
    while i < len(tokens) and tokens[i].startswith("-"):
        i += 1 if "=" in tokens[i] or tokens[i] == "--" else 2   # `--` değer almaz: `plan -- approve` approve'dur
    return tokens[i] if i < len(tokens) else ""

