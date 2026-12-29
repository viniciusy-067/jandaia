"""Verifica se o driver está bem instalado e se vai continuar funcionando. Só consulta.

Serve para a página Drivers e para conferir o sistema antes e depois de instalar um driver.
"""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .drivers import _run

OK, WARNING, ERROR = "ok", "warning", "error"
NEXT = "Próxima vez que ligar"
SECURE_BOOT = "sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
GB = 1024 ** 3


@dataclass(frozen=True)
class Check:
    title: str
    status: str
    text: str
    blocks: bool = False  # impede instalar um driver


@dataclass(frozen=True)
class Module:
    """O driver gravado no disco para um kernel."""
    version: str = ""
    signer: str = ""


def _read(path):
    try:
        return path.read_text("utf-8", "replace")
    except OSError:
        return ""


def has_card(root):
    for device in (root / "sys/bus/pci/devices").glob("*"):
        if _read(device / "vendor").strip() == "0x10de" and _read(device / "class").startswith("0x03"):
            return True
    return False


def loaded_version(root):
    m = re.search(r"\b(\d{3}\.\d+(?:\.\d+)?)\b", _read(root / "proc/driver/nvidia/version"))
    return m[1] if m else ""


def loaded_modules(root):
    return {line.split()[0] for line in _read(root / "proc/modules").splitlines() if line.strip()}


def secure_boot(root):
    """True, False ou None quando o computador não informa."""
    try:
        data = (root / SECURE_BOOT).read_bytes()
    except OSError:
        return None if (root / "sys/firmware/efi").exists() else False
    return data[4] == 1 if len(data) == 5 else None


def _order(release):
    return [int(p) for p in re.findall(r"\d+", release)]


def next_kernel(root):
    """O kernel que deve abrir na próxima vez que o computador ligar."""
    for link in ("boot/vmlinuz", "vmlinuz"):
        try:
            name = os.path.basename(os.readlink(root / link))
        except OSError:
            continue
        if name.startswith("vmlinuz-"):
            return name[len("vmlinuz-"):]
    found = [p.parent.name for p in (root / "lib/modules").glob("*/modules.dep")]
    return max(found, key=_order, default="")


def module(kernel):
    for name in ("nvidia", "nvidia-current"):  # o Debian usa o segundo nome
        version = _run("modinfo", "-k", kernel, "-F", "version", name).strip()
        if version:
            return Module(version, _run("modinfo", "-k", kernel, "-F", "signer", name).strip())
    return Module()


def _driver(card, loaded, modules, installed):
    title = "Driver em funcionamento"
    if not card:
        return Check(title, WARNING, "Nenhuma placa NVIDIA foi encontrada neste computador.")
    if loaded:
        if installed.version and installed.version != loaded:
            return Check(title, WARNING, f"A versão {installed.version} foi instalada, mas a {loaded} ainda está em "
                                         "uso. Reinicie o computador.")
        return Check(title, OK, f"A versão {loaded} está em uso.")
    if "nouveau" in modules:
        return Check(title, ERROR, "O sistema está usando o nouveau, um driver livre sem os recursos da NVIDIA. "
                                   "Instale o driver recomendado e reinicie.")
    if installed.version:
        return Check(title, ERROR, f"A versão {installed.version} está instalada, mas não foi carregada. Reinicie o "
                                   "computador. Se continuar, veja os outros itens.")
    return Check(title, ERROR, "O driver da NVIDIA não está instalado para o sistema em uso.")


def _next(card, loaded, current, following, now, after):
    title = NEXT
    if not card or not following:
        return None
    if after.version:
        return Check(title, OK, f"O driver está pronto para o kernel {following}.")
    if following == current:
        if not loaded:
            return None  # o item anterior já diz que falta o driver
        return Check(title, ERROR, f"Falta o driver para o kernel {following}, que está em uso. Instale o driver "
                                   "de novo antes de reiniciar.")
    advice = "Instale o driver de novo antes de reiniciar" if now.version else "Instale o driver recomendado"
    return Check(title, ERROR, f"O computador vai abrir com o kernel {following}, que ainda não tem o driver. "
                               f"{advice}, ou a tela pode ficar sem aceleração.")


