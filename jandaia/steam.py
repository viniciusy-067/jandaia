"""Leitura da biblioteca da Steam e ligação dos jogos ao jandaia-run."""

import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from . import runners
from .profiles import atomic_write

ID64_BASE = 76561197960265728
# A Steam em Flatpak fica de fora: ela não enxerga o jandaia-run e o jogo não abriria.
ROOTS = (".steam/steam", ".steam/debian-installation", ".local/share/Steam")
APPS_PATH = ("userlocalconfigstore", "software", "valve", "steam", "apps")
TOOLS = re.compile(r"^(Proton[ -]|Steam Linux Runtime|Steamworks Common|SteamVR$)", re.I)
TOKEN = re.compile(r'"((?:\\.|[^"\\])*)"|([{}])|//[^\n]*', re.S)


class SteamError(Exception):
    pass


def unescape(s):
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m[1], m[1]), s, flags=re.S)


def escape(s):
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")


def _tokens(text):
    for m in TOKEN.finditer(text):
        if m[1] is not None:
            yield "str", m[1], m.span(1)
        elif m[2]:
            yield m[2], m[2], m.span()


def walk(text):
    """Percorre o VDF: (caminho, valor, span). Blocos geram valor None,
    com o span apontando para a chave '{' de abertura."""
    path, key = [], None
    for kind, raw, span in _tokens(text):
        if kind == "str":
            if key is None:
                key = unescape(raw)
            else:
                yield tuple(path + [key]), unescape(raw), span
                key = None
        elif kind == "{":
            if key is None:
                raise SteamError("arquivo da Steam em formato inesperado")
            path.append(key)
            key = None
            yield tuple(path), None, span
        else:
            if not path or key is not None:
                raise SteamError("arquivo da Steam em formato inesperado")
            path.pop()
    if path or key is not None:
        raise SteamError("arquivo da Steam incompleto")


def _lower(path):
    return tuple(p.lower() for p in path)


def get_launch_options(text):
    n = len(APPS_PATH)
    return {p[n]: v for p, v, _ in walk(text)
            if v is not None and len(p) == n + 2 and _lower(p[:n]) == APPS_PATH
            and p[-1].lower() == "launchoptions"}


def set_launch_options(text, appid, value):
    """Troca só as opções de um jogo e preserva o resto byte a byte."""
    app = APPS_PATH + (str(appid),)
    apps_open = app_open = None
    # list() lê até o fim: um arquivo cortado é recusado antes de qualquer troca
    for p, v, span in list(walk(text)):
        low = _lower(p)
        if low == app + ("launchoptions",) and v is not None:
            return text[:span[0]] + escape(value) + text[span[1]:]
        if v is None and low == APPS_PATH:
            apps_open = span[1]
        elif v is None and low == app:
            app_open = span[1]
    line = f'"LaunchOptions"\t\t"{escape(value)}"'
    if app_open is not None:
        return text[:app_open] + "\n\t\t\t\t\t\t" + line + text[app_open:]
    if apps_open is not None:
        block = f'\n\t\t\t\t\t"{appid}"\n\t\t\t\t\t{{\n\t\t\t\t\t\t{line}\n\t\t\t\t\t}}'
        return text[:apps_open] + block + text[apps_open:]
    raise SteamError("a lista de jogos não foi encontrada no arquivo da Steam")


RUN = re.compile(r'(?:"[^"]*jandaia-run"|\S*jandaia-run)(?:\s+--)?\s+')


def is_linked(options):
    return "jandaia-run" in options


def uses(options, runner):
    return f'"{runner}" ' in options


def link(options, runner):
    """Coloca o jandaia-run logo antes de %command%, mantendo o que já havia."""
    options = unlink(options)
    cmd = f'"{runner}" %command%'
    if "%command%" in options:
        return options.replace("%command%", cmd, 1)
    return f"{cmd} {options}".strip()


def unlink(options):
    cleaned = RUN.sub("", options, count=1).strip()
    return "" if cleaned == "%command%" else cleaned


@dataclass
class Game:
    appid: str
    name: str
    path: Path
    cover: Path | None = None
    header: Path | None = None


