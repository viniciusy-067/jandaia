"""Versões do driver NVIDIA oferecidas pela distribuição. Só consulta."""

import re
import shutil
import subprocess
from dataclasses import dataclass

NAME = re.compile(r"nvidia-driver(?:-(\d+)(-server)?(-open)?)?")


@dataclass(frozen=True)
class Driver:
    package: str
    version: str = ""  # versão que seria instalada hoje
    installed: str = ""  # versão instalada, ou vazio
    recommended: bool = False

    @property
    def branch(self):
        m = NAME.fullmatch(self.package)
        return int(m[1]) if m and m[1] else 0

    @property
    def server(self):
        return "-server" in self.package

    @property
    def open(self):
        return self.package.endswith("-open")

    @property
    def title(self):
        name = f"Driver {self.branch}" if self.branch else "Driver NVIDIA"
        return name + (" para servidores" if self.server else "")

    @property
    def update(self):
        return bool(self.installed and self.version and self.installed != self.version)


def short(version):
    """580.196.07-0ubuntu0.24.04.1 vira 580.196.07."""
    return re.sub(r"^\d+:", "", version).split("-")[0]


def _run(*command, timeout=40):
    try:
        return subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout,
                              env={"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"}).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def parse_devices(text):
    """Saída de `ubuntu-drivers devices`: {pacote: recomendado}."""
    found = {}
    for line in text.splitlines():
        m = re.match(r"driver\s*:\s*(\S+)\s+-\s+(.*)", line)
        if m and NAME.fullmatch(m[1]):
            found[m[1]] = "recommended" in m[2].split()
    return found


def parse_policy(text):
    """Saída de `apt-cache policy`: {pacote: (instalada, disponível)}."""
    found, name = {}, None
    for line in text.splitlines():
        if m := re.fullmatch(r"(\S+):", line):
            name = m[1]
            found[name] = ["", ""]
        elif name and (m := re.match(r"  (Installed|Candidate): (\S+)$", line)):
            found[name][m[1] == "Candidate"] = m[2]
    return {k: tuple(v) for k, v in found.items()}


def installed_packages():
    out = _run("dpkg-query", "-W", "-f", "${db:Status-Abbrev}|${Package}\n", "nvidia-driver*")
    return [p for s, _, p in (line.partition("|") for line in out.splitlines())
            if s.strip() == "ii" and NAME.fullmatch(p)]


def available():
    """Lista do mais novo para o mais antigo; vazia onde não há apt."""
    if not shutil.which("apt-cache"):
        return []
    offered = parse_devices(_run("ubuntu-drivers", "devices"))
    names = sorted({*offered, *installed_packages()})
    if not names:
        return []
    policy = parse_policy(_run("apt-cache", "policy", *names))
    drivers = []
    for name in names:
        installed, version = (("" if v == "(none)" else v) for v in policy.get(name, ("", "")))
        if installed or version:
            drivers.append(Driver(name, version, installed, offered.get(name, False)))
    return sorted(drivers, key=lambda d: (d.server, -d.branch, not d.open))


def summary(drivers):
    """Situação em uma frase, para quem não conhece os números."""
    current = next((d for d in drivers if d.installed), None)
    best = next((d for d in drivers if d.recommended), None)
    if not drivers:
        return "Use o gerenciador de pacotes da sua distribuição."
    if not current:
        return "O driver não foi instalado pelos pacotes do sistema."
    text = (f"Há uma atualização para o seu driver: {short(current.version)}." if current.update
            else f"O driver {current.branch or 'instalado'} está em dia.")
    if best and best.branch > current.branch:
        text += f" O sistema recomenda o driver {best.branch} para a sua placa."
    return text


def news(drivers):
    """Identifica a novidade para esta placa, ou vazio se não há o que fazer."""
    current = next((d for d in drivers if d.installed), None)
    if not current:
        return ""
    best = next((d for d in drivers if d.recommended and d.branch > current.branch), None)
    target = best or (current if current.update else None)
    return f"{target.package} {target.version}" if target else ""
