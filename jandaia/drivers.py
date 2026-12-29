"""Versões do driver NVIDIA oferecidas pela distribuição. Só consulta, sem senha."""

import json
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

HISTORY = Path("/var/lib/jandaia/driver-history.json")  # escrito pelo jandaia-helper
NAME = re.compile(r"nvidia-driver(?:-(\d+)(-server)?(-open)?)?")


@dataclass(frozen=True)
class Driver:
    package: str
    version: str = ""  # versão que seria instalada hoje
    installed: str = ""  # versão instalada, ou vazio
    recommended: bool = False
    ready: bool = False  # tem módulo pronto para o kernel: pode ser instalado pelo app

    @property
    def branch(self):
        m = NAME.fullmatch(self.package)
        if m and m[1]:
            return int(m[1])
        # Fora do Ubuntu, o número da série só aparece na versão.
        m = re.match(r"\d{3}(?=\.)", short(self.installed or self.version))
        return int(m[0]) if m else 0

    @property
    def server(self):
        return "-server" in self.package

    @property
    def open(self):
        return self.package.endswith("-open")

    @property
    def kind(self):
        """Tipo do módulo, ou vazio quando o nome do pacote não diz."""
        if self.open or "-open-driver-" in self.package:
            return "Módulo aberto"
        m = NAME.fullmatch(self.package)
        return "Módulo proprietário" if m and m[1] else ""

    @property
    def title(self):
        name = f"Driver {self.branch}" if self.branch else "Driver NVIDIA"
        return name + (" para servidores" if self.server else "")

    @property
    def update(self):
        return bool(self.installed and self.version and self.installed != self.version)


def short(version):
    """580.196.07-0ubuntu0.24.04.1 vira 580.196.07."""
    return re.split(r"[-_]", re.sub(r"^\d+:", "", version))[0]


