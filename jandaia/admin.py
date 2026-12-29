"""Pede ao jandaia-helper ações que precisam de senha de administrador."""

import os
import shutil
import stat
import subprocess

HELPER = "/usr/libexec/jandaia-helper"
BROKEN = 6  # a instalação começou e não terminou bem
MESSAGES = {
    126: "a permissão não foi concedida",
    127: "a permissão não foi concedida",
    2: "esta versão do sistema não reconhece o pedido",
    3: "outro programa está instalando ou atualizando pacotes; tente de novo em instantes",
    5: "o sistema recusou a troca; nada foi alterado",
    BROKEN: "a instalação não terminou bem",
}
# Em todos estes casos, nada foi alterado.
REASONS = {
    "interrompida": "há uma instalação interrompida no sistema; veja a Saúde do driver",
    "indisponivel": "não há um módulo pronto deste driver para o seu kernel",
    "espaco": "é preciso ter pelo menos 3 GB livres no disco do sistema",
    "dependencias": "o sistema não conseguiu combinar este driver com os outros pacotes",
    "remocao": "a troca removeria outros programas",
    "download": "o download falhou; confira a internet e tente de novo",
    "instalacao": "o sistema recusou a instalação, e o driver atual continua instalado",
    "nada": "este driver já está instalado e em dia",
    "historico": "não há um driver anterior registrado",
}


class AdminError(Exception):
    def __init__(self, text, code=0):
        super().__init__(text)
        self.code = code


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


def run(action, *args, progress=lambda stage, percent: None):
    """progress recebe a etapa (conferindo, baixando ou instalando) e a porcentagem."""
    p = subprocess.Popen(["pkexec", HELPER, action, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
    output, reason = [], None
    with p:
        for line in p.stdout:
            word, *rest = line.split() or [""]
            if word == "@etapa" and len(rest) == 2 and rest[1].isdigit():
                progress(rest[0], int(rest[1]))
            elif word == "@motivo" and rest and rest[0] in REASONS:
                reason = REASONS[rest[0]] + (f": {', '.join(rest[1:])}" if rest[1:] else "")
            else:
                output.append(line)
    if p.returncode:
        print("".join(output))
        raise AdminError(reason or MESSAGES.get(p.returncode, "o sistema não conseguiu concluir o pedido"),
                         p.returncode)
    return "".join(output)