class Steam:
    def __init__(self, home=None):
        self.home = Path(home or Path.home())
        self.root = next((p.resolve() for p in (self.home / r for r in ROOTS)
                          if (p / "steamapps").is_dir()), None)

    def libraries(self):
        if not self.root:
            return []
        found = [self.root]
        try:
            text = (self.root / "steamapps/libraryfolders.vdf").read_text("utf-8", "replace")
            for p, v, _ in walk(text):
                if v and p[-1].lower() == "path" and Path(v).resolve() not in found:
                    found.append(Path(v).resolve())
        except (OSError, SteamError):
            pass
        return found

    def games(self):
        games = {}
        for lib in self.libraries():
            for manifest in (lib / "steamapps").glob("appmanifest_*.acf"):
                try:
                    data = {p[-1].lower(): v for p, v, _ in
                            walk(manifest.read_text("utf-8", "replace")) if v is not None and len(p) == 2}
                except (OSError, SteamError):
                    continue
                appid, name = data.get("appid", ""), data.get("name", "")
                if not appid.isdigit() or not name or TOOLS.match(name):
                    continue
                games[appid] = Game(appid, name, lib / "steamapps/common" / data.get("installdir", ""),
                                    self._art(appid, "library_600x900.jpg"),
                                    self._art(appid, "library_header.jpg")
                                    or self._art(appid, "header.jpg")
                                    or self._art(appid, "library_hero.jpg"))
        return sorted(games.values(), key=lambda g: g.name.casefold())

    def _art(self, appid, name):
        folder = self.root / "appcache/librarycache" / appid
        return next(iter(sorted(folder.rglob(name))), None) if folder.is_dir() else None

    # ---------- runners ----------
    def _tools(self):
        """{nome interno: (nome, pasta)} dos runners instalados."""
        found = {}
        for lib in self.libraries():
            for folder in sorted((lib / "steamapps/common").glob("Proton*")):
                if not (folder / "proton").is_file():
                    continue
                m = re.search(r"(\d+)\.(\d+)", folder.name)
                if m:  # "Proton 11.0" é proton_11, e "Proton 6.3" é proton_63
                    names = [f"proton_{m[1]}{m[2]}", f"proton_{m[1]}"]
                else:  # "Proton - Experimental" é proton_experimental
                    names = ["proton_" + folder.name.split()[-1].lower()]
                for name in names:
                    found.setdefault(name, (folder.name, folder))
        extra = os.environ.get("STEAM_EXTRA_COMPAT_TOOLS_PATHS", "").split(":")
        for base in [self.root / "compatibilitytools.d", Path("/usr/share/steam/compatibilitytools.d"),
                     *(Path(p) for p in extra if p)]:
            for vdf in sorted(base.glob("*/compatibilitytool.vdf")):
                try:
                    items = list(walk(vdf.read_text("utf-8", "replace")))
                except (OSError, SteamError):
                    continue
                for p, v, _ in items:
                    if len(p) == 3 and v is None and p[1].lower() == "compat_tools":
                        data = {q[-1].lower(): w for q, w, _ in items if q[:3] == p and w is not None}
                        found[p[2]] = (data.get("display_name") or p[2],
                                       vdf.parent / data.get("install_path", "."))
        return found

    def _chosen_tools(self):
        """{appid: nome interno} escolhido na Steam; "0" vale para os demais."""
        try:
            text = (self.root / "config/config.vdf").read_text("utf-8", "replace")
            return {p[-2]: v for p, v, _ in walk(text)
                    if v and len(p) > 2 and p[-3].lower() == "compattoolmapping" and p[-1].lower() == "name"}
        except (OSError, SteamError):
            return {}

    def _last_proton(self, game):
        """Pasta do Proton usado da última vez, anotada por ele mesmo."""
        library = game.path.parent.parent
        try:
            text = (library / "compatdata" / game.appid / "config_info").read_text("utf-8", "replace")
        except OSError:
            return None
        for line in text.splitlines():
            m = re.match(r"(/.+?)/(?:files|dist)/", line)
            if m and Path(m[1], "proton").is_file():
                return Path(m[1])
        return None

    def runner(self, game):
        """Runner com que a Steam deve abrir o jogo. Na dúvida, Runner()."""
        chosen, tools = self._chosen_tools(), self._tools()

        def tool(name):
            if name in tools:
                title, folder = tools[name]
                if (folder / "proton").is_file():
                    return runners.proton(folder, title)
                return runners.Runner(name=title)
            return runners.Runner(name=name)
        if game.appid in chosen:
            return tool(chosen[game.appid])
        systems = runners.platforms(game.path)
        if systems == {"linux"}:
            return runners.Runner(runners.NATIVE)
        if "linux" not in systems:
            last = self._last_proton(game)
            if last:
                return runners.proton(last)
            if systems and "0" in chosen:
                return tool(chosen["0"])
        return runners.Runner()

    def running(self):
        for comm in Path("/proc").glob("[0-9]*/comm"):
            try:
                if comm.read_text().strip() == "steam":
                    return True
            except OSError:
                continue
        return False

    def config_file(self):
        """localconfig.vdf da conta usada por último."""
        if not self.root:
            raise SteamError("a Steam não foi encontrada")
        users = self.root / "userdata"
        try:
            for p, v, _ in walk((self.root / "config/loginusers.vdf").read_text("utf-8", "replace")):
                if p[-1].lower() == "mostrecent" and v == "1":
                    f = users / str(int(p[1]) - ID64_BASE) / "config/localconfig.vdf"
                    if f.is_file():
                        return f
        except (OSError, SteamError, ValueError):
            pass
        files = [f for f in users.glob("*/config/localconfig.vdf") if f.parts[-3] != "0"]
        if not files:
            raise SteamError("entre na sua conta da Steam ao menos uma vez")
        return max(files, key=lambda f: f.stat().st_mtime)

    def _read(self):
        # newline="" evita converter quebras de linha do arquivo original
        with open(self.config_file(), encoding="utf-8", errors="surrogateescape", newline="") as f:
            return f.read()

    def launch_options(self):
        return get_launch_options(self._read())

    def change(self, appids, transform):
        """Aplica transform(opções) aos jogos. A Steam precisa estar fechada,
        porque ela regrava este arquivo ao sair."""
        if self.running():
            raise SteamError("feche a Steam antes de continuar")
        path, text = self.config_file(), self._read()
        current, new = get_launch_options(text), text
        for appid in appids:
            before = current.get(appid, "")
            after = transform(before)
            if after != before:
                new = set_launch_options(new, appid, after)
        if new == text:
            return
        check = get_launch_options(new)
        if any(check.get(a, "") != transform(current.get(a, "")) for a in appids):
            raise SteamError("a conferência do arquivo falhou; nada foi alterado")
        shutil.copy2(path, path.with_name(f"localconfig.vdf.jandaia-{time.strftime('%Y%m%d-%H%M%S')}"))
        for old in sorted(path.parent.glob("localconfig.vdf.jandaia-*"))[:-5]:
            old.unlink()
        atomic_write(path, new.encode("utf-8", "surrogateescape"))