def _secure_boot(enabled, loaded, now, after):
    title = "Secure Boot"
    if enabled is None:
        return Check(title, OK, "O computador não informou se está ligado.")
    if not enabled:
        return Check(title, OK, "Desligado. Não interfere no driver.")
    if now.version and not loaded:
        why = "não tem assinatura" if not now.signer else "tem uma assinatura que pode não ser aceita"
        return Check(title, ERROR, f"Está ligado, e o driver {why}. Cadastre a chave quando o sistema pedir ao "
                                   "reiniciar (tela azul, Enroll MOK) ou desligue o Secure Boot na BIOS.")
    if after.version and not after.signer:
        return Check(title, WARNING, "Está ligado, e o driver do próximo kernel não tem assinatura. Ele pode não "
                                     "carregar depois de reiniciar.")
    return Check(title, OK, "Ligado, e o driver em uso foi aceito." if loaded else "Ligado.")


def _origin(root, packaged):
    title = "Origem do driver"
    if not any(os.path.lexists(root / "usr/bin" / n) for n in ("nvidia-uninstall", "nvidia-installer")):
        return Check(title, OK, "Não há sinal de driver instalado pelo arquivo .run.")
    if packaged:
        return Check(title, ERROR, "Há dois drivers misturados: o do sistema e o do arquivo .run da NVIDIA. Rode "
                                   "sudo nvidia-uninstall e depois instale o driver recomendado.", blocks=True)
    return Check(title, WARNING, "O driver veio do arquivo .run da NVIDIA, e uma atualização do sistema pode "
                                 "quebrá-lo. Para trocar pelo do sistema, rode antes sudo nvidia-uninstall.", blocks=True)


def _packages(audit):
    title = "Pacotes do sistema"
    if audit is None:
        return None
    if audit.strip():
        return Check(title, ERROR, "Uma instalação foi interrompida. Rode sudo dpkg --configure -a e depois "
                                   "sudo apt --fix-broken install.", blocks=True)
    return Check(title, OK, "Nenhuma instalação ficou pela metade.")


def _space(free_root, free_boot, has_dpkg=True):
    """free_boot é None quando /boot não é uma partição separada."""
    title = "Espaço em disco"
    if free_root < 3 * GB:
        return Check(title, WARNING, f"Restam {free_root / GB:.1f} GB no disco do sistema. Libere pelo menos 3 GB "
                                     "antes de instalar um driver.", blocks=True)
    if free_boot is not None and free_boot < GB / 4:
        how = " com sudo apt autoremove" if has_dpkg else ""
        return Check(title, WARNING, f"Restam {free_boot / 1024 ** 2:.0f} MB em /boot. Remova kernels antigos{how} "
                                     "antes de instalar um driver.", blocks=True)
    return Check(title, OK, f"{free_root / GB:.0f} GB livres.")


def _free(path):
    info = os.statvfs(path)
    return info.f_bavail * info.f_frsize


def check(root="/"):
    """Lista de itens verificados, na ordem de exibição."""
    root = Path(root)
    current = os.uname().release
    # Sem o modinfo não dá para saber o que está no disco: não inventa um problema.
    following = next_kernel(root) if _run("modinfo", "--version") else ""
    loaded, now = loaded_version(root), module(current)
    after = now if following == current else module(following) if following else Module()
    has_dpkg = (root / "var/lib/dpkg/status").exists()
    packaged = bool(re.search(r"^ii ", _run("dpkg-query", "-W", "-f", "${db:Status-Abbrev} ${Package}\n",
                                            "nvidia-driver*"), re.M)) if has_dpkg else False
    card = has_card(root)
    boot = root / "boot"
    found = (_driver(card, loaded, loaded_modules(root), now),
             _next(card, loaded, current, following, now, after),
             _secure_boot(secure_boot(root), loaded, now, after),
             _origin(root, packaged),
             _packages(_run("dpkg", "--audit") if has_dpkg else None),
             _space(_free(root), _free(boot) if os.path.ismount(boot) else None, has_dpkg))
    return [c for c in found if c]


def summary(checks):
    problems = [c for c in checks if c.status != OK]
    if not problems:
        return "Tudo certo com o driver."
    if len(problems) == 1:
        return "1 item precisa de atenção."
    return f"{len(problems)} itens precisam de atenção."
