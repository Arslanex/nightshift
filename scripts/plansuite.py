"""Plan takımı: atlanan test, ortam ve çıkış.
plan.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path


if "HOST" not in globals():
    HOST = None


def bind(mod) -> None:
    """plan.py kendi modülünü bağlar."""
    global HOST
    HOST = mod


def _pl():
    if HOST is None:
        raise RuntimeError("bind(plan) çağrılmadı")
    return HOST


SKIP_LINES = (   # atlanan testin adı: pytest -rs, unittest -v, düz "skip <kimlik> (neden)" koşucuları
    (re.compile(r"^SKIPPED \[(\d+)\] (.+?):\d+: (.*)$"), lambda m: f"{m.group(2)}: {m.group(3).strip()}"),
    (re.compile(r"^(\w+) \((.+?)\)(?: \S+)? \.\.\. skipped"), lambda m: m.group(2) if m.group(2).endswith("." + m.group(1)) else f"{m.group(2)}.{m.group(1)}"),
    (re.compile(r"^skip(?:ped)?:? (\S+::\S+)"), lambda m: m.group(1)),
)


def skipped_tests(output: str) -> tuple[int, list[str]]:
    """Test çıktısından atlanan sayısı ve adları. Ad okunamazsa sayı yine sayılır (anahtar '?')."""
    names, covered = [], 0   # covered: okunan satırların kapsadığı atlama sayısı (pytest [n] satırı n atlamadır)
    prev = ""
    for line in output.splitlines():
        head = re.match(r"^(\w+) \(([\w.]+)\)$", prev.strip())   # unittest -v docstring'li test: ad bir satırda, sonuç sonrakinde
        prev = line
        if head and re.search(r" \.\.\. skipped\b", line):
            names.append(head.group(2) if head.group(2).endswith("." + head.group(1)) else f"{head.group(2)}.{head.group(1)}")
            covered += 1
            continue
        for i, (pat, key) in enumerate(SKIP_LINES):
            m = pat.match(line.strip())
            if m:
                names.append(key(m))
                covered += int(m.group(1)) if i == 0 else 1
                break
    counts = [int(n) for n in re.findall(r"\b(\d+) skipped\b", output)] + [int(n) for n in re.findall(r"\bskipped=(\d+)", output)]
    count = max([covered, *counts])
    names = list(dict.fromkeys(names))
    if count > covered:   # adı okunamayan atlama da kabul ister; okunanlar kabul edilince sessizce geçmez
        names.append("?")
    return count, names


def exit_command(c, run: str, root: str) -> str:
    """Faz çıkış komutu: tests.run kabukta olduğu gibi koşar ({ids} test kökü). Rapor seçenekleri düşer; pytest'e -rs
    (atlananların adı ve nedeni) pytest sözcüğünün hemen arkasına eklenir, boru ya da && sonrasına değil."""
    line = c.gate_line(run, root)   # görev kapısıyla aynı yerleştirme ve ayıklama
    if not re.search(r"(?:^|\s)-r\w", line):
        line = re.sub(r"(?:^|(?<=[\s/]))pytest(?=\s|$)", "pytest -rs", line, count=1)   # komut olarak pytest (pytest-env klasörü değil)
    return line


GATE_MISSING = ("ortam kapısı tanımlı değil (architecture.yaml tests.env): faz çıkış testleri servisler kalkmadan koşar; veritabanı "
                "isteyen testler atlanır ya da sahte veritabanıyla geçer, göçler hiç koşmaz")


ENV_EXEMPT = "test-env:none"
GATE_FIX_HINT = ("önerilen: yazacak görevi ekle (nightshift plan add <faz> --kind arch --touch side/deploy --title "
                 "\"Faz çıkışı ortam kapısı (tests.env)\" --after <dağıtım görevi>) ve kullanıcıya gösterip onayı yeniden iste; "
                 "ya da tests.env'i yaz ve dene (nightshift plan check --env); ortamsız çalışma yalnız kullanıcının kararıyla "
                 f"(arch/decisions.yaml subject: {ENV_EXEMPT})")


def gate_missing(cfg, root: Path | None = None) -> bool:
    """Servisleri olan (dağıtım betiği ya da veritabanı paketi) ama ortam kapısı tanımlamamış proje."""
    services = any((d / "deploy/scripts/dev/start-services.sh").exists() for d in {cfg.project, root or cfg.project}) \
        or (cfg.src / "infra/database").exists()
    return not (cfg.manifest.get("tests") or {}).get("env") and services


def lock_missing(cfg) -> str | None:
    """`uv run` kilit dosyası commit'te yoksa her worktree'de onu yazar: tester ağacı kirli bulur, her iş durur."""
    m = re.match(r"\s*(?:env\s+)?(?:\w+=\S*\s+)*uv run\b(?:.*?--project[= ](\S+))?",
                 str((cfg.manifest.get("tests") or {}).get("run") or ""))
    if not m:
        return None
    proj = (m.group(1) or "").removeprefix("./").rstrip("/")
    lock = f"{proj}/uv.lock" if proj else "uv.lock"
    git = lambda *args: subprocess.run(["git", *args], cwd=cfg.project, capture_output=True).returncode == 0
    if git("cat-file", "-e", f"HEAD:{lock}") or git("check-ignore", "-q", lock):   # yok sayılan kilit ağacı kirletmez
        return None
    where = f" --project {proj}" if proj else ""
    return (f"kilit dosyası commit'te yok: {lock} (test kapısı `uv run` onu her worktree'de yazar, tester ağacı kirli bulur ve "
            f"her iş durur): `uv lock{where}`, sonra commit'le")


def gate_step(c, project, name: str, line: str, seconds: float) -> tuple[int | None, str]:
    """Ortam kapısı adımı: çıktı boruya değil dosyaya gider (arka plana bırakılan servis boruyu tutup kapıyı kilitlemesin)."""
    log = project.locks / f"env-gate-{name}.log"   # git dışı (çıktıda adres ya da parola olabilir)
    log.parent.mkdir(parents=True, exist_ok=True)
    print(f"ortam kapısı ({name}): {line}", flush=True)
    import shlex
    rc, _ = c.run_limited(f"(\n{line}\n) > {shlex.quote(str(log))} 2>&1", project.root, seconds)   # satır sonu: komuttaki # yorumu kapatır
    tail = "\n  ".join([ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()][-15:]) if log.exists() else ""
    return rc, tail


def env_down(c, pl: _pl().Plan, project) -> None:
    """tests.env down adımı. Kapı ortamı açık bırakmaz; başarısız kapanış uyarıdır."""
    _, cfg, _ = pl.std()
    env = ((cfg.manifest.get("tests") or {}).get("env") if cfg else None) or {}
    if not env.get("down"):
        return
    limit = float(project.setting("gate_timeout_minutes"))
    drc, dtail = gate_step(c, project, "down", c.in_app(pl.prefix, env["down"]), limit * 60)
    if drc != 0:
        print("uyarı: ortam kapısı (down) " + ("süre sınırını aştı" if drc is None else f"başarısız (çıkış {drc})")
              + "; servisler açık kalmış olabilir" + (f":\n  {dtail}" if dtail else ""), flush=True)


def run_suite(c, pl: _pl().Plan, project, label: str, stake: str, shutdown: bool = True) -> tuple[int, str, str] | str:
    """Bütün test takımını ana dalda bir kez koşar: (çıkış, çıktı, sınır) ya da tests.run yoksa açıklama. tests.env varsa
    önce ortamı kaldırır ve göçleri koşar, testleri env.run ile (servis adresleriyle) koşar, en sonda her durumda ortamı
    kapatır. Bildirim, ortam ya da süre sorunu ret olur (label: koşunun adı, stake: reddin sonu); kalan testler çıkış kodudur."""
    import signal
    _, cfg, _ = pl.std()
    bad = pl.manifest_error()
    if bad:   # bozuk bildirim testsiz geçiş olmaz
        raise c.Refuse(f"{label} koşulamadı, {stake}: {bad}", c.EXIT_LIMIT)
    tests = (cfg.manifest.get("tests") or {}) if cfg else {}
    if not tests.get("run"):
        return f"{label} koşulmadı: architecture.yaml tests.run tanımlı değil"
    root = c.tests_root(cfg.manifest)   # kapıdaki gibi göreli (uygulamada uygulama klasörüne göre)
    env = tests.get("env") or {}
    line = c.in_app(pl.prefix, exit_command(c, str(env.get("run") or tests["run"]), str(root)))
    limit = float(project.setting("gate_timeout_minutes"))
    if pl.env_gate_missing():   # onaydan sonra yazılan veritabanı paketi: koşu sürer, uyarı görünür
        print(f"uyarı: {GATE_MISSING}", flush=True)

    def stop(signum, _frame):   # SIGTERM/SIGHUP (ör. çağıranın süre aşımı): KeyboardInterrupt gibi; adım öldürülür, down koşar
        raise KeyboardInterrupt(f"sinyal {signum}")
    old = {s: signal.signal(s, stop) for s in (signal.SIGTERM, signal.SIGHUP)} if env else {}
    try:
        for step in ("up", "migrate"):   # ortam kapısı: sistem gerçekten kalkar, göçler ileri ve geri koşar
            if env.get(step):
                rc, tail = gate_step(c, project, step, c.in_app(pl.prefix, env[step]), limit * 60)
                if rc != 0:
                    raise c.Refuse(f"ortam kapısı ({step}) " + ("süre sınırını aştı" if rc is None else f"başarısız (çıkış {rc})")
                                   + f"; {stake}:\n  {tail}", c.EXIT_LIMIT)
        print(f"{label}: {line}", flush=True)
        rc, out = c.run_limited(line, project.root, limit * 60, capture=True)
    finally:
        try:
            if shutdown and env.get("down"):   # mutasyon önce koşacaksa çağıran kapatır
                env_down(c, pl, project)
        finally:
            for s, h in old.items():
                signal.signal(s, h)
    if rc is None:
        raise c.Refuse(f"{label} süre sınırını aştı ({limit:g} dk); {stake}", c.EXIT_LIMIT)
    return rc, out, line


def check_env(c, pl: _pl().Plan, project) -> int:
    """Ortam kapısını faz çıkışı olmadan bir kez koşar: kurulumda tests.env'in gerçekten çalıştığı görülür."""
    _, cfg, _ = pl.std()
    if cfg is None or not (cfg.manifest.get("tests") or {}).get("env"):
        raise c.Refuse("tests.env tanımlı değil (architecture.yaml): up, migrate, run, down yaz, sonra yeniden dene", c.EXIT_LIMIT)
    res = run_suite(c, pl, project, "ortam kapısı denemesi", "ortam kapısı çalışmıyor")
    if isinstance(res, str):
        raise c.Refuse(res, c.EXIT_LIMIT)
    rc, out, _ = res
    env = cfg.manifest["tests"]["env"]
    done = ", ".join({"up": "ortam kalktı", "migrate": "göçler koştu"}[k] for k in ("up", "migrate") if env.get(k)) or "ortam adımı yok"
    tail = "\n  ".join([ln for ln in out.splitlines() if ln.strip()][-15:])
    if rc != 0:
        print(f"{done}; testler kalıyor (çıkış {rc}):\n  {tail}")
        return 1
    count, _ = skipped_tests(out)
    print(f"ortam kapısı çalışıyor: {done}, testler geçti"
          + (f" ({count} atlanan test: ortam eksik olabilir, nedenine bak)" if count else ", atlanan yok"))
    return 0


def phase_docs(c, project, ph: dict) -> list[str]:
    """Fazın değiştirdiği sözleşmeyi kaynak gösteren, aynı aralıkta değişmeyen belgeler. close notu ayrıca durur."""
    bases = [r["base"] for r in project.records() if r.get("task") in ph.get("tasks", {}) and r.get("base")]
    rc, start = c.git(["merge-base", "--octopus", *bases], project.root) if bases else (1, "")
    if rc != 0 or not start:
        return []
    changed = c.git(["diff", "--name-only", "--relative", start], project.root)[1].split()
    return c.docs_to_review(project.root, changed)
