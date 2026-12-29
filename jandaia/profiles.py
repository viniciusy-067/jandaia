"""Perfis salvos em ~/.config/jandaia/profiles.json."""

import json
import os
import tempfile
from pathlib import Path

from .catalog import APP, clean


def config_path():
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "jandaia" / "profiles.json"


def atomic_write(path, data):
    """Grava por inteiro ou não grava: nunca deixa um arquivo pela metade."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".jandaia-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


class Profiles:
    def __init__(self, path=None):
        self.path = Path(path or config_path())
        self.globals, self.games = {}, {}
        try:
            data = json.loads(self.path.read_text("utf-8"))
        except FileNotFoundError:
            return
        except ValueError:
            # Guarda o arquivo estragado em vez de sobrescrevê-lo depois.
            self.path.replace(self.path.with_suffix(".json.invalido"))
            return
        if isinstance(data, dict):
            self.globals = clean(data.get("global"))
            games = data.get("games")
            if isinstance(games, dict):
                self.games = {str(k): clean(g) for k, g in games.items()}

    def save(self):
        data = {"version": 1, "global": self.globals,
                "games": {k: g for k, g in self.games.items() if g}}
        atomic_write(self.path, json.dumps(data, indent=2, ensure_ascii=False).encode())

    def effective(self, appid):
        """Global com as escolhas do jogo por cima."""
        return {**self.globals, **self.games.get(str(appid), {})}

    def global_value(self, key):
        return self.globals.get(key, APP)
