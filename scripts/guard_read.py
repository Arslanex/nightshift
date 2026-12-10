#!/usr/bin/env python3
"""PreToolUse(Read|Grep|Glob) koruması: nightshift:deployer yalnız iş worktree'sinin içini okur. Worktree depoya kayıtlı
dosyaları taşır; .env ve ev klasöründeki kimlik dosyaları orada yoktur. Ad listesiyle sır yakalamaya çalışılmaz (her
yazımı tutan liste olmaz). Yazar, tester ve inceleyici .env okumaz (nightshift env değer göstermeden adları verir); ana oturuma karışmaz. Engel: çıkış kodu 2 + stderr. Test: --self-test
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import sys
from pathlib import Path


def _guard():
    loader = importlib.machinery.SourceFileLoader("nightshift_guard_bash", str(Path(__file__).resolve().parent / "guard_bash.py"))
    spec = importlib.util.spec_from_loader("nightshift_guard_bash", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def decide(payload: dict) -> tuple[bool, str]:
    """Deployer yalnız iş worktree'sinin içini okur (Read, Grep): worktree depoya kayıtlı dosyaları taşır, .env gibi git dışı
    sırlar orada yoktur. Glob yalnız ad listeler; yine de yolu worktree içinde olmalı."""
    agent = str(payload.get("agent_type") or "")
    if agent in ("nightshift:writer", "nightshift:tester", "nightshift:reviewer"):   # .env değeri okunmaz: nightshift env adları ve dolu/boş verir
        inp = payload.get("tool_input") or {}
        raw = inp.get("file_path") if payload.get("tool_name") == "Read" else inp.get("path") if isinstance(inp, dict) else None
        if isinstance(raw, str) and _guard().env_token(raw):
            return False, f"{agent}: .env değeri okunmaz; anahtar adları, dolu/boş ve eksikler için nightshift env keys | nightshift env check"
        return True, ""
    if agent != "nightshift:deployer":
        return True, ""
    tool = str(payload.get("tool_name") or "")
    inp = payload.get("tool_input") or {}
    if not isinstance(inp, dict):
        return False, "girdi okunamadı"
    raw = inp.get("file_path") if tool == "Read" else inp.get("path")
    if raw is not None and not isinstance(raw, str):
        return False, "yol okunamadı"
    g = _guard()
    ctx = g.Ctx(str(payload.get("cwd") or os.getcwd()))
    try:
        ctx.path(raw or ctx.cwd)
    except g.Deny as exc:
        return False, f"{exc}; deployer yalnız iş worktree'sinin içini okur"
    return True, ""


def self_test() -> int:
    wt = "/p/dl-wt/W-0001"
    cases = [
        ({"tool_name": "Read", "tool_input": {"file_path": "/p/proj/.env"}}, False),
        ({"tool_name": "Read", "tool_input": {"file_path": f"{wt}/deploy/.env.production"}}, False),
        ({"tool_name": "Read", "tool_input": {"file_path": f"{wt}/.ENV"}}, False),
        ({"tool_name": "Read", "tool_input": {"file_path": "/home/x/.ssh/id_ed25519"}}, False),
        ({"tool_name": "Read", "tool_input": {"file_path": "/home/x/.zshrc"}}, False),
        ({"tool_name": "Read", "tool_input": {"file_path": f"{wt}/../../proj/.env"}}, False),
        ({"tool_name": "Read", "tool_input": {"file_path": f"{wt}/.env.example"}}, True),
        ({"tool_name": "Read", "tool_input": {"file_path": f"{wt}/deploy/docker/compose.base.yaml"}}, True),
        ({"tool_name": "Read", "tool_input": {"file_path": "deploy/docker/compose.base.yaml"}}, True),
        ({"tool_name": "Grep", "tool_input": {"pattern": "KEY", "path": "/p/proj"}}, False),
        ({"tool_name": "Grep", "tool_input": {"pattern": "KEY"}}, True),
        ({"tool_name": "Grep", "tool_input": {"pattern": "KEY", "path": f"{wt}/deploy", "glob": "*"}}, True),
        ({"tool_name": "Glob", "tool_input": {"pattern": "**/.env*", "path": "/p/proj"}}, False),
        ({"tool_name": "Glob", "tool_input": {"pattern": "**/*.yaml"}}, True),
    ]
    failed = 0
    for payload, want in cases:
        got, why = decide({"agent_type": "nightshift:deployer", "cwd": wt, **payload})
        if got != want:
            failed += 1
            print(f"BAŞARISIZ: {payload}: beklenen {'izin' if want else 'engel'} ({why})")
    if decide({"agent_type": "nightshift:writer", "tool_name": "Read", "tool_input": {"file_path": "/w/.env"}})[0] \
            or not decide({"agent_type": "nightshift:writer", "tool_name": "Read", "tool_input": {"file_path": "/w/.env.example"}})[0] \
            or not decide({"agent_type": "nightshift:writer", "tool_name": "Read", "tool_input": {"file_path": "/w/src/a.py"}})[0] \
            or not decide({"tool_name": "Read", "tool_input": {"file_path": "/w/.env"}})[0]:
        failed += 1
        print("BAŞARISIZ: başka role karıştı")
    print(f"guard_read self-test: {len(cases) + 1 - failed}/{len(cases) + 1} geçti")
    return 1 if failed else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("girdi nesne değil")
        ok, why = decide(payload)
    except Exception as exc:  # şüphede engelle
        print(f"guard_read: girdi ayrıştırılamadı, engellendi: {exc}", file=sys.stderr)
        return 2
    if not ok:
        print(f"guard_read: {why}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
