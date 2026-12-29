"""Leituras da placa por NVML e /proc, sem dependências externas."""

import ctypes as C
import re
import subprocess
from pathlib import Path


def static_info():
    """Dados que não precisam acordar a placa."""
    info = {}
    for f in sorted(Path("/proc/driver/nvidia/gpus").glob("*/information")):
        for line in f.read_text().splitlines():
            k, _, v = line.partition(":")
            info[k.strip()] = v.strip()
        break
    try:
        m = re.search(r"\b(\d{3}\.\d+(?:\.\d+)?)\b", Path("/proc/driver/nvidia/version").read_text())
        info["driver"] = m[1] if m else None
    except OSError:
        info["driver"] = None
    return info


def suspended():
    bus = static_info().get("Bus Location")
    try:
        return Path(f"/sys/bus/pci/devices/{bus}/power/runtime_status").read_text().strip() == "suspended"
    except OSError:
        return False


def driver_package():
    """(pacote, versão instalada, versão disponível) em sistemas com apt."""
    try:
        out = subprocess.run(["dpkg-query", "-W", "-f", "${Package} ${Version} ${db:Status-Abbrev}\n",
                              "nvidia-driver-*"], capture_output=True, text=True, timeout=10).stdout
        for line in out.splitlines():
            m = re.match(r"(nvidia-driver-\d+\S*) (\S+) ii", line)
            if m:
                policy = subprocess.run(["apt-cache", "policy", m[1]], capture_output=True, text=True,
                                        timeout=20, env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"}).stdout
                c = re.search(r"Candidate: (\S+)", policy)
                return m[1], m[2], c[1] if c else m[2]
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def plausible_power(watts, limit):
    """Algumas placas de notebook informam consumo impossível em repouso."""
    if watts is None or watts < 0 or (limit and watts > limit * 1.5):
        return None
    return watts


class _Util(C.Structure):
    _fields_ = [("gpu", C.c_uint), ("memory", C.c_uint)]


class _Mem(C.Structure):
    _fields_ = [("total", C.c_ulonglong), ("free", C.c_ulonglong), ("used", C.c_ulonglong)]


class Monitor:
    """Abra só enquanto a tela de desempenho estiver visível: com a NVML
    aberta, a placa de um notebook não consegue dormir."""

    def __init__(self, index=0):
        self.lib = C.CDLL("libnvidia-ml.so.1")
        if self.lib.nvmlInit_v2() != 0:
            raise OSError("não foi possível falar com o driver NVIDIA")
        self.dev = C.c_void_p()
        if self.lib.nvmlDeviceGetHandleByIndex_v2(C.c_uint(index), C.byref(self.dev)) != 0:
            self.close()
            raise OSError("nenhuma placa NVIDIA encontrada")

    def close(self):
        self.lib.nvmlShutdown()

    def _uint(self, name, *args):
        out = C.c_uint()
        ok = getattr(self.lib, name)(self.dev, *args, C.byref(out)) == 0
        return out.value if ok else None

    def read(self):
        util, mem, low, high = _Util(), _Mem(), C.c_uint(), C.c_uint()
        has_util = self.lib.nvmlDeviceGetUtilizationRates(self.dev, C.byref(util)) == 0
        has_mem = self.lib.nvmlDeviceGetMemoryInfo(self.dev, C.byref(mem)) == 0
        has_lim = self.lib.nvmlDeviceGetPowerManagementLimitConstraints(
            self.dev, C.byref(low), C.byref(high)) == 0
        limit = high.value / 1000 if has_lim else None
        power = self._uint("nvmlDeviceGetPowerUsage")
        return {
            "temp": self._uint("nvmlDeviceGetTemperature", C.c_uint(0)),
            "gpu": util.gpu if has_util else None,
            "mem_used": mem.used if has_mem else None,
            "mem_total": mem.total if has_mem else None,
            "clock": self._uint("nvmlDeviceGetClockInfo", C.c_uint(0)),
            "mem_clock": self._uint("nvmlDeviceGetClockInfo", C.c_uint(2)),
            "fan": self._uint("nvmlDeviceGetFanSpeed"),
            "power": plausible_power(None if power is None else power / 1000, limit),
            "power_limit": limit,
        }
