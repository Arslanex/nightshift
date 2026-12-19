"""Bash koruması: sır dosyası, grep ve rg.
guard_bash.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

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
        if {x.lower() for x in parts} & _gb().SECRET_DIRS:
            return True
        name = parts[-1] if parts else ""
        if _gb().SECRET_FILE.match(name) and not name.lower().endswith(_gb().SECRET_OK):
            return True
        if name.startswith(".") and any(c in name for c in "*?["):
            return True
    return False


def env_token(token: str) -> bool:
    """Argüman bir .env dosyasını gösteriyor (örnekler hariç): değeri okunmaz, nightshift env adları ve dolu/boş bilgisini verir."""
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
    if _gb().SECRET_FILE.match(name) and not name.lower().endswith(_gb().SECRET_OK + (".dist",)):
        return True
    if not name.startswith(".") or not any(c in name for c in "*?["):
        return False
    prefix = re.split(r"[*?\[]", name, maxsplit=1)[0]
    if not (".env".startswith(prefix) or prefix.startswith(".env")):
        return False
    return not any(name.lower().endswith(ok) for ok in _gb().SECRET_OK + (".dist",))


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

