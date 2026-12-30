"""Catálogo de ajustes e tradução deles para o ambiente do jogo.

Para criar um ajuste novo: acrescente um Setting em SETTINGS e trate o valor
em build_launch(). A interface é montada a partir desta lista.
"""

from dataclasses import dataclass

from . import runners
from .runners import Runner

APP = "app"  # o próprio jogo decide

NVAPI = "DXVK_NVAPI_DRS_"


@dataclass(frozen=True)
class Setting:
    key: str
    group: str
    title: str
    help: str
    options: tuple  # ((valor, rótulo), ...); o primeiro é sempre APP
    needs: str = ""  # programa externo necessário

    def label(self, value):
        return dict(self.options).get(value, value)


_APP = (APP, "Controlado pelo aplicativo")
_PRESETS = tuple((p, f"Predefinição {p.upper()}") for p in "mlkjfe")

SETTINGS = (
    Setting("dlss_dll", "DLSS", "Substituição do DLSS: versão",
            "Usa a versão mais nova no lugar da que veio com o jogo.",
            (_APP, ("latest", "Mais recente"))),
    Setting("dlss_mode", "DLSS", "Substituição do DLSS: modo de super resolução",
            "Força a qualidade em jogos que já têm DLSS.",
            (_APP, ("dlaa", "DLAA"), ("quality", "Qualidade"), ("balanced", "Equilibrado"),
             ("performance", "Desempenho"), ("ultra_performance", "Ultradesempenho"))),
    Setting("dlss_preset", "DLSS", "Substituição do DLSS: predefinição do modelo",
            "Escolhe o modelo de IA. Nem todo Proton tem todos.",
            (_APP, ("latest", "Recomendada")) + _PRESETS),
    Setting("dlss_indicator", "DLSS", "Indicador do DLSS na tela",
            "Mostra se está ativo. Fica gravado até você escolher Ocultar.",
            (_APP, ("on", "Mostrar"), ("off", "Ocultar"))),
    Setting("smooth_motion", "DLSS", "Smooth Motion",
            "Gera quadros extras pelo driver. Depende do modelo da placa; não combine com a geração de quadros do jogo.",
            (_APP, ("on", "Ativado"))),
    Setting("fps_limit", "Tela e quadros", "Taxa máxima de quadros",
            "Limita o FPS para reduzir calor, ruído e consumo.",
            (_APP,) + tuple((str(n), f"{n} FPS") for n in
                            (30, 40, 45, 60, 72, 75, 90, 100, 120, 141, 144, 165, 180, 240)),
            needs="mangohud"),
    Setting("vsync", "Tela e quadros", "Sincronização vertical",
            "Evita cortes na imagem. Rápida reduz o atraso, mas usa mais a placa.",
            (_APP, ("on", "Ativada"), ("off", "Desativada"), ("fast", "Rápida"),
             ("adaptive", "Adaptável")),
            needs="mangohud"),
    Setting("gsync", "Tela e quadros", "G-SYNC / taxa variável (OpenGL)",
            "Permite ou bloqueia a taxa de atualização variável em jogos OpenGL.",
            (_APP, ("on", "Permitir"), ("off", "Bloquear"))),
    Setting("anisotropic", "Imagem", "Filtragem anisotrópica",
            "Deixa mais nítidas as texturas vistas de lado, como o asfalto ao longe.",
            (_APP, ("2", "2x"), ("4", "4x"), ("8", "8x"), ("16", "16x")),
            needs="mangohud"),
    Setting("sharpen", "Imagem", "Nitidez da imagem",
            "Filtro de nitidez do próprio driver.",
            (_APP, ("off", "Desativada"), ("25", "Leve"), ("50", "Média"), ("75", "Forte"))),
    Setting("gpu", "Desempenho", "Processador gráfico preferencial",
            "Em notebooks com duas placas, escolhe qual roda o jogo.",
            (_APP, ("nvidia", "Processador NVIDIA de alto desempenho"),
             ("integrated", "Gráficos integrados"))),
    Setting("threaded", "Desempenho", "Otimização segmentada (OpenGL)",
            "Divide o trabalho do driver entre núcleos do processador.",
            (_APP, ("on", "Ativada"), ("off", "Desativada"))),
    Setting("shader_cache", "Desempenho", "Tamanho do cache de sombreador",
            "Um cache maior evita recompilar sombreadores e reduz engasgos.",
            (_APP, ("10", "10 GB"), ("50", "50 GB"), ("unlimited", "Ilimitado"))),
    Setting("gamemode", "Desempenho", "Modo de jogo do sistema",
            "Pede ao Linux para priorizar o desempenho enquanto o jogo está aberto.",
            (_APP, ("on", "Ativado")), needs="gamemoderun"),
    Setting("overlay", "Sobreposição", "Estatísticas na tela",
            "Mostra FPS, temperatura e uso durante o jogo.",
            (_APP, ("fps", "Só FPS"), ("full", "Completa"), ("off", "Desativada")),
            needs="mangohud"),
)

