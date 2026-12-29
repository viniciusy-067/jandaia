"""Preferências do próprio app, em ~/.config/jandaia/app.json, e o início com o sistema."""

import json
import os
import re
from pathlib import Path

from . import APP_ID
from .profiles import atomic_write, config_path


def load(path):
    try:
        data = json.loads(path.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def path():
    return config_path().with_name("app.json")


def get(key, default=None):
    return load(path()).get(key, default)


def put(key, value):
    atomic_write(path(), json.dumps({**load(path()), key: value}, ensure_ascii=False).encode())


# ---------- início com o sistema ----------
def autostart_path():
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "autostart" / f"{APP_ID}.desktop"


def program():
    """O arquivo que abre este Jandaia: AppImage, pacote instalado ou pasta do projeto."""
    if os.environ.get("APPIMAGE"):
        return os.environ["APPIMAGE"]
    root = Path(__file__).resolve().parent.parent
    return "/usr/bin/jandaia" if root == Path("/usr/share/jandaia") else str(root / "bin/jandaia")


def entry(target):
    # O valor passa por duas leituras: a do arquivo .desktop e a da linha de comando.
    quoted = re.sub(r'([\\"`$])', r"\\\1", target).replace("%", "%%").replace("\\", "\\\\")
    plain = target.replace("\\", "\\\\")
    return ("[Desktop Entry]\nType=Application\nName=Jandaia\nComment=Ícone na barra\n"
            f'Exec="{quoted}" --background\nTryExec={plain}\nIcon={APP_ID}\nTerminal=false\n')


def autostart():
    try:
        text = autostart_path().read_text("utf-8")
    except (OSError, ValueError):
        return False
    # As ferramentas do sistema desligam o programa com estas linhas, sem apagar o arquivo.
    return not re.search(r"^(Hidden=true|X-GNOME-Autostart-enabled=false)\s*$", text, re.M)


def set_autostart(value):
    if value:
        atomic_write(autostart_path(), entry(program()).encode())
    else:
        autostart_path().unlink(missing_ok=True)


def refresh_autostart():
    """Corrige o caminho se o AppImage mudou de lugar."""
    if autostart() and autostart_path().read_text("utf-8") != entry(program()):
        set_autostart(True)
