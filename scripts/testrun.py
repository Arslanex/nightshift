"""Test koşusu: ortam hatası, bağlanılamayan adres ve koşulamayan komut.
archmap.py yükler; doğrudan çalıştırılmaz. Yalnız stdlib."""
from __future__ import annotations

import re
import subprocess

# Testin kendisi değil, koştuğu ortam hazır değil: veritabanı, kuyruk ya da başka bir servise bağlanılamadı.
ENV_DOWN = re.compile(
    r"Connection refused|ConnectionRefusedError|ECONNREFUSED|could not connect to server|connection to server at .{0,80}failed"
    r"|Cannot connect to the Docker daemon|Temporary failure in name resolution|nodename nor servname provided"
    r"|Name or service not known|Error \d+ connecting to", re.I)


SECTION = re.compile(r"^_{3,} (.+?) _{3,}$", re.M)      # pytest: her kalan ya da hatalı testin bölüm başlığı
ASSERTED = re.compile(r"^E\s+(AssertionError|assert\b)", re.M)


def _env_line(text: str) -> str | None:
    """Metin bir ortam hatasıyla bitiyorsa o satır; test bir doğrulamada kaldıysa (assert) None."""
    if ASSERTED.search(text):
        return None
    m = ENV_DOWN.search(text)
    if not m:
        return None
    start = text.rfind("\n", 0, m.start()) + 1
    end = text.find("\n", m.end())
    return text[start:end if end >= 0 else None].strip()


def env_down(output: str) -> str | None:
    """Koşu yalnız ortam yüzünden kaldıysa ilk ortam hatası satırı; tek bir test bile başka sebeple kaldıysa None.
    pytest çıktısında her kalan test ayrı bölümdür ve hepsi ortam hatası olmalı; bölüm yoksa tüm çıktıya bakılır."""
    heads = list(SECTION.finditer(output))
    if not heads:
        return _env_line(output)
    tail = re.search(r"^=+ short test summary info =+$", output, re.M)
    stop = tail.start() if tail else len(output)
    notes = []
    for i, h in enumerate(heads):
        if h.start() >= stop:
            break
        end = min(heads[i + 1].start() if i + 1 < len(heads) else stop, stop)
        notes.append(_env_line(output[h.end():end]))
    return "\n".join(notes) if notes and all(notes) else None  # her kalan testin ortam satırı


ENDPOINT = re.compile(r"\(\s*'?([\w.:-]+?)'?\s*,\s*(\d{2,5})\s*[,)]"     # ('127.0.0.1', 5432) / ('::1', 5432, 0, 0)
                      r"|server at \"([\w.:-]+)\"(?: \([^)]*\))?, port (\d{2,5})"  # psycopg: server at "localhost" (::1), port 5432
                      r"|(?:\b|(?<=@))((?:localhost|\d{1,3}(?:\.\d{1,3}){3}|[\w-]+(?:\.[\w-]+)+|(?<=connecting to )[\w-]+|(?<=@)[\w-]+)):(\d{2,5})\b")  # localhost:6379, @db:5432
SOURCE_EXT = {"sql", "yml", "yaml", "toml", "ini", "cfg", "json", "html", "txt", "md", "py", "pyi", "js", "mjs", "ts", "tsx", "jsx", "go", "rb", "java", "kt", "rs", "php", "cs", "c", "h", "cpp"}
KNOWN_PORTS = {"5432": "PostgreSQL", "6379": "Redis", "3306": "MySQL", "27017": "MongoDB", "5672": "RabbitMQ",
               "9200": "Elasticsearch", "11211": "Memcached"}


def endpoints(text: str) -> list[str]:
    """Bağlanılamayan adresler (host:port), sırayla ve tekrarsız. Hangi servis olduğu tahmin edilmez; yalnız
    varsayılan portu bilinen servis adı yanına 'varsayılan portu' diye yazılır."""
    out: list[str] = []
    for m in ENDPOINT.finditer(text):
        host, port = next((m.group(i), m.group(i + 1)) for i in (1, 3, 5) if m.group(i))
        if host.rpartition(".")[2] in SOURCE_EXT:  # base.py:3311 dosya satırıdır, adres değil
            continue
        item = f"{host}:{port}" + (f" ({KNOWN_PORTS[port]} varsayılan portu)" if port in KNOWN_PORTS else "")
        if item not in out:
            out.append(item)
    return out


def run_tests(cfg, template: str, ids: list[str]) -> tuple[bool | None, str]:
    """(True, "") geçti, (False, "") kaldı, (None, neden) koşulamadı: ortam hazır değil."""
    if not ids:
        return True, ""
    cmd = template.replace("{ids}", " ".join(_q(i) for i in ids))
    res = subprocess.run(cmd, shell=True, cwd=cfg.project, capture_output=True, text=True)
    if res.returncode == 0:
        return True, ""
    out = res.stdout + "\n" + res.stderr
    note = env_down(out)
    if note:
        return None, note
    broken = run_broken(res.returncode, out)
    return (None, "komut: " + broken) if broken else (False, "")


BROKEN = re.compile(r"(ModuleNotFoundError: .*|No module named .*|ImportError: .*|ImportError while importing .*|command not found.*|"
                    r"No such file or directory.*|ERROR: (?:usage|file or directory not found).*|no tests ran.*|"
                    r"SyntaxError: .*)", re.I)


def run_broken(code: int, output: str) -> str | None:
    """Test komutu hiç test koşmadıysa (yorumlayıcı ya da modül yok, import ya da toplama hatası, pytest 2-5, kabuk 126/127)
    ilk hata satırı: bu "kaldı" değil "koşulamadı"dır. Testler koşup kaldıysa None."""
    if code == 1 and re.search(r"\b\d+ (?:passed|failed)\b", output) and \
            not re.search(r"^ERROR collecting|errors? during collection", output, re.M):
        return None   # testler koştu, en az biri kaldı: gerçek "kaldı"
    m = BROKEN.search(output)
    if m:
        return m.group(1).strip()[:200]
    if code in (2, 3, 4, 5, 126, 127):
        line = next((ln.strip() for ln in output.splitlines() if ln.strip()), "")
        return f"çıkış {code}" + (f": {line[:180]}" if line else "")
    return None


def _q(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"
