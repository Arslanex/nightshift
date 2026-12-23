#!/usr/bin/env python3
"""Oturum ve alt ajan başlarken etkin işin alanına ait kural kartını bağlama ekler.

.nightshift olmayan projede hiçbir şey eklemez. Yalnız standart kütüphane.
"""
import json
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))
import ns  # noqa: E402


def main() -> None:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        event = {}
    root = ns.find_root(Path(event.get("cwd") or "."))
    if root is None:
        return
    name = event.get("hook_event_name", "SessionStart")
    state, jobs = ns.load_state(root), ns.load_jobs(root)
    job = jobs.get(state.get("active", ""))

    if job is None:
        if name != "SessionStart":
            return
        text = ("Bu proje nightshift Mode 1 düzeninde: backend/, frontend/, deploy/, kök .env, plan .nightshift/ içinde. "
                "Akış: /nightshift:plan (akşam), /nightshift:run (gece), /nightshift:status (sabah).")
    else:
        cards = [(PLUGIN / "rules" / f"{area}.md").read_text() for area in ns.items(job.get("area"))
                 if (PLUGIN / "rules" / f"{area}.md").exists()]
        text = (f"nightshift etkin iş: {job['id']} ({job['_path'].relative_to(root)}), alan: {job.get('area')}.\n\n"
                + "\n\n".join(cards))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": name, "additionalContext": text}}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # hook oturumu asla düşürmez
        pass
