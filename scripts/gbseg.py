"""Bash koruması: tek segment denetimi.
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


def check_segment(seg: str, extra: set[str], role: str) -> None:
    tokens = shlex.split(seg)
    if not tokens:
        return
    cmd = tokens[0]
    joined = " ".join(tokens)
    if any(joined == e or joined.startswith(e + " ") for e in extra):
        return  # ownership.yaml'daki kapı komutu, ortam ataması dahil, olduğu gibi izinli (deployer test koşmaz: tester'ın)
    if role == "writer":
        tokens = _gb().unwrap(tokens)
        if not tokens:
            return
        if os.path.basename(tokens[0]) == "git":   # /usr/bin/git, ./git: kurallar adla değil komutla eşleşir
            tokens = ["git", *tokens[1:]]
        cmd = tokens[0]
        if cmd.startswith("$") or cmd == "eval":
            raise _gb().Deny(f"{cmd.split()[0]} yazara kapalı: koşacak komut değişkenden ya da metinden gelir, denetlenemez")
        if os.path.basename(cmd) in _gb().SHELLS:
            text = _gb().shell_text(tokens)
            if text is None:
                return  # betik dosyası koşmak: yazarın kendi worktree işi (içeriği guard görmez; bkz. docs/architecture/safety.md)
            for inner in _gb().split_segments(text):
                check_segment(inner, extra, role)
            return
        raw = shlex.split(seg)
        if any(_gb().EXEC_ENV.match(a) for a in raw[:len(raw) - len(tokens)] + raw[:1]):
            raise _gb().Deny("GIT_*, PAGER, EDITOR ataması yazara kapalı: komut koşturabilir")
        if "xargs" in [os.path.basename(a) for a in raw] and os.path.basename(cmd) in ("git", "gh", *_gb().NAMES):
            raise _gb().Deny(f"xargs {os.path.basename(cmd)} yazara kapalı: alt komut stdin'den gelir, denetlenemez")
        for head in _gb().command_heads(tokens)[1:]:   # koşucu ve find -exec ardındaki komutlar
            check_segment(shlex.join(head), extra, role)
        for m, a in enumerate(raw):   # env -S 'python3 -c …', xargs -I {} sh -c '…': metin ya da komut arada kalabilir
            if a in ("-S", "--split-string") and m + 1 < len(raw) or a.startswith("--split-string="):
                check_segment(a.split("=", 1)[1] if "=" in a else raw[m + 1], extra, role)
            name = os.path.basename(a)
            if m > 0 and name.lower() in _gb().NAMES and os.path.basename(cmd).lower() not in (*_gb().NAMES, *_gb().READONLY) \
                    and not (cmd == "git" and _gb().subcommand(tokens, 1) in _gb().GIT_PLAIN):
                # sarmalayıcı listesi hiç bitmez (arch, script, time -o, python3 -X dev …): nightshift adı nerede geçerse
                # ardındaki alt komut da yazar kuralıyla denetlenir
                check_segment(shlex.join(["nightshift", *raw[m + 1:]]), extra, role)
            if m == 0 or ("/" in a and not a.startswith(("/", "./", "../"))):   # tests/python bir yoldur, komut değil
                continue
            if name in _gb().SHELLS and any(re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", b) for b in raw[m + 1:]):
                text = _gb().shell_text(raw[m:])
                if text is not None:
                    for inner in _gb().split_segments(text):
                        check_segment(inner, extra, role)
            elif _gb()._interp_key(name) in _gb().INLINE or name in _gb().AWKS:
                why = _gb().inline_code(raw[m:])
                if why and "stdin" not in why:
                    raise _gb().Deny(f"satır içi kod yazara kapalı ({why}): kodu kapsamdaki bir dosyaya yaz ve koş")
        why = _gb().inline_code(tokens)
        if why:
            raise _gb().Deny(f"satır içi kod yazara kapalı ({why}): kodu kapsamdaki bir dosyaya yaz ve koş (diff'te görünür, inceleyici okur)")
        if cmd == "git":
            _gb().check_writer_git(tokens)
            if "rebase" in tokens and any(a.startswith("--e") or (re.match(r"-[A-Za-z]", a) and "x" in a.split("=")[0])
                                          for a in tokens[tokens.index("rebase") + 1:]):
                raise _gb().Deny("git rebase --exec komut koşturur; yazara kapalı")
            if any(t in ("filter-branch", "mergetool", "difftool") for t in tokens) or \
                    ("bisect" in tokens and "run" in tokens[tokens.index("bisect") + 1:]):
                raise _gb().Deny("git bisect run, difftool, mergetool ve filter-branch komut koşturur; yazara kapalı")
            if "grep" in tokens and any(t.startswith(("-O", "--open-files-in-pager", "--open-files")) for t in tokens[tokens.index("grep") + 1:]):
                raise _gb().Deny("git grep -O komut koşturur; yazara kapalı")
            rest = tokens[1:]
            while rest and rest[0].startswith("-"):   # genel seçenekler: -C <yol>, -c <ayar>, --git-dir=..., --work-tree ...
                opt = rest[0]
                if opt in ("-C", "--git-dir", "--work-tree") or opt.startswith(("--git-dir=", "--work-tree=")):
                    target = opt.split("=", 1)[1] if "=" in opt else (rest[1] if len(rest) > 1 else "")
                    if not re.search(r"-wt/W-\d{4}(/|$)", target):
                        raise _gb().Deny(f"git {opt.split('=')[0]} yalnız iş worktree'sine (…-wt/W-xxxx); ana checkout'a ve başka depoya yazma yazara kapalı")
                rest = rest[1:] if "=" in opt or opt not in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else rest[2:]
            if rest and rest[0] in ("push", "remote", "send-email", "request-pull"):
                raise _gb().Deny(f"git {rest[0]} yazara kapalı; dışa açık işlem ana oturumun ve kullanıcının")
            if rest and rest[0] in ("tag", "switch", "fetch", "pull", "clone", "submodule", "worktree"):
                raise _gb().Deny(f"git {rest[0]} yazara kapalı: dal, etiket ve uzak depo kararı kullanıcının; commit iş dalında kalır")
            if rest and (rest[0] in ("cherry-pick", "am", "read-tree", "update-ref", "commit-tree") or (rest[0] in ("merge", "rebase") and rest[1:] not in
                                                                            (["--abort"], ["--quit"], ["--continue"], ["--skip"]))):
                raise _gb().Deny(f"git {rest[0]} yazara kapalı: başka dalın işi iş dalına girmez (kapanış kapsam dışı dosya diye "
                           "reddeder); bağımlı olunan işin dalı nightshift claim ile birleşir, ana dal kapanışta birleşir")
            foreign = _gb().foreign_ref(rest)
            if foreign:
                raise _gb().Deny(f"git {rest[0]} {foreign} yazara kapalı: başka dalın dosyası iş dalına alınmaz; yalnız HEAD'e göre "
                           "ya da commit kimliğiyle (iş tabanı) geri alınır. Yol kastedildiyse -- ile yaz: git "
                           f"{rest[0]} -- {foreign}")
            if rest and rest[0] == "checkout" and any(x in ("-b", "-B", "--orphan") for x in rest[1:]):
                raise _gb().Deny("git checkout -b yazara kapalı: dal kararı kullanıcının")
            if rest and rest[0] == "branch" and any(not x.startswith("-") or x in ("-m", "-M", "-d", "-D", "-c", "-C", "-f") for x in rest[1:]):
                raise _gb().Deny("git branch ile dal açmak, silmek ya da adlandırmak yazara kapalı: dal kararı kullanıcının")
        if cmd == "gh":
            raise _gb().Deny("gh yazara kapalı (PR, sürüm, API dışa açık işlemdir)")
        if cmd not in _gb().READONLY and cmd not in ("git", *_gb().NAMES) and any(_gb().state_hit(t) for t in tokens[1:]):
            raise _gb().Deny("iş kayıtları, plan, kararlar ve taban listesi yazara kapalı (nightshift komutları yazar)")
    if "=" in cmd and not cmd.startswith(("-", "=")):
        raise _gb().Deny(f"ortam değişkeni atamalı komut engelli: {cmd}")
    if cmd in _gb().NAMES:
        while len(tokens) > 1 and tokens[1] == "--":   # argparse baştaki -- işaretini yutar: `nightshift -- approve`
            tokens = [tokens[0], *tokens[2:]]
        sub = tokens[1] if len(tokens) > 1 else ""
        if "$" in sub or "`" in sub:
            raise _gb().Deny("nightshift alt komutu değişkenle verilmez; açıkça yaz")
        if sub == "layout":
            tokens = _gb().without_work(tokens)
            lsub = tokens[2] if len(tokens) > 2 else ""
            allowed = _gb().LAYOUT_WRITER if role == "writer" else _gb().LAYOUT_READ
            if lsub == "baseline" and _gb().baseline_read_only(tokens[3:]):
                return
            if lsub not in allowed:
                raise _gb().Deny(f"nightshift layout {lsub or '?'} bu role kapalı (izinli: {', '.join(sorted(allowed))})")
            if lsub == "audit" and any(t.startswith("--w") for t in tokens[3:]):   # kısaltma da (--wr) yazar
                raise _gb().Deny("nightshift layout audit --write-tests tüm akış dosyalarına yazar; yalnız ana oturum (insan onayıyla)")
            if lsub == "draft" and role != "writer" and any(t.startswith("--s") for t in tokens[3:]):
                raise _gb().Deny("nightshift layout draft --sync akış dosyasına yazar; yalnız yazar (tester ve inceleyici okur)")
            return
        if sub == "discover":
            dsub = _gb().subcommand(tokens, 2)
            if dsub not in _gb().DISCOVER_READ:
                raise _gb().Deny(f"nightshift discover {dsub} yalnız ana oturumun; okuma: nightshift discover [questions|group|files]")
            return
        if sub == "plan":
            psub = _gb().subcommand(tokens, 2)
            if psub not in _gb().PLAN_READ:
                raise _gb().Deny(f"nightshift plan {psub} yalnız ana oturumun (koordinatör); okuma: nightshift plan [tasks|show|preview|check|backlog]")
            return
        if sub == "flag":
            if role == "tester":
                raise _gb().Deny("tester bayrak açmaz; kırmızı kapıyı raporla")
            if role == "reviewer" and "--backlog" not in tokens:
                raise _gb().Deny("reviewer yalnız nightshift flag <iş> <hedef> \"<neden>\" --backlog --topic <konu> --severity <önem> ile birikime yazar")
            return
        if sub == "env":   # okuma herkesin (değer basmaz); yazma ana oturumun (kullanıcı onayıyla)
            if _gb().subcommand(tokens, 2) not in ("", "keys", "check"):
                raise _gb().Deny("nightshift env set/unset yalnız ana oturumun (kullanıcı onayıyla); okuma: nightshift env keys | nightshift env check")
            return
        if sub == "issue":
            isub = _gb().subcommand(tokens, 2)
            if isub not in _gb().ISSUE_AGENT:
                raise _gb().Deny(f"nightshift issue {isub or '?'} yalnız ana oturumun (kullanıcıya gösterir, onayıyla gönderir); alt ajan taslak yazar: nightshift issue draft")
            return
        if sub == "report":  # her rol yalnız kendi raporunu yazar
            _gb().check_report(tokens, role)
            return
        if role == "writer":
            if sub in _gb().NIGHTSHIFT_WRITER_DENIED:
                raise _gb().Deny(f"nightshift {sub} yazara kapalı; işi ana oturum yürütür")
            return
        if sub not in _gb().NIGHTSHIFT_READ:
            raise _gb().Deny(f"nightshift {sub or '?'} bu role kapalı (izinli: {', '.join(sorted(_gb().NIGHTSHIFT_READ))})")
        return
    if role == "writer":
        return
    if cmd == "git":
        rest = tokens[1:]
        while rest and rest[0] == "-C" and len(rest) > 1:
            rest = rest[2:]
        if not rest or rest[0].startswith("-"):
            raise _gb().Deny("git genel seçenekleri engelli (yalnız -C <yol>)")
        sub, args = rest[0], rest[1:]
        if sub not in _gb().GIT_READ:
            raise _gb().Deny(f"git {sub} yazma ya da tanınmayan komut")
        if any(a.startswith("--output") for a in args):
            raise _gb().Deny("git --output dosya yazar")
        if sub == "branch":
            flags = [x for x in args if x.startswith("-")]
            positional = [x for x in args if not x.startswith("-")]
            listing = any(f in ("--list", "--contains", "--merged", "--no-merged") for f in flags)
            if any(f not in _gb().BRANCH_LIST_FLAGS for f in flags) or (positional and not listing):
                raise _gb().Deny("git branch yalnız listeleme için")
        if sub == "worktree" and (not args or args[0] != "list"):
            raise _gb().Deny("git worktree yalnız list")
        return
    if cmd == "sed":   # yalnız satır aralığı okuma: sed -n 'A,Bp' <dosya>...; -i, w, e ve başka betik yazar ya da koşturur
        if len(tokens) >= 4 and tokens[1] == "-n" and re.fullmatch(r"\d+(,\d+)?p", tokens[2]) and not any(t.startswith("-") for t in tokens[3:]):
            return
        raise _gb().Deny("sed yalnız satır aralığı okumak için: sed -n 'A,Bp' <dosya>")
    if cmd in _gb().READONLY:
        if cmd == "find" and _gb().FIND_DENIED & set(tokens):
            raise _gb().Deny("find -delete/-exec/-fprint engelli")
        if cmd == "rg" and any(t.startswith("--pre") for t in tokens):
            raise _gb().Deny("rg --pre komut çalıştırır")
        return
    near = sorted(e for e in extra if e.split(" ", 1)[0] == cmd)
    if near:   # kapı komutu değiştirilerek koşuldu: nightshift'in hatası değil, komut olduğu gibi (sonuna ek yapılabilir) koşulur
        raise _gb().Deny(f"kapı komutu olduğu gibi koşulur (yalnız sonuna argüman eklenebilir): {near[0]}; araya bayrak eklenmez")
    raise _gb().Deny(f"izin listesinde olmayan komut: {cmd}")

