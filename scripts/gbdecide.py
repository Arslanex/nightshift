"""Bash koruması: ana oturum ve karar.
guard_bash.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import json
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


OLD_SLUG = "arslanex/saas-" + "crew"   # 1.1 öncesi depo adı; GitHub eski adı yeni depoya yönlendirir


def nightshift_repo_slug() -> str:
    try:
        meta = json.loads((Path(_gb().__file__).resolve().parent.parent / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        m = re.search(r"github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", str(meta.get("repository") or ""))
        return m.group(1).lower() if m else ""
    except (OSError, ValueError):
        return ""


def check_main(payload: dict) -> tuple[bool, str]:
    """Ana oturuma tek kural: nightshift deposuna issue ya da yorum elle açılmaz; yalnız nightshift issue send ile
    (temizlenmiş ve kullanıcıya gösterilmiş metin). Komutu ayrıştırmaya çalışmaz (sarmalayıcı, $(...), bash -c
    biçimleri çoktur): nightshift deposunun adı ve gh geçiyorsa, issue yazan bir fiil ya da issues API'si varsa engeller."""
    command = (payload.get("tool_input") or {}).get("command")
    slug = nightshift_repo_slug()
    if not isinstance(command, str) or not slug:
        return True, ""
    flat = re.sub(r"[\"'\\]", "", command).lower()
    if not any(x in flat for x in (slug, OLD_SLUG)) or not re.search(r"(?:^|[\s;&|(`/])gh(?=\s)", flat):
        return True, ""
    if re.search(r"\bissues?\b[^;&|]*?\b(?:create|new|comment|edit|reopen|transfer)\b", flat) or re.search(r"\bapi\b[^;&|]*?/issues", flat):
        return False, ("nightshift deposuna issue yalnız nightshift issue send ile açılır (metin temizlenir ve önce kullanıcıya "
                       "gösterilir): nightshift issue draft → nightshift issue show → kullanıcı onayı → nightshift issue send")
    return True, ""


def decide(payload: dict, project_dir: str | None = None, extra: set[str] | None = None) -> tuple[bool, str]:
    role = {"nightshift:tester": "tester", "nightshift:reviewer": "reviewer", "nightshift:writer": "writer",
            "nightshift:deployer": "deployer"}.get(str(payload.get("agent_type") or ""))
    if role is None:
        return check_main(payload)
    command = (payload.get("tool_input") or {}).get("command")
    if not isinstance(command, str) or not command.strip():
        return False, "komut okunamadı"
    try:
        extra = extra if extra is not None else _gb().project_commands(project_dir)
        ctx = _gb().Ctx(str(payload.get("cwd") or os.getcwd()))
        _gb()._CWD = ctx.cwd
        segments = _gb().split_segments(command)
        if role != "deployer":   # deployer yalnız worktree'yi okur (check_deployer)
            _gb().env_guard(segments, ctx.cwd)
        for seg in segments:
            if role == "deployer":
                tokens = shlex.split(seg)
                if tokens:
                    cmd = tokens[0]
                    if "=" in cmd and not cmd.startswith(("-", "=")) or os.path.basename(cmd) in _gb().WRAPPERS:
                        raise _gb().Deny(f"ortam ataması ve sarmalayıcı ({cmd}) deployer'a kapalı: komutu doğrudan yaz")
                    _gb().check_deployer(tokens, ctx)
                continue
            _gb().check_segment(seg, extra, role)
    except _gb().Deny as exc:
        msg = str(exc)
        if msg.endswith(HINT):
            msg = msg[:-len(HINT)] + hint_for(payload["agent_type"])
        return False, f"{payload['agent_type']}: {msg}"
    except ValueError as exc:
        return False, f"komut ayrıştırılamadı: {exc}"
    return True, ""


HINT = "\x00ipucu"   # ret mesajının sonuna role göre yol gösterici eklenir (decide)


def hint_for(agent: str) -> str:
    if agent in ("nightshift:writer", "nightshift:deployer"):
        return " — dosya değiştirmek için Edit/Write aracını kullan; çok satırlı commit mesajı için birden çok -m ver; testi nightshift gate W-xxxx test -- <yol> ile koş"
    if agent.startswith("nightshift:"):
        return " — okumak için Read/Grep aracını ya da sed -n 'A,Bp' <dosya> kullan; testi nightshift gate W-xxxx test -- <yol> ile koş"
    return ""

