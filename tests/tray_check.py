"""Usa o app de verdade contra uma barra falsa: ícone, menu, fechar, abrir e sair.

Precisa de uma tela e de um D-Bus só para o teste:
dbus-run-session -- python3 tests/tray_check.py
"""

import faulthandler
import os
import sys
import tempfile
import traceback
from pathlib import Path

faulthandler.dump_traceback_later(45, exit=True)
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(1))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

tmp = tempfile.TemporaryDirectory()
os.environ.update(XDG_CONFIG_HOME=tmp.name + "/config", HOME=tmp.name)

from jandaia import app as A  # noqa: E402
from jandaia import options, tray  # noqa: E402
from gi.repository import Gio, GLib  # noqa: E402

A.updater.check = lambda force=False: None
A.updater.notes = lambda version: ""
A.drivers.available = lambda: []

WATCHER = Gio.DBusNodeInfo.new_for_xml(f"""<node><interface name="{tray.WATCHER}">
<method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
<property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
</interface></node>""").interfaces[0]
address = os.environ["DBUS_SESSION_BUS_ADDRESS"]
bar = Gio.DBusConnection.new_for_address_sync(
    address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION)
registered, replies, asked = [], {}, []


def on_call(_bus, sender, _path, _interface, _method, params, invocation):
    registered.append((sender, params.unpack()[0]))
    invocation.return_value(None)


bar.register_object(tray.WATCHER_PATH, WATCHER, on_call, lambda *_: GLib.Variant("b", True), None)
owner = Gio.bus_own_name_on_connection(bar, tray.WATCHER, Gio.BusNameOwnerFlags.NONE, None, None)


def call(key, path, interface, method, args=None):
    def done(bus, result):
        replies[key] = bus.call_finish(result).unpack()
    bar.call(registered[0][0], path, interface, method, args, None, Gio.DBusCallFlags.NONE, 5000, None, done)


def click(text):
    names = [i and i[0] for i in app.tray.items]
    call("click", tray.MENU_PATH, tray.MENU, "Event",
         GLib.Variant("(isvu)", (names.index(text) + 1, "clicked", GLib.Variant("s", ""), 0)))


def layout():
    call("layout", tray.MENU_PATH, tray.MENU, "GetLayout", GLib.Variant("(iias)", (0, -1, [])))
    call("icon", tray.ITEM_PATH, "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", (tray.ITEM,)))


def labels():
    return [child[1].get("label") for child in replies["layout"][1][2]]


def started():
    assert registered and registered[0][1] == tray.ITEM_PATH, registered
    assert app.tray.ready and app.window is None, "o início com o sistema não pode abrir a janela"
    layout()


def menu():
    assert labels() == ["Abrir o Jandaia", "Drivers", "Desempenho", None, "Sair"], labels()
    icon = replies["icon"][0]
    assert all(len(data) == w * h * 4 for w, h, data in icon["IconPixmap"]) and icon["Menu"] == tray.MENU_PATH
    replies["old"] = icon["IconPixmap"]
    click("Desempenho")


def opened():
    w = app.window
    assert w.is_visible() and w.timer, "Desempenho deveria abrir com o monitor ligado"
    A.Window.ask = lambda _w, title, _t, _r, callback, *_a: (asked.append(title), callback("ok"))
    w.close()


def hidden():
    w = app.window
    assert asked == ["Manter o Jandaia na barra?"] and options.get("background") is True, asked
    assert not w.is_visible() and not w.get_realized() and not w.timer and not w.monitor
    w.drafts["1"] = {"fps_limit": "60"}
    call("activate", tray.ITEM_PATH, tray.ITEM, "Activate", GLib.Variant("(ii)", (0, 0)))


def reopened():
    assert app.window.is_visible() and app.window.timer and app.window.drafts, "a janela perdeu o que estava aberto"
    app.window.close()
    app.set_version("9.9.9")
    app.set_drivers([A.drivers.Driver("nvidia-driver-580-open", "580.2", "580.1")])


def news():
    assert not app.window.is_visible() and len(asked) == 1, "só pergunta na primeira vez"
    layout()


def warned():
    assert labels()[0] == "Atualizar para o Jandaia 9.9.9" and "novidade" in labels()[2], labels()
    assert replies["icon"][0]["IconPixmap"] != replies["old"], "o ícone deveria mostrar o aviso"
    app.new_version = None
    click(app.tray.items[2][0])


def seen():
    assert app.window.is_visible() and not app.tray.alert, "ver a página de drivers tira o aviso"
    Gio.bus_unown_name(owner)


def without_bar():
    assert not app.tray.ready and app.window.tray_group.get_description()
    finished.append(True)
    app.window.close()  # sem barra, fechar encerra


def still_open():
    raise AssertionError("sem ícone na barra, fechar deveria encerrar o app")


steps = [started, menu, opened, hidden, reopened, news, warned, seen, without_bar, still_open]
finished = []


def run(i=0):
    steps[i]()
    if i + 1 < len(steps):
        GLib.timeout_add(800, run, i + 1)
    return False


app = A.App(background=True)
GLib.timeout_add(1500, run)
app.run(None)
print("ÍCONE NA BARRA OK" if finished else "o app fechou antes da hora")
sys.stdout.flush()
os._exit(0 if finished else 1)
