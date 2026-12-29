"""Procura, baixa, confere e instala versões novas do Jandaia.

Usa a página de versões, e não a API do GitHub, que limita as consultas por
endereço de internet. Nada além do pedido da página é enviado.
"""

import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import __version__
from .profiles import atomic_write, config_path

REPO = "https://github.com/viniciusy-067/jandaia"
RAW = "https://raw.githubusercontent.com/viniciusy-067/jandaia"
DAY = 24 * 3600
MAX_SIZE = 300 * 1024 ** 2
# O Python do AppImage não conhece os certificados de cada distribuição.
CERTS = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
         "/etc/ssl/ca-bundle.pem", "/etc/ssl/cert.pem")


class UpdateError(Exception):
    pass


def number(version):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version or "")
    return tuple(map(int, m.groups())) if m else None


def is_newer(version, current=__version__):
    return bool(number(version)) and number(version) > number(current)


def cache_dir():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "jandaia"


def _load(path):
    try:
        data = json.loads(path.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _options_path():
    return config_path().with_name("app.json")


def enabled():
    return _load(_options_path()).get("check_updates", True) is not False


def set_enabled(value):
    atomic_write(_options_path(), json.dumps({**_load(_options_path()), "check_updates": bool(value)}).encode())


def _open(url, timeout=10):
    cafile = next((c for c in CERTS if os.path.exists(c)), None)
    request = urllib.request.Request(url, headers={"User-Agent": "Jandaia"})
    return urllib.request.urlopen(request, timeout=timeout, context=ssl.create_default_context(cafile=cafile))


def latest():
    """Número da última versão publicada."""
    try:
        with _open(f"{REPO}/releases/latest") as r:
            found = re.search(r"/releases/tag/v(\d+\.\d+\.\d+)$", r.geturl())
    except (OSError, ValueError) as e:
        raise UpdateError("não foi possível consultar a página de versões") from e
    if not found:
        raise UpdateError("a página de versões respondeu de um jeito inesperado")
    return found[1]


def check(force=False):
    """Versão nova ou None. Consulta a internet no máximo uma vez por dia."""
    state = cache_dir() / "update.json"
    saved = _load(state)
    checked = saved.get("checked")
    recent = isinstance(checked, (int, float)) and 0 <= time.time() - checked < DAY
    if recent and not force:
        version = saved.get("version")
        version = version if isinstance(version, str) else None
    else:
        version = latest()
        atomic_write(state, json.dumps({"checked": time.time(), "version": version}).encode())
    return version if is_newer(version) else None


def notes(version):
    """Texto do CHANGELOG desta versão até a instalada, ou vazio."""
    try:
        with _open(f"{RAW}/v{version}/CHANGELOG.md") as r:
            text = r.read(512 * 1024).decode("utf-8", "replace")
    except (OSError, ValueError):
        return ""
    parts = re.findall(r"^## \[(\d+\.\d+\.\d+)\][^\n]*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    chosen = [body.strip() for v, body in parts if is_newer(v) and number(v) <= number(version)]
    text = re.sub(r"^#+ *(.+)$", r"\1:", "\n\n".join(chosen), flags=re.M)
    return re.sub(r"^- ", "• ", text, flags=re.M).replace("**", "").replace("`", "")


def kind():
    """Como este Jandaia foi instalado: appimage, deb ou None (só abrir a página)."""
    image = os.environ.get("APPIMAGE")
    if image:
        ok = os.path.isfile(image) and os.access(os.path.dirname(os.path.realpath(image)), os.W_OK)
        return "appimage" if ok else None
    if Path(__file__).resolve().is_relative_to("/usr/share/jandaia") and shutil.which("pkexec") \
            and shutil.which("apt-get"):
        return "deb"
    return None


def download(version, how, progress=lambda part: None):
    """Baixa o pacote e só devolve o caminho se o SHA256 conferir."""
    name = {"appimage": "Jandaia-x86_64.AppImage", "deb": "jandaia.deb"}[how]
    base = f"{REPO}/releases/download/v{version}"
    folder = cache_dir() / "download"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    target = folder / name
    try:
        with _open(f"{base}/SHA256SUMS") as r:
            sums = dict(reversed(line.split(maxsplit=1)) for line in
                        r.read(65536).decode("ascii").splitlines() if line.strip())
        expected = sums[name].lower()
        digest, done = hashlib.sha256(), 0
        with _open(f"{base}/{name}", timeout=30) as r, open(target, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            while block := r.read(256 * 1024):
                done += len(block)
                if done > MAX_SIZE:
                    raise UpdateError("o arquivo é maior do que o esperado")
                f.write(block)
                digest.update(block)
                if total:
                    progress(min(done / total, 1))
    except (OSError, ValueError, KeyError) as e:
        shutil.rmtree(folder, ignore_errors=True)
        raise UpdateError("o download falhou; tente de novo mais tarde") from e
    except UpdateError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    if digest.hexdigest() != expected:
        shutil.rmtree(folder, ignore_errors=True)
        raise UpdateError("o arquivo baixado não confere e foi descartado")
    return target


def install_appimage(path, image=None):
    """Troca o AppImage por inteiro; se algo falhar, o atual continua lá."""
    image = Path(image or os.environ["APPIMAGE"]).resolve()
    new = image.with_name(f".{image.name}.novo")
    try:
        shutil.copyfile(path, new)
        new.chmod(image.stat().st_mode | 0o755)
        os.replace(new, image)
    except OSError as e:
        new.unlink(missing_ok=True)
        raise UpdateError("não foi possível trocar o arquivo do AppImage") from e
    return str(image)


def install_deb(path, version, root=("pkexec",)):
    info = subprocess.run(["dpkg-deb", "-f", str(path), "Package", "Version"], capture_output=True, text=True)
    if info.stdout.split() != ["Package:", "jandaia", "Version:", version]:
        raise UpdateError("o pacote baixado não é o esperado")
    r = subprocess.run([*root, "apt-get", "install", "-y", "-o", "DPkg::Lock::Timeout=60", str(path)],
                       capture_output=True, text=True, start_new_session=True)
    if r.returncode in (126, 127):
        raise UpdateError("a permissão não foi concedida")
    if r.returncode:
        print(r.stdout, r.stderr)
        raise UpdateError("a instalação falhou; veja se há outra instalação em andamento")
    return "/usr/bin/jandaia"


def update(version, how, progress=lambda part: None, root=("pkexec",)):
    """Baixa e instala. Devolve o programa que deve ser reaberto."""
    path = download(version, how, progress)
    try:
        return install_appimage(path) if how == "appimage" else install_deb(path, version, root)
    finally:
        shutil.rmtree(path.parent, ignore_errors=True)


def reopen(program):
    """Abre a versão nova assim que esta fechar (só uma cópia roda por vez)."""
    subprocess.Popen(["/bin/sh", "-c", 'while kill -0 "$1" 2>/dev/null; do sleep 0.2; done; exec "$2"',
                      "sh", str(os.getpid()), program],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