BY_KEY = {s.key: s for s in SETTINGS}


def clean(values):
    """Descarta chaves e valores desconhecidos de um perfil."""
    if not isinstance(values, dict):
        return {}
    return {k: v for k, v in values.items()
            if k in BY_KEY and isinstance(v, str) and v in dict(BY_KEY[k].options)}


def problems(values, runner, has_program=lambda name: True, driver_updater=False):
    """{ajuste: aviso} do que foi escolhido e não funciona neste runner."""
    v = {k: x for k, x in clean(values).items() if x != APP}
    out = {}
    if runner.kind == runners.NATIVE:
        for key in ("dlss_dll", "dlss_mode", "dlss_preset"):
            out[key] = "Não funciona neste jogo: ele é nativo do Linux, e este ajuste precisa do Proton."
        if not has_program("mangohud"):
            out["fps_limit"] = "Sem o MangoHud, não funciona em jogos nativos do Linux."
    elif runner.kind == runners.PROTON:
        if runner.lacks(runners.DRS):
            for key in ("dlss_mode", "dlss_preset"):
                out[key] = f"Não funciona no {runner.name}: escolha um Proton mais novo na Steam."
        if runner.lacks(runners.INDICATOR):
            out["dlss_indicator"] = f"Pode não funcionar no {runner.name}: escolha um Proton mais novo na Steam."
        if driver_updater and runner.lacks(runners.UPDATER) and runner.lacks(runners.DLSS_UPGRADE):
            out["dlss_dll"] = (f"Pode não funcionar no {runner.name} com este driver. "
                               "Use o Proton Experimental ou o Proton-GE.")
    return {k: text for k, text in out.items() if k in v}


