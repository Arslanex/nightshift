#!/usr/bin/env python3
"""Gece, etkin iş varken: korunan dosyaya ve işin yazma alanı dışına yazmayı reddeder.

Etkin iş yokken (plan aşaması, kişi) hiçbir şeyi engellemez. Yalnız standart kütüphane.
"""
import json
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))
import ns  # noqa: E402


def deny(reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason,
    }}, ensure_ascii=False))


def main() -> None:
    event = json.load(sys.stdin)
    target = (event.get("tool_input") or {}).get("file_path")
    if not target:
        return
    path = Path(target)
    if not path.is_absolute():
        path = Path(event.get("cwd") or ".") / path
    path = path.resolve()
    root = ns.find_root(path.parent if path.parent.exists() else Path(event.get("cwd") or "."))
    if root is None or root not in path.parents:
        return
    state, jobs = ns.load_state(root), ns.load_jobs(root)
    job = jobs.get(state.get("active", ""))
    if job is None:
        return
    rel, arch = str(path.relative_to(root)), ns.load_arch(root)
    reason = ns.protected_reason(arch, rel)
    if reason:
        return deny(f"nightshift: {rel} → {reason}. İşine devam et; bu dosya gerekiyorsa raporuna yaz.")
    scope = ns.scope_of(arch, job)
    if not ns.matches(rel, scope):
        deny(f"nightshift: {rel} bu işin yazma alanı dışında. İzinli: {', '.join(scope)}. "
             "Gerçekten gerekiyorsa yazma; nedenini raporla.")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # hook hatası yazmayı engellemez; ikinci kontrol ns done içindedir
        pass
