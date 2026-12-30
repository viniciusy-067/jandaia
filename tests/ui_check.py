"""Usa a interface de verdade contra uma Steam falsa: escolhe, aplica e remove.

Precisa de uma tela (no CI, Xvfb). Sai com 0 se tudo funcionou.
"""

import faulthandler
import os
import subprocess
import sys
import tempfile
import time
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
from jandaia import updater as U  # noqa: E402
from gi.repository import Gio, GLib, Gtk  # noqa: E402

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

game = root / "steamapps/common/x/jogo"  # nativo do Linux
game.parent.mkdir(parents=True)
game.write_bytes(b"\x7fELF")

# Sem internet: a versão nova e a instalação são de mentira.
U.check = lambda force=False: "9.9.9"
U.notes = lambda version: "• novidade"
U.kind = lambda: "appimage"
U.update = lambda version, how, progress: (progress(0.5), time.sleep(0.3), progress(1), "/bin/true")[-1]
U.reopen = lambda program: reopened.append(program)
reopened = []

# Nenhuma senha é pedida: o pedido só é anotado.
A.admin.available = lambda: True
A.admin.run = lambda *a, progress=None: (requested.append(" ".join(a)), progress and progress("baixando", 50))
A.Window.reboot = staticmethod(lambda: requested.append("reiniciar"))
A.drivers.previous = lambda found: "nvidia-driver-595-open"
requested = []

A.drivers.available = lambda: [
    A.drivers.Driver("nvidia-driver-620-open", "620.5-1", "", True, True),
    A.drivers.Driver("nvidia-driver-580-open", "580.2-1", "580.1-1"),
    A.drivers.Driver("nvidia-driver-580-server", "580.2-1")]

A.health.check = lambda: [A.health.Check("Secure Boot", "ok", "Desligado."),
                          A.health.Check("Espaço em disco", "warning", "Restam 1.0 GB & pouco <espaço>.")]

RealSteam = S.Steam
RealSteam.running = lambda self: False
S.Steam = lambda: RealSteam(tmp.name)


asked = []


class Check(A.App):
    def do_activate(self):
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
            assert w.banner.get_revealed() and "9.9.9" in w.banner.get_title()
            w.unlink_all()

        def pick():
            w.open_game(w.games[1])
            assert w.runner_label.get_text() == "Nativo do Linux, sem Proton", w.runner_label.get_text()
            mode, _ = w.form.rows["dlss_mode"]
            before = mode.get_subtitle()
            choose("dlss_mode", "quality")
            assert "nativo do Linux" in mode.get_subtitle() and mode.has_css_class("unsupported")
            choose("dlss_mode", None)
            assert mode.get_subtitle() == before and not mode.has_css_class("unsupported")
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

        def drivers():
            w.go("drivers")
            w.refresh_btn.emit("clicked")
            assert not w.refresh_btn.get_sensitive()

        def drivers_done():
            assert requested == ["driver-refresh"] and w.refresh_btn.get_sensitive(), requested
            assert "recomenda o driver 620" in w.update_row.get_subtitle(), w.update_row.get_subtitle()

            assert w.health_row.get_subtitle() == "1 item precisa de atenção." and w.health_row.get_expanded()
            assert len(w.health_items) == 2, "a verificação repetida não pode duplicar itens"

            def rows():
                return len(list(w.versions.observe_children()))
            assert rows() == 3, rows()  # título e dois drivers
            w.server_check.set_active(True)
            assert rows() == 4, rows()
            assert not w.guide_box.get_visible(), "o guia só aparece onde o app não instala"
            real, A.drivers.guide = A.drivers.guide, lambda found: A.drivers.Guide("Rode & reinicie:", "https://x", "a && b")
            w.show_guide([A.drivers.Driver("nvidia-utils", "620.5", "620.4")])
            assert w.guide_box.get_visible() and w.command_row.get_visible()
            assert w.guide_row.get_title() == "Como atualizar", w.guide_row.get_title()
            w.copy_command()
            A.drivers.guide = real
            w.show_guide(w.driver_list)
            requested.clear()
            asked.clear()
            assert w.restore_driver_btn.get_visible() and "595" in w.restore_driver_btn.get_label()
            w.offer_driver(w.driver_list[0])
            assert w.installing and w.on_close(), "a janela não pode fechar no meio da instalação"

        def driver_installed():
            assert requested == ["driver-install nvidia-driver-620-open", "reiniciar"], requested
            assert asked == ["Instalar o driver 620 (620.5)?", "Driver instalado"], asked
            assert not w.installing and not w.install_box.get_visible()
            A.health.check = lambda: [A.health.Check(A.health.NEXT, "error", "Falta o driver.")]
            asked.clear()
            w.restore_driver()

        def driver_risky():
            assert requested[-1] == "driver-restore" and requested.count("reiniciar") == 1, requested
            assert asked == ["Voltar ao driver 595?", "Não reinicie ainda"], asked

        def color():
            w.go("settings")
            assert A.colors.chosen() == "orange", "sem escolha, vale a cor padrão"
            w.color_row.set_selected(list(A.colors.COLORS).index("blue"))

        def color_changed():
            assert A.colors.chosen() == "blue", "a escolha precisa ficar salva"
            assert w.graph.get_color().to_string() == "rgb(43,166,198)", w.graph.get_color().to_string()

        def update():
            shot = os.environ.get("UI_CHECK_SHOT")
            if shot:
                paintable, snapshot = Gtk.WidgetPaintable.new(w), Gtk.Snapshot()
                paintable.snapshot(snapshot, w.get_width(), w.get_height())
                w.get_renderer().render_texture(snapshot.to_node(), None).save_to_png(shot)
            asked.clear()
            w.offer_update()

        def still_open():
            raise AssertionError(f"o app não fechou para reabrir na versão nova: {asked}")

        steps = [migrated, pick, draft_survives, one_linked, all_linked, restored, pages, drivers, drivers_done, driver_installed, driver_risky, color, color_changed, update, lambda: None, lambda: None, still_open]

        def run(i=0):
            steps[i]()
            if i + 1 < len(steps):
                GLib.timeout_add(700, run, i + 1)
            return False
        GLib.timeout_add(1000, run)


check = Check()
check.set_flags(Gio.ApplicationFlags.NON_UNIQUE)  # não conversa com um Jandaia já aberto
check.run(None)
done = asked == ["Atualizar para o Jandaia 9.9.9?", "Jandaia atualizado"] and reopened == ["/bin/true"]
print("INTERFACE OK" if done else f"a interface fechou antes da hora: {asked} {reopened}")
sys.stdout.flush()
os._exit(0 if done else 1)