def _run(*command, timeout=40):
    try:
        return subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout,
                              env={"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                                   "HOME": str(Path.home())}).stdout  # sem HOME, o dnf não abre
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


def parse_ready(text):
    """Saída de `ubuntu-drivers list`: drivers com módulo pronto e assinado."""
    found = re.findall(r"^(\S+), \(kernel modules provided by \S+\)$", text, re.M)
    return {name for name in found if NAME.fullmatch(name)}


def previous(drivers):
    """Pacote do último driver usado que não é o atual, ou vazio."""
    try:
        data = json.loads(HISTORY.read_text("utf-8"))
        names = [e["package"] for e in data]
    except (OSError, ValueError, TypeError, KeyError):
        return ""
    current = next((d.package for d in drivers if d.installed), None)
    return next((n for n in reversed(names) if isinstance(n, str) and NAME.fullmatch(n) and n != current), "")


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


def family(root="/"):
    """Família da distribuição: ubuntu, debian, fedora, arch, suse ou vazio."""
    try:
        text = Path(root, "etc/os-release").read_text("utf-8", "replace")
    except OSError:
        return ""
    names = {w for v in re.findall(r"^ID(?:_LIKE)?=(.*)$", text, re.M) for w in v.strip("\"' ").split()}
    # Os derivados do Ubuntu também citam o Debian: a ordem importa.
    return next((f for f in ("ubuntu", "debian", "fedora", "arch", "suse") if f in names), "")


def _newer(a, b):
    def order(v):
        return [int(n) for n in re.findall(r"\d+", v)]
    return order(a) > order(b)


def _merge(installed, offered):
    """Junta {pacote: versão} instalados e oferecidos. Só o número do driver conta: um pacote refeito
    para outro kernel não é uma versão nova, e uma lista antiga não pode oferecer uma versão menor."""
    found = []
    for name in {**offered, **installed}:
        old, new = short(installed.get(name, "")), short(offered.get(name, ""))
        found.append(Driver(name, old if old and not _newer(new, old) else new, old))
    # Com um driver instalado, os pacotes das outras séries só confundiriam.
    return sorted([d for d in found if d.installed] or found, key=lambda d: -d.branch)


def parse_pairs(text):
    """Linhas "pacote|versão"; se um pacote se repete, fica a versão mais nova."""
    found = {}
    for line in text.splitlines():
        name, sep, version = line.strip().partition("|")
        if sep and version and (name not in found or _newer(short(version), short(found[name]))):
            found[name] = version
    return found


def _fedora():
    names = ("akmod-nvidia", "akmod-nvidia-580xx", "akmod-nvidia-470xx")
    # -C usa a lista que o sistema já baixou: a consulta não espera a internet.
    commands = (("rpm", "-q", "--qf", "%{NAME}|%{VERSION}\n", *names),
                ("dnf", "-q", "-C", "repoquery", "--qf", "%{name}|%{version}\n", *names))
    return _merge(*(parse_pairs(_run(*c)) for c in commands))


def parse_pacman(text):
    """Saída de `pacman -Si`: {pacote: versão}."""
    return dict(re.findall(r"^Name\s*: (\S+)\nVersion\s*: (\S+)$", text, re.M))


def _arch():
    # O nvidia-utils tem a versão do driver; os pacotes do módulo mudam com cada kernel.
    installed = dict(re.findall(r"^(nvidia(?:-\d+xx)?-utils) (\S+)$", _run("pacman", "-Q"), re.M))
    return _merge(installed, parse_pacman(_run("pacman", "-Si", "nvidia-utils")))


def parse_zypper(text):
    """Saída de `zypper --xmlout search -s`, no formato de parse_pairs."""
    return "\n".join(f"{n}|{v}" for n, v in re.findall(r'<solvable [^>]*?name="([^"]+)"[^>]*? edition="([^"]+)"', text))


def _suse():
    # As séries até a G05 usam o nome nvidia-gfxG05.
    kmp = r"^(nvidia-(?:(?:open-)?driver-G\d\d(?:-signed)?|gfxG\d\d))(?:-cuda)?-kmp-\w+\|"

    def pairs(text):
        return parse_pairs(re.sub(kmp, r"\1|", "\n".join(l for l in text.splitlines() if re.match(kmp, l)), flags=re.M))
    listed = _run("zypper", "-q", "-n", "--no-refresh", "--xmlout", "search", "-s", "-t", "package", "nvidia-*-kmp-*")
    return _merge(pairs(_run("rpm", "-qa", "--qf", "%{NAME}|%{VERSION}\n", "nvidia-*")), pairs(parse_zypper(listed)))


@dataclass(frozen=True)
class Guide:
    """Caminho oficial para quem não pode instalar pelo Jandaia."""
    text: str
    url: str
    command: str = ""  # só para atualizar um driver que já veio dos pacotes do sistema


OLD_CARDS = "O pacote certo depende da placa: as GTX 900 e 10 e as mais antigas precisam de uma série anterior."
DEBIAN_OLD = ("O driver do repositório do Debian está sem manutenção, tem falhas de segurança conhecidas e não aceita as "
              "RTX 50.")
GUIDES = {
    "ubuntu": ("Use o programa Drivers adicionais do sistema, ou o pacote .deb do Jandaia, que instala por esta página.",
               "https://documentation.ubuntu.com/server/how-to/graphics/install-nvidia-drivers/",
               "sudo apt update && sudo apt upgrade"),
    "debian": (f"{DEBIAN_OLD} Veja no guia o driver indicado para a sua placa.",
               "https://wiki.debian.org/NvidiaGraphicsDrivers", "sudo apt update && sudo apt upgrade"),
    "fedora": (f"O driver vem do repositório RPM Fusion. {OLD_CARDS}",
               "https://rpmfusion.org/Howto/NVIDIA", "sudo dnf upgrade --refresh"),
    "arch": (f"O driver está no repositório oficial. {OLD_CARDS}",
             "https://wiki.archlinux.org/title/NVIDIA", "sudo pacman -Syu"),
    "suse": (f"O driver vem do repositório da NVIDIA para o openSUSE. {OLD_CARDS}",
             "https://en.opensuse.org/SDB:NVIDIA_drivers", "sudo zypper update"),
    "": ("Prefira o driver do gerenciador de pacotes da sua distribuição. O arquivo .run da NVIDIA pode parar de "
         "funcionar quando o sistema atualiza.", "https://www.nvidia.com/en-us/drivers/unix/", ""),
}


def guide(found, root="/"):
    name = family(root)
    text, url, command = GUIDES[name]
    current = next((d for d in found if d.installed), None)
    if not current:
        return Guide(text, url)
    if Path(root, "run/ostree-booted").exists():
        command = "rpm-ostree upgrade" if name == "fedora" else ""
    elif name == "suse":
        system = Path(root, "etc/os-release").read_text("utf-8", "replace").lower()
        if re.search("micro|aeon|kalpa", system):  # também citam o Tumbleweed
            command = ""  # o sistema é somente leitura e se atualiza sozinho
        elif re.search("tumbleweed|slowroll", system):
            command = "sudo zypper dup"
    # A série 580 é a mais antiga que a NVIDIA ainda mantém.
    warning = f"{DEBIAN_OLD} O guia mostra as alternativas. " if name == "debian" and current.branch < 580 else ""
    if not command:
        return Guide("O driver é atualizado junto com o sistema.", url)
    return Guide(f"{warning}O driver é atualizado junto com o sistema. Rode no terminal e reinicie depois:", url, command)


def available():
    """Lista do mais novo para o mais antigo; vazia onde o sistema não informa."""
    for name, program, query in (("fedora", "rpm", _fedora), ("arch", "pacman", _arch), ("suse", "zypper", _suse)):
        if family() == name:
            return query() if shutil.which(program) else []
    if not shutil.which("apt-cache"):
        return []
    # Cada consulta leva alguns segundos: as duas rodam ao mesmo tempo.
    with ThreadPoolExecutor() as pool:
        devices, listed = pool.map(lambda what: _run("ubuntu-drivers", what), ("devices", "list"))
    offered, ready = parse_devices(devices), parse_ready(listed)
    # O Debian não tem o ubuntu-drivers, e o pacote dele não leva número.
    names = sorted({*offered, *installed_packages()} or {"nvidia-driver"})
    policy = parse_policy(_run("apt-cache", "policy", *names))
    drivers = []
    for name in names:
        installed, version = (("" if v == "(none)" else v) for v in policy.get(name, ("", "")))
        if installed or version:
            drivers.append(Driver(name, version, installed, offered.get(name, False), name in ready))
    return sorted(drivers, key=lambda d: (d.server, -d.branch, not d.open))


def summary(drivers):
    """Situação em uma frase, para quem não conhece os números."""
    current = next((d for d in drivers if d.installed), None)
    best = next((d for d in drivers if d.recommended), None)
    if not drivers:
        return "O driver da NVIDIA não foi encontrado nos pacotes do sistema."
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