def build_launch(values, has_program=lambda name: True, runner=Runner(), driver_updater=False):
    """Devolve (variáveis de ambiente, comandos que envolvem o jogo).

    Com o runner desconhecido, aplica tudo: uma variável a mais não atrapalha.
    """
    v = {k: x for k, x in clean(values).items() if x != APP}
    env, wrap, hud = {}, [], []

    if runner.kind == runners.NATIVE:
        for key in ("dlss_dll", "dlss_mode", "dlss_preset"):
            v.pop(key, None)
    if v.get("dlss_dll") == "latest":
        has = runner.features or ()
        if runners.DLSS_UPGRADE in has and not (driver_updater and runners.UPDATER in has):
            env["PROTON_DLSS_UPGRADE"] = "1"
        else:
            env["PROTON_ENABLE_NGX_UPDATER"] = "1"
            if runners.DRS in has:
                # Sem isto, o driver baixa a versão nova, mas o jogo segue com a dele.
                for part in ("SR", "RR", "FG"):
                    env[f"{NVAPI}NGX_DLSS_{part}_OVERRIDE"] = "on"
    if "dlss_mode" in v or "dlss_preset" in v:
        env[NVAPI + "NGX_DLSS_SR_OVERRIDE"] = "on"
    if "dlss_mode" in v:
        env[NVAPI + "NGX_DLSS_SR_MODE"] = v["dlss_mode"]
    if "dlss_preset" in v:
        env[NVAPI + "NGX_DLSS_SR_OVERRIDE_RENDER_PRESET_SELECTION"] = "render_preset_" + v["dlss_preset"]
    if "dlss_indicator" in v:
        show = v["dlss_indicator"] == "on"
        env["DXVK_NVAPI_SET_NGX_DEBUG_OPTIONS"] = (
            "DLSSIndicator=1024,DLSSGIndicator=2" if show else "DLSSIndicator=0,DLSSGIndicator=0")
        if show:
            env["__NGX_SHOW_INDICATOR"] = "1024"
    if v.get("smooth_motion") == "on":
        env["NVPRESENT_ENABLE_SMOOTH_MOTION"] = "1"

    if "gsync" in v:
        flag = "1" if v["gsync"] == "on" else "0"
        env["__GL_GSYNC_ALLOWED"] = env["__GL_VRR_ALLOWED"] = flag
    if "sharpen" in v:
        if v["sharpen"] == "off":
            env["__GL_SHARPEN_ENABLE"] = "0"
        else:
            env["__GL_SHARPEN_ENABLE"] = "1"
            env["__GL_SHARPEN_VALUE"] = v["sharpen"]
    if v.get("gpu") == "nvidia":
        env.update({"__NV_PRIME_RENDER_OFFLOAD": "1",
                    "__GLX_VENDOR_LIBRARY_NAME": "nvidia",
                    "__VK_LAYER_NV_optimus": "NVIDIA_only"})
    elif v.get("gpu") == "integrated":
        env.update({"__NV_PRIME_RENDER_OFFLOAD": "0",
                    "__GLX_VENDOR_LIBRARY_NAME": "mesa",
                    "__VK_LAYER_NV_optimus": "non_NVIDIA_only"})
    if "threaded" in v:
        env["__GL_THREADED_OPTIMIZATIONS"] = "1" if v["threaded"] == "on" else "0"
    if v.get("shader_cache") == "unlimited":
        env["__GL_SHADER_DISK_CACHE_SKIP_CLEANUP"] = "1"
    elif "shader_cache" in v:
        env["__GL_SHADER_DISK_CACHE_SIZE"] = str(int(v["shader_cache"]) * 1024 ** 3)

    if "fps_limit" in v:
        hud.append("fps_limit=" + v["fps_limit"])
    if "vsync" in v:
        vk, gl = {"adaptive": (0, -1), "off": (1, 0), "fast": (2, 0), "on": (3, 1)}[v["vsync"]]
        hud += [f"vsync={vk}", f"gl_vsync={gl}"]
    if "anisotropic" in v:
        hud.append("af=" + v["anisotropic"])
    overlay = v.get("overlay")
    if has_program("mangohud") and (hud or overlay in ("fps", "full")):
        if overlay == "fps":
            hud.append("fps_only=1")
        elif overlay == "full":
            hud += ["gpu_stats", "gpu_temp", "cpu_stats", "cpu_temp", "vram", "ram", "fps", "frametime"]
        else:
            hud.append("no_display=1")
        env["MANGOHUD_CONFIG"] = ",".join(hud)
        wrap.append("mangohud")
    elif "fps_limit" in v:
        # Alternativa sem MangoHud, só para jogos do Windows. O DXVK atual não lê
        # mais DXVK_FRAME_RATE; o VKD3D-Proton cuida do DirectX 12.
        if runner.kind != runners.NATIVE:
            rate = v["fps_limit"]
            env["DXVK_CONFIG"] = f"dxgi.maxFrameRate={rate};d3d9.maxFrameRate={rate}"
            env["DXVK_FRAME_RATE"] = env["VKD3D_FRAME_RATE"] = rate

    if v.get("gamemode") == "on" and has_program("gamemoderun"):
        wrap.insert(0, "gamemoderun")
    return env, wrap
