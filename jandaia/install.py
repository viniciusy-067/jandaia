"""Lançador fixo na pasta da pessoa.

A Steam chama sempre ~/.local/share/jandaia/bin/jandaia-run. Ele repassa ao
Jandaia instalado ou, se o Jandaia não existir mais, só abre o jogo. Assim,
desinstalar o app nunca impede um jogo de abrir.
"""

import os
import shlex
import shutil
from pathlib import Path

from .profiles import atomic_write

SHIM = """#!/bin/sh
# Criado pelo Jandaia. Pode ficar aqui mesmo depois de desinstalar:
# sem o Jandaia, este arquivo apenas abre o jogo.
[ "$1" = "--" ] && shift
target={target}
if [ -x "$target" ] && [ -x /usr/bin/python3 ]; then
    exec "$target" "$@"
fi
exec "$@"
"""


def base_dir(home=None):
    return Path(home or Path.home()) / ".local/share/jandaia"


def shim_path(home=None):
    return base_dir(home) / "bin/jandaia-run"


def _write(path, data, mode):
    if not path.exists() or path.read_bytes() != data:
        atomic_write(path, data)
    path.chmod(mode)


def _target(home):
    package = Path(__file__).resolve().parent
    if os.environ.get("APPIMAGE"):
        # A pasta do AppImage some quando o app fecha: guarda uma cópia.
        copy = base_dir(home) / "app"
        for name in ("__init__.py", "catalog.py", "profiles.py", "runner.py", "runners.py"):
            _write(copy / "jandaia" / name, (package / name).read_bytes(), 0o644)
        _write(copy / "bin/jandaia-run", (package.parent / "bin/jandaia-run").read_bytes(), 0o755)
        return copy / "bin/jandaia-run"
    local = package.parent / "bin/jandaia-run"
    return local if local.exists() else Path(shutil.which("jandaia-run") or "/usr/bin/jandaia-run")


def install_shim(home=None):
    """Cria ou atualiza o lançador e devolve o caminho dele."""
    if not Path("/usr/bin/python3").exists():
        raise OSError("instale o python3 do sistema para usar os ajustes nos jogos")
    path = shim_path(home)
    _write(path, SHIM.format(target=shlex.quote(str(_target(home)))).encode(), 0o755)
    return str(path)
