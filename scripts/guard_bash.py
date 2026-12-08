#!/usr/bin/env python3
"""PreToolUse(Bash) koruması: crew:tester ve crew:reviewer yalnız izin listesindeki komutları koşar.

Girdi stdin'de hook JSON'u. Engel: çıkış kodu 2 + stderr gerekçe. Ayrıştıramazsa engeller.
crew:writer için yalnız iş yaşam döngüsü komutları (open/close/approve/...) engellenir.
Alt ajan olmayan çağrılara (ana oturum) karışmaz. Test: python3 guard_bash.py --self-test
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import re
import shlex
import sys
from pathlib import Path

READONLY = {"grep", "rg", "cat", "ls", "find", "head", "tail", "wc", "pwd", "cd"}
GIT_READ = {"status", "diff", "log", "show", "rev-parse", "ls-files", "ls-tree", "blame", "cat-file", "describe",
            "merge-base", "shortlog", "name-rev", "rev-list", "for-each-ref", "branch", "worktree"}
BRANCH_LIST_FLAGS = {"-a", "-r", "-v", "-vv", "--list", "--show-current", "--all", "--remotes", "--contains", "--merged", "--no-merged"}
CREW_READ = {"report", "beat", "block", "status", "scope", "area", "next"}
CREW_WRITER_DENIED = {"open", "claim", "round", "approve", "reject", "close", "cancel", "take", "archive"}
PLAN_READ = {"", "tasks", "show", "check"}   # crew plan alt komutları: bunlar dışındakiler (init, phase, add, approve, drop) ana oturumun
LAYOUT_READ = {"check", "audit", "anchor", "flow", "verify", "plan", "impact", "draft", "api", "find", "errors", "packages"}   # tester/reviewer: yalnız okuyan alt komutlar
DISCOVER_READ = {"", "questions", "group", "files"}   # keşif notlarını okumak; run/answer/report/finalize ana oturumun
LAYOUT_WRITER = LAYOUT_READ | {"scaffold"}                     # taban listesi ve init insan/ana oturum işidir
FIND_DENIED = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
SAFE_REDIRECTS = re.compile(r"\s*\d?>\s*/dev/null|\s*2>&1|\s*&>\s*/dev/null")


class Deny(Exception):
    pass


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
                raise Deny("komut değiştirme ($(...) ya da ``) engelli")
        elif ch == "$" and nxt in "'\"":
            raise Deny("$'...' ve $\"...\" tırnakları engelli")
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (not cur or cur[-1].isspace()):
            raise Deny("yorum (#) engelli: kabuk ve koruma satırı farklı okur")
        elif ch == "`" or (ch == "$" and nxt in "(" ) or (ch == "$" and nxt == "{"):
            raise Deny("komut değiştirme ya da değişken genişletme engelli")
        elif ch == ">" or (ch == "<" and nxt in "<("):
            raise Deny("yönlendirme, heredoc ve süreç değiştirme engelli")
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
STATE = (".claude/work", ".claude/plan", ".claude/discover", "arch/decisions.yaml", "arch/product.md", "arch/baseline.json")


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


def check_segment(seg: str, extra: set[str], role: str) -> None:
    tokens = shlex.split(seg)
    if not tokens:
        return
    cmd = tokens[0]
    joined = " ".join(tokens)
    if any(joined == e or joined.startswith(e + " ") for e in extra):
        return  # ownership.yaml'daki kapı komutu, ortam ataması dahil, olduğu gibi izinli
    if role == "writer":
        tokens = unwrap(tokens)
        if not tokens:
            return
        cmd = tokens[0]
        if os.path.basename(cmd) in SHELLS:
            if "-c" not in tokens or tokens.index("-c") + 1 >= len(tokens):
                return  # betik dosyası koşmak: yazarın kendi worktree işi
            for inner in split_segments(tokens[tokens.index("-c") + 1]):
                check_segment(inner, extra, role)
            return
        if cmd == "git":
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
            if lsub not in allowed:
                raise Deny(f"crew layout {lsub or '?'} bu role kapalı (izinli: {', '.join(sorted(allowed))})")
            if lsub == "audit" and any(t.startswith("--w") for t in tokens[3:]):   # kısaltma da (--wr) yazar
                raise Deny("crew layout audit --write-tests tüm akış dosyalarına yazar; yalnız ana oturum (insan onayıyla)")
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
        if sub == "report":  # her rol yalnız kendi raporunu yazar
            given = next((t.split("=", 1)[1] for t in tokens if t.startswith("--role=")), None)
            if given is None and "--role" in tokens[:-1]:
                given = tokens[tokens.index("--role") + 1]
            if given != role:
                raise Deny(f"crew report --role {given or '?'}: {role} yalnız kendi raporunu yazar (--role {role})")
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
    if cmd in READONLY:
        if cmd == "find" and FIND_DENIED & set(tokens):
            raise Deny("find -delete/-exec/-fprint engelli")
        if cmd == "rg" and any(t.startswith("--pre") for t in tokens):
            raise Deny("rg --pre komut çalıştırır")
        return
    raise Deny(f"izin listesinde olmayan komut: {cmd}")


def decide(payload: dict, project_dir: str | None = None, extra: set[str] | None = None) -> tuple[bool, str]:
    role = {"crew:tester": "tester", "crew:reviewer": "reviewer", "crew:writer": "writer"}.get(str(payload.get("agent_type") or ""))
    if role is None:
        return True, ""
    command = (payload.get("tool_input") or {}).get("command")
    if not isinstance(command, str) or not command.strip():
        return False, "komut okunamadı"
    try:
        extra = extra if extra is not None else project_commands(project_dir)
        for seg in split_segments(command):
            check_segment(seg, extra, role)
    except Deny as exc:
        return False, f"{payload['agent_type']}: {exc}"
    except ValueError as exc:
        return False, f"komut ayrıştırılamadı: {exc}"
    return True, ""


def self_test() -> int:
    extra = {"uv run pytest", "ruff check ."}
    cases = [
        ("crew:reviewer", "echo x > /tmp/x", False), ("crew:reviewer", "git diff --name-only", True),
        ("crew:reviewer", "git diff --name-only | wc -l", True), ("crew:reviewer", "cat $(ls)", False),
        ("crew:reviewer", "git commit -m x", False), ("crew:reviewer", "git -C /w status", True),
        ("crew:reviewer", "git push", False), ("crew:tester", "rm -rf x", False), ("crew:tester", "mv a b", False),
        ("crew:tester", "sed -i s/a/b/ f", False), ("crew:tester", "ls | tee out", False),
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
        ("crew:tester", "ls &", False), ("crew:tester", 'echo "$(id)"', False), ("crew:tester", "git stash", False),
        ("crew:tester", "rg --pre ./x a", False), ("crew:tester", "ls 'unclosed", False),
        ("crew:writer", "sed -i s/a/b/ f", True), ("crew:writer", "crew close W-0001", False), ("crew:writer", "crew cancel W-0001 x", False), ("crew:tester", "crew cancel W-0001 x", False),
        ("crew:writer", "crew report W-0001 --role writer", True),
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
        ("crew:writer", "/x/bin/crew layout baseline --accept-growth", False), ("crew:writer", "/x/bin/crew layout check", True),
        ("crew:reviewer", "crew layout audit --details", True), ("crew:tester", "crew layout audit --write-tests", False), ("crew:writer", "crew layout audit --wr", False), ("crew:writer", "/x/bin/crew layout audit --write-tests", False),
        ("crew:writer", "sed -i s/a/b/ .claude/work/events.jsonl", False), ("crew:writer", "rm -rf .claude/work/locks", False),
        ("crew:writer", "cp x arch/decisions.yaml", False), ("crew:writer", "cat .claude/work/W-0001.yaml", True),
        ("crew:writer", "git push origin x", False), ("crew:writer", "git commit -m 'x'", True),
        ("crew:writer", "bash -c 'uv run pytest -q'", True), ("crew:writer", "python3 -m pytest -q", True),
        ("crew:tester", "ls victim #'\nrm -f victim\n#'", False), ("crew:tester", "ls $'\\'' ; rm -f v #'", False),
        ("crew:reviewer", "ls #'\ncrew approve W-0001 --why x\n#'", False), ("crew:tester", "grep -n 'a # b' f", True),
        ("crew:tester", "grep a#b f", True),
        (None, "rm -rf /", True),
    ]
    failed = 0
    for agent, cmd, want in cases:
        got, why = decide({"agent_type": agent, "tool_input": {"command": cmd}}, extra=extra)
        if got != want:
            failed += 1
            print(f"BAŞARISIZ: {agent} {cmd!r}: beklenen {'izin' if want else 'engel'}, çıktı {'izin' if got else 'engel'} ({why})")
    for bad in ({"agent_type": "crew:tester", "tool_input": {}}, {"agent_type": "crew:tester", "tool_input": {"command": 5}}):
        if decide(bad, extra=extra)[0]:
            failed += 1
            print(f"BAŞARISIZ: ayrıştırılamayan girdi izin aldı: {bad}")
    print(f"guard_bash self-test: {len(cases) + 2 - failed}/{len(cases) + 2} geçti")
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
