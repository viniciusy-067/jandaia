"""Descobre o runner de um jogo (Proton, Wine ou nenhum) e o que ele aceita.

Nada aqui depende de uma lista de versões: os recursos são lidos dos arquivos
do próprio runner. Assim, um Proton novo ou de outra pessoa funciona sem
atualizar o Jandaia. Para acompanhar um recurso novo, acrescente-o em scan().
"""

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

NATIVE, PROTON, WINE, UNKNOWN = "native", "proton", "wine", "unknown"

# Recursos de um Proton
DRS = "drs"                    # DXVK-NVAPI aceita os ajustes do driver (0.9 ou mais novo)
INDICATOR = "indicator"        # DXVK-NVAPI liga e desliga o indicador do DLSS
UPDATER = "updater"            # leva o atualizador do driver (nvngx_update.exe) ao jogo
DLSS_UPGRADE = "dlss_upgrade"  # baixa o DLSS por conta própria (PROTON_DLSS_UPGRADE)

LIBS = ("files/lib", "files/lib64", "dist/lib", "dist/lib64")
NVAPI = ("wine/nvapi/x86_64-windows/nvapi64.dll", "wine/nvapi/nvapi64.dll")
DRIVER_LIBS = ("/usr/lib/x86_64-linux-gnu", "/usr/lib64", "/usr/lib")


@dataclass(frozen=True)
class Runner:
    kind: str = UNKNOWN
    name: str = ""
    features: frozenset | None = None  # None: não foi possível saber

    def lacks(self, feature):
        """Só é verdade com certeza: na dúvida, o ajuste é aplicado."""
        return self.features is not None and feature not in self.features


def _read(path):
    try:
        return Path(path).read_bytes()
    except OSError:
        return b""


@lru_cache(maxsize=32)
def scan(folder):
    """Recursos do Proton desta pasta, ou None se ela não puder ser lida."""
    folder = Path(folder)
    script = _read(folder / "proton")
    nvapi = next((d for lib in LIBS for f in NVAPI if (d := _read(folder / lib / f))), b"")
    if not script or not nvapi:
        return None
    found = {DRS: b"DXVK_NVAPI_DRS_" in nvapi,
             INDICATOR: b"DXVK_NVAPI_SET_NGX_DEBUG_OPTIONS" in nvapi,
             UPDATER: b"nvngx_update.exe" in script,
             DLSS_UPGRADE: b"PROTON_DLSS_UPGRADE" in script}
    return frozenset(k for k, v in found.items() if v)


def proton(folder, name=""):
    return Runner(PROTON, name or Path(folder).name, scan(str(folder)))


def from_command(argv, environ):
    """O runner que a Steam está usando agora, pelo comando que ela montou."""
    for arg in argv:
        base = os.path.basename(arg)
        if base == "proton":
            return proton(os.path.dirname(arg))
        if re.fullmatch(r"wine(64)?(-preloader)?", base):
            return Runner(WINE, "Wine")
        if base == "umu-run":
            folder = environ.get("PROTONPATH", "")
            return proton(folder) if os.path.isdir(folder) else Runner(PROTON, "Proton")
    # Sem runner, só é nativo com certeza se a Steam abriu e não há .exe envolvido.
    steam = any(a == "SteamLaunch" or re.fullmatch(r"AppId=\d+", a) for a in argv)
    if steam and not any(a.lower().endswith((".exe", ".bat", ".msi")) for a in argv):
        return Runner(NATIVE)
    return Runner()


def driver_has_updater(libs=DRIVER_LIBS):
    """O driver 620 passou o atualizador do DLSS para um programa à parte."""
    return any(os.path.exists(f"{d}/nvidia/wine/nvngx_update.exe") for d in libs)


def platforms(folder, depth=3, limit=5000):
    """Sistemas dos programas que estão na pasta do jogo: {"linux", "windows"}."""
    found, seen, root = set(), 0, str(folder)
    for where, dirs, files in os.walk(root):
        if where[len(root):].count(os.sep) >= depth:
            dirs.clear()
        for name in files:
            seen += 1
            if name.lower().endswith(".exe"):
                found.add("windows")
            elif "linux" not in found and (
                    "." not in name or name.endswith((".x86_64", ".x86", ".bin"))):
                try:
                    with open(os.path.join(where, name), "rb") as f:
                        if f.read(4) == b"\x7fELF":
                            found.add("linux")
                except OSError:
                    pass
        if len(found) == 2 or seen > limit:
            break
    return found
