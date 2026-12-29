"""Usa a interface de verdade contra uma Steam falsa: escolhe, aplica e remove.

Precisa de uma tela (no CI, Xvfb). Sai com 0 se tudo funcionou.
"""

import faulthandler
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

faulthandler.dump_traceback_later(45, exit=True)
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(1))

base = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(base), str(base / "tests")]

tmp = tempfile.TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = tmp.name + "/config"
# O lançador fica na pasta pessoal: usa uma de mentira para não tocar na sua.
os.environ["HOME"] = os.environ.get("UI_CHECK_HOME") or tmp.name

from test_core import VDF  # noqa: E402

from jandaia import app as A  # noqa: E402
from jandaia import steam as S  # noqa: E402
from gi.repository import Gio, GLib  # noqa: E402

root = Path(tmp.name) / ".local/share/Steam"
(root / "steamapps").mkdir(parents=True)
config = root / "userdata/42/config/localconfig.vdf"
config.parent.mkdir(parents=True)
# "10" vem ligado do jeito antigo, da versão 0.1.0
OLD = S.set_launch_options(VDF, "10", '"/usr/bin/jandaia-run" %command%')
config.write_text(OLD)
for appid, name in (("10", "Corrida Serrana"), ("20", "Estrada Longa"), ("30", "Reino de Pedra")):
    (root / f"steamapps/appmanifest_{appid}.acf").write_text(
        f'"AppState"\n{{\n"appid" "{appid}"\n"name" "{name}"\n"installdir" "x"\n}}')

RealSteam = S.Steam
RealSteam.running = lambda self: False
S.Steam = lambda: RealSteam(tmp.name)


class Check(A.App):
    done = False

    def do_activate(self):
        asked = []
        A.Window.ask = lambda _w, title, _text, _r, callback, *_a: (asked.append(title), callback("ok"))
        w = A.Window(self)
        w.present()

        def choose(key, value):
            row, values = w.form.rows[key]
            row.set_selected(values.index(value))

        def migrated():
            options = w.steam.launch_options()
            assert asked == ["Atualizar a ligação dos jogos?"], asked
            assert S.uses(options["10"], str(A.shim_path())), options
            w.unlink_all()

        def pick():
            w.open_game(w.games[1])
            choose("fps_limit", "60")
            choose("dlss_preset", "latest")

        def draft_survives():
            w.open_game(w.games[0])
            w.open_game(w.games[1])
            assert w.form.values() == {"fps_limit": "60", "dlss_preset": "latest"}, w.form.values()
            w.apply()

        def one_linked():
            options = w.steam.launch_options()
            assert S.is_linked(options["20"]) and not options["10"], options
            out = subprocess.run([str(A.shim_path()), "echo", "abriu"], capture_output=True, text=True)
            assert out.stdout == "abriu\n", out
            assert not w.apply_btn.get_sensitive()
            w.tabs.set_visible_child_name("global")
            choose("vsync", "on")
            w.apply()

        def all_linked():
            options = w.steam.launch_options()
            assert all(S.is_linked(options[i]) for i in ("10", "20", "30")), options
            w.unlink_all()

        def restored():
            options = w.steam.launch_options()
            assert options == {"10": "", "20": 'A="x y" %command% -w', "30": ""}, options

        def pages():
            for key, _ in w.PAGES:
                w.go(key)
            w.go("system")
            w.system_tabs.set_visible_child_name("performance")

        def finish():
            self.done = True
            self.quit()

        steps = [migrated, pick, draft_survives, one_linked, all_linked, restored, pages, finish]

        def run(i=0):
            steps[i]()
            if i + 1 < len(steps):
                GLib.timeout_add(700, run, i + 1)
            return False
        GLib.timeout_add(1000, run)


check = Check()
check.set_flags(Gio.ApplicationFlags.NON_UNIQUE)  # não conversa com um Jandaia já aberto
check.run(None)
print("INTERFACE OK" if check.done else "a interface fechou antes da hora")
sys.stdout.flush()
os._exit(0 if check.done else 1)
