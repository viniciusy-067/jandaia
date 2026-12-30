"""jandaia-run: aplica o perfil e entrega o processo ao jogo.

Regra principal: um erro do Jandaia nunca pode impedir o jogo de abrir.
"""

import os
import re
import shutil
import sys


def find_appid(argv, environ):
    for arg in argv:
        m = re.fullmatch(r"AppId=(\d+)", arg)
        if m:
            return m.group(1)
    for name in ("SteamAppId", "SteamGameId"):
        if environ.get(name, "").isdigit() and environ[name] != "0":
            return environ[name]
    return None


def prepare(argv, environ, profiles, has_program):
    from . import runners
    from .catalog import build_launch
    appid = find_appid(argv, environ)
    values = profiles.effective(appid) if appid else profiles.globals
    try:
        runner = runners.from_command(argv, environ)
    except Exception as e:  # noqa: BLE001
        print(f"jandaia-run: runner não identificado ({e})", file=sys.stderr)
        runner = runners.Runner()
    extra, wrap = build_launch(values, has_program, runner, runners.driver_has_updater())
    # O que a pessoa escreveu à mão na Steam tem prioridade sobre o perfil.
    return wrap + argv, {**extra, **environ}


def main():
    argv = sys.argv[1:]
    if argv[:1] == ["--"]:
        argv = argv[1:]
    if not argv:
        print("Uso: jandaia-run [--] %command%", file=sys.stderr)
        return 2
    command, env = argv, dict(os.environ)
    try:
        from .profiles import Profiles
        command, env = prepare(argv, env, Profiles(), lambda n: shutil.which(n) is not None)
    except Exception as e:  # noqa: BLE001
        print(f"jandaia-run: perfil ignorado ({e})", file=sys.stderr)
    try:
        os.execvpe(command[0], command, env)
    except OSError as e:
        if command != argv:
            try:
                os.execvp(argv[0], argv)
            except OSError as again:
                e = again
        print(f"jandaia-run: {argv[0]}: {e}", file=sys.stderr)
        return 127
