"""Pede ao jandaia-helper ações que precisam de senha de administrador."""

import os
import shutil
import stat
import subprocess

HELPER = "/usr/libexec/jandaia-helper"
MESSAGES = {
    126: "a permissão não foi concedida",
    127: "a permissão não foi concedida",
    2: "esta versão do sistema não reconhece o pedido",
    3: "outro programa está instalando ou atualizando pacotes; tente de novo em instantes",
}


class AdminError(Exception):
    pass


def available():
    """O AppImage fica de fora: o programa que roda como administrador precisa
    pertencer ao sistema, e não estar em um arquivo que qualquer programa altera."""
    if os.environ.get("APPIMAGE") or not shutil.which("pkexec"):
        return False
    try:
        info = os.lstat(HELPER)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022


def run(action, *args):
    r = subprocess.run(["pkexec", HELPER, action, *args], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, errors="replace", start_new_session=True)
    if r.returncode:
        print(r.stdout, r.stderr)
        raise AdminError(MESSAGES.get(r.returncode, "o sistema não conseguiu concluir o pedido"))
    return r.stdout
