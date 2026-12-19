"""Türetilmiş dosyalar: kimlik doğrulama.
archfacts.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import ast
import re


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """archfacts.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _af():
    if HOST is None:
        raise RuntimeError("bind(archfacts) çağrılmadı")
    return HOST


# ── auth ────────────────────────────────────────────────────────────────────────────────────────
EVIDENCE = (  # (tür, ad/dizge deseni) — kanıt dosya:satır ile yazılır
    ("cookie-session", re.compile(r"^(set_cookie|delete_cookie)$")),
    ("bearer-header", re.compile(r"^(Authorization|Bearer|HTTPBearer|OAuth2PasswordBearer)$")),
    ("jwt", re.compile(r"^(jwt|jose|PyJWT)$")),
    ("api-key", re.compile(r"^(APIKeyHeader|x-api-key|X-API-Key)$", re.I)),
    ("totp", re.compile(r"^(pyotp|totp|TOTP)$")),
    ("oauth", re.compile(r"^(authlib|oauthlib|OAuth)$")),
    ("password-hash", re.compile(r"^(argon2|bcrypt|passlib|PasswordHasher)$")),
)


def middleware(p) -> list[dict]:
    """interface/**/middleware modülleri ve içlerindeki yol önekleri (/v1/admin gibi)."""
    out = []
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        if not mod.path.startswith("interface/") or "middleware" not in mod.path.split("/"):
            continue
        if mod.is_pkg:
            continue
        prefixes = set()
        for n in ast.walk(mod.tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "startswith" and n.args:
                a = n.args[0]
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    prefixes.add(a.value)
                elif isinstance(a, ast.Name):
                    hit = p.idx.lookup(mod, a.id)
                    val = _const(p, hit[0], hit[1] or a.id) if hit else None
                    val = val if val is not None else _const(p, mod.path, a.id)
                    if isinstance(val, str):
                        prefixes.add(val)
        out.append({"name": mod.path.rsplit("/", 1)[1], "at": f"{_af().loc(p, mod.rel)}:1",
                    "prefixes": sorted(x for x in prefixes if x.startswith("/"))})
    return out


def _const(p, path: str, name: str):
    mod = p.idx.by_path.get(path)
    for n in mod.tree.body if mod else ():
        if isinstance(n, (ast.Assign, ast.AnnAssign)) and isinstance(n.value, ast.Constant) and any(
                isinstance(t, ast.Name) and t.id == name for t in (n.targets if isinstance(n, ast.Assign) else [n.target])):
            return n.value.value
    return None


def auth_doc(p, am) -> str:
    http = [e for e in am.entries(p) if e["kind"] == "http"]
    mw = middleware(p)
    evidence: dict[str, list[str]] = {}
    for mod in sorted(p.idx.mods.values(), key=lambda m: m.rel):
        for n in ast.walk(mod.tree):
            word = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else \
                n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 40 else \
                n.names[0].name.split(".")[0] if isinstance(n, (ast.Import, ast.ImportFrom)) and n.names and isinstance(n, ast.Import) else \
                (n.module or "").split(".")[0] if isinstance(n, ast.ImportFrom) else None
            if not word:
                continue
            for kind, pat in EVIDENCE:
                if pat.match(word):
                    where = f"{_af().loc(p, mod.rel)}:{getattr(n, 'lineno', 1)}"
                    lst = evidence.setdefault(kind, [])
                    if len(lst) < 3 and not any(x.split(":")[0] == where.split(":")[0] for x in lst):
                        lst.append(where)
    guards: dict[str, int] = {}
    public, optional = [], []
    for e in http:
        a = _af().auth_of(e, mw)
        if a == "public":
            public.append(e["name"])
        for g in e.get("guards", []):
            if _af().is_guard(g):
                guards[g] = guards.get(g, 0) + 1
                if g.startswith("optional"):
                    optional.append(e["name"])
    out = ["# Kimlik doğrulama, koddan türetilir (nightshift layout facts). mechanism yalnız kanıttır; hangi stratejinin",
           "# geçerli olduğu insan kararıdır ve arch/decisions.yaml'a yazılır.",
           f"# özet: {len(http)} HTTP ucu · koruyuculu {len(http) - len(public)} · açık {len(public)} · isteğe bağlı oturum {len(set(optional))}",
           "mechanism:"]
    if evidence:
        for kind in sorted(evidence):
            out.append(f"  {kind}: [{', '.join(_af().q(x) for x in evidence[kind])}]")
    else:
        out[-1] = "mechanism: {}"
    out.append("guards:" if guards else "guards: {}")
    for g in sorted(guards, key=lambda g: (-guards[g], g)):
        out.append(f"  {g}: {guards[g]}")
    out.append("middleware:" if mw else "middleware: []")
    for m in mw:
        out.append(f"  - {{name: {m['name']}, at: {_af().q(m['at'])}, prefixes: [{', '.join(_af().q(x) for x in m['prefixes'])}]}}")
    out.append("public:" if public else "public: []")
    out += [f"  - {_af().q(x)}" for x in sorted(public)]
    return "\n".join(out) + "\n"

