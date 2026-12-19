"""Mini YAML: nightshift'in okuduğu altküme.
bin/nightshift yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
import re


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """bin/nightshift kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _ns():
    if HOST is None:
        raise RuntimeError("bind(nightshift) çağrılmadı")
    return HOST


# ── Mini YAML (yalnız bu araçın okuduğu altküme) ─────────────────────────────────────────────
_KV = re.compile(r"""^("[^"]*"|'[^']*'|[^\s\[\]{}'"#,&*!|>%@`-][^:]*?|-[^\s:][^:]*?):(?:\s+(.*))?$""")


def _strip_comment(line: str) -> str:
    quote, esc = "", False
    for i, ch in enumerate(line):
        if quote:
            if esc:
                esc = False
            elif ch == "\\" and quote == '"':   # json.dumps kaçışı: \" dizgeyi kapatmaz
                esc = True
            elif ch == quote:
                quote = ""
        elif ch in "\"'" and (i == 0 or line[i - 1] in " \t[{,:-"):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
    return line


def _split_flow(text: str) -> list[str]:
    parts, depth, quote, cur, esc, shut = [], 0, "", "", False, ""
    for ch in text:
        was, shut = shut, ""
        if quote:
            cur += ch
            if esc:
                esc = False
            elif ch == "\\" and quote == '"':
                esc = True
            elif ch == quote:
                quote, shut = "", ch
        elif ch in "\"'" and (cur.rstrip()[-1:] in ("", ":", ",", "[", "{") or was == ch):
            quote, cur = ch, cur + ch   # tırnak yalnız değer başında açılır (Postgres'e değil); '' kaçışı sürer
        elif ch in "[{":
            depth, cur = depth + 1, cur + ch
        elif ch in "]}":
            depth, cur = depth - 1, cur + ch
        elif ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur)
    return parts


def _scalar(text: str):
    s = text.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True"):
        return True
    if s in ("false", "False"):
        return False
    if s[0] == '"':
        try:
            return json.loads(s)
        except ValueError:
            return s[1:-1]
    if s[0] == "'":
        return s[1:-1].replace("''", "'")
    if s[0] == "[" and s[-1] == "]":
        return [_scalar(p) for p in _split_flow(s[1:-1])]
    if s[0] == "{" and s[-1] == "}":
        out = {}
        for pair in _split_flow(s[1:-1]):
            key, _, val = pair.partition(":")
            out[key.strip().strip("\"'")] = _scalar(val)
        return out
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    return s


def _entries(text: str):
    out = []
    for raw in text.splitlines():
        cleaned = _strip_comment(raw).rstrip()
        if cleaned.strip():
            out.append((len(cleaned) - len(cleaned.lstrip(" ")), cleaned.strip(), raw))
    return out


def _block(ents, i, indent):
    text = ents[i][1]
    if text.startswith("- ") or text == "-":
        return _seq(ents, i, indent)
    return _map(ents, i, indent)


def _seq(ents, i, indent):
    out = []
    while i < len(ents) and ents[i][0] == indent and (ents[i][1].startswith("- ") or ents[i][1] == "-"):
        text, raw = ents[i][1], ents[i][2]
        rest = text[1:].strip()
        if rest == "":
            i += 1
            if i < len(ents) and ents[i][0] > indent:
                value, i = _block(ents, i, ents[i][0])
            else:
                value = None
            out.append(value)
        elif _KV.match(rest) and not rest.startswith(("[", "{")):
            offset = len(text) - len(rest)
            ents[i] = (indent + offset, rest, raw)
            value, i = _map(ents, i, indent + offset)
            out.append(value)
        else:
            out.append(_scalar(rest))
            i += 1
    return out, i


def _map(ents, i, indent):
    out = {}
    while i < len(ents) and ents[i][0] == indent and not ents[i][1].startswith("- "):
        match = _KV.match(ents[i][1])
        if not match:
            raise ValueError(f"YAML satırı anlaşılmadı: {ents[i][1]!r}")
        key, val = match.group(1).rstrip().strip("\"'"), (match.group(2) or "").strip()   # "id : x" anahtarı id
        i += 1
        if val[:1] in ("|", ">"):
            lines = []
            while i < len(ents) and ents[i][0] > indent:
                lines.append(ents[i][2].strip())
                i += 1
            out[key] = ("\n" if val[0] == "|" else " ").join(lines)
        elif val == "":
            if i < len(ents) and (ents[i][0] > indent or (ents[i][0] == indent and ents[i][1].startswith("- "))):
                out[key], i = _block(ents, i, ents[i][0])
            else:
                out[key] = None
        else:
            out[key] = _scalar(val)
    return out, i


def parse_yaml(text: str):
    ents = _entries(text)
    if not ents:
        return {}
    value, i = _block(ents, 0, ents[0][0])
    if i != len(ents):
        raise ValueError(f"YAML girintisi bozuk: {ents[i][1]!r}")
    return value


_PLAIN = re.compile(r"^[A-Za-z0-9_./@][A-Za-z0-9_./@ +()\-:]*$")


def _emit_scalar(v) -> str:
    if v is None:
        return ""
    if v is True or v is False:
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    s = str(v)
    plain = _PLAIN.match(s) and not s.endswith((":", " ")) and ": " not in s
    if plain and s not in ("true", "false", "null", "~") and not re.fullmatch(r"-?\d+", s):
        return s
    return json.dumps(s, ensure_ascii=False)


def dump_yaml(value, indent: int = 0) -> str:
    pad = " " * indent
    lines: list[str] = []
    if isinstance(value, dict):
        for key, v in value.items():
            if isinstance(v, dict) and v:
                lines.append(f"{pad}{key}:")
                lines.append(dump_yaml(v, indent + 2))
            elif isinstance(v, list):
                if not v:
                    lines.append(f"{pad}{key}: []")
                elif all(isinstance(x, (dict, list)) for x in v):
                    lines.append(f"{pad}{key}:")
                    lines.append(dump_yaml(v, indent + 2))
                else:
                    lines.append(f"{pad}{key}:")
                    lines += [f"{pad}  - {_emit_scalar(x)}" for x in v]
            elif isinstance(v, dict):
                lines.append(f"{pad}{key}: {{}}")
            else:
                lines.append(f"{pad}{key}: {_emit_scalar(v)}".rstrip())
    elif isinstance(value, list):
        for x in value:
            if isinstance(x, dict) and x:
                body = dump_yaml(x, indent + 2).split("\n")
                lines.append(f"{pad}- {body[0].lstrip()}")
                lines += body[1:]
            else:
                lines.append(f"{pad}- {_emit_scalar(x)}".rstrip())
    return "\n".join(lines)

