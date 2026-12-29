"""Ícone na barra, perto do relógio.

O GTK 4 não tem esse recurso. Este módulo fala direto com a barra pelos padrões
StatusNotifierItem e dbusmenu, aceitos por Zorin, Ubuntu, KDE, Mint e outros.
"""

from pathlib import Path

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib  # noqa: E402

from . import APP_ID  # noqa: E402

WATCHER, WATCHER_PATH = "org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher"
ITEM, ITEM_PATH = "org.kde.StatusNotifierItem", "/StatusNotifierItem"
MENU, MENU_PATH = "com.canonical.dbusmenu", "/MenuBar"
SIZES = (16, 22, 24, 32, 48, 64)
DOT = '<circle cx="98" cy="98" r="26" fill="#e8322c" stroke="#17201c" stroke-width="8"/></svg>'

XML = f"""<node>
<interface name="{ITEM}">
  <property name="Category" type="s" access="read"/>
  <property name="Id" type="s" access="read"/>
  <property name="Title" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="WindowId" type="i" access="read"/>
  <property name="IconName" type="s" access="read"/>
  <property name="IconPixmap" type="a(iiay)" access="read"/>
  <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
  <property name="ItemIsMenu" type="b" access="read"/>
  <property name="Menu" type="o" access="read"/>
  <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
  <method name="ProvideXdgActivationToken"><arg type="s" direction="in"/></method>
  <signal name="NewIcon"/>
  <signal name="NewToolTip"/>
</interface>
<interface name="{MENU}">
  <property name="Version" type="u" access="read"/>
  <property name="TextDirection" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="IconThemePath" type="as" access="read"/>
  <method name="GetLayout">
    <arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
    <arg type="u" direction="out"/><arg type="(ia{{sv}}av)" direction="out"/>
  </method>
  <method name="GetGroupProperties">
    <arg type="ai" direction="in"/><arg type="as" direction="in"/><arg type="a(ia{{sv}})" direction="out"/>
  </method>
  <method name="GetProperty">
    <arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/>
  </method>
  <method name="Event">
    <arg type="i" direction="in"/><arg type="s" direction="in"/>
    <arg type="v" direction="in"/><arg type="u" direction="in"/>
  </method>
  <method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
  <method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
  <method name="AboutToShowGroup">
    <arg type="ai" direction="in"/><arg type="ai" direction="out"/><arg type="ai" direction="out"/>
  </method>
  <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
</interface>
</node>"""


def pixmaps(alert=False):
    """O logo em vários tamanhos, no formato da barra: ARGB, 4 bytes por ponto."""
    svg = (Path(__file__).resolve().parent / "icons/jandaia.svg").read_text("utf-8")
    if alert:
        svg = svg.replace("</svg>", DOT)
    out = []
    for size in SIZES:
        loader = GdkPixbuf.PixbufLoader()
        loader.set_size(size, size)
        loader.write(svg.encode())
        loader.close()
        pb = loader.get_pixbuf()
        pb = pb if pb.get_has_alpha() else pb.add_alpha(False, 0, 0, 0)
        src, stride, w, h = pb.get_pixels(), pb.get_rowstride(), pb.get_width(), pb.get_height()
        rgba = b"".join(src[y * stride:y * stride + w * 4] for y in range(h))
        argb = bytearray(len(rgba))
        for to, origin in enumerate((3, 0, 1, 2)):
            argb[to::4] = rgba[origin::4]
        out.append((w, h, bytes(argb)))
    return out


class Tray:
    """on_open: clique no ícone. on_change: a barra passou a mostrar ícones ou deixou de mostrar."""

    def __init__(self, connection, on_open, on_change=lambda: None):
        self.bus, self.on_open, self.on_change = connection, on_open, on_change
        self.ready, self.token = False, None
        self.items, self.alert, self.revision, self.cache = [], False, 1, {}
        if not connection:
            return
        for path, interface in zip((ITEM_PATH, MENU_PATH), Gio.DBusNodeInfo.new_for_xml(XML).interfaces):
            connection.register_object(path, interface, self._call, self._get, None)
        connection.signal_subscribe(WATCHER, WATCHER, None, WATCHER_PATH, None, Gio.DBusSignalFlags.NONE,
                                    self._host_changed)
        Gio.bus_watch_name_on_connection(connection, WATCHER, Gio.BusNameWatcherFlags.NONE,
                                         lambda *_: self._register(), lambda *_: self._set_ready(False))

    def update(self, items, alert=False):
        """items: lista de (texto, função), ou None para uma linha divisória."""
        redraw, self.alert = alert != self.alert, alert
        changed = [i and i[0] for i in items] != [i and i[0] for i in self.items]
        self.items = items
        if changed:
            self.revision += 1
            self._emit(MENU_PATH, MENU, "LayoutUpdated", GLib.Variant("(ui)", (self.revision, 0)))
        if redraw:
            self._emit(ITEM_PATH, ITEM, "NewIcon")
            self._emit(ITEM_PATH, ITEM, "NewToolTip")

    def take_token(self):
        """Autorização do Wayland para a janela vir para a frente; vale uma vez."""
        token, self.token = self.token, None
        return token

    def _emit(self, path, interface, name, args=None):
        if self.bus and not self.bus.is_closed():
            self.bus.emit_signal(None, path, interface, name, args)

    # ---------- barra ----------
    def _set_ready(self, value):
        if value != self.ready:
            self.ready = value
            self.on_change()

    def _ask(self, interface, method, args, callback):
        def done(bus, result):
            try:
                callback(bus.call_finish(result).unpack())
            except GLib.Error:
                self._set_ready(False)
        self.bus.call(WATCHER, WATCHER_PATH, interface, method, args, None,
                      Gio.DBusCallFlags.NONE, 60000, None, done)  # no login, a barra demora a responder

    def _register(self):
        self._ask(WATCHER, "RegisterStatusNotifierItem", GLib.Variant("(s)", (ITEM_PATH,)),
                  lambda _r: self._check_host())

    def _check_host(self):
        # O serviço pode existir sem nenhuma barra que desenhe os ícones.
        self._ask("org.freedesktop.DBus.Properties", "Get",
                  GLib.Variant("(ss)", (WATCHER, "IsStatusNotifierHostRegistered")),
                  lambda r: self._set_ready(bool(r[0])))

    def _host_changed(self, _bus, _sender, _path, _interface, name, _args):
        if name in ("StatusNotifierHostRegistered", "StatusNotifierHostUnregistered"):
            self._check_host()

    # ---------- respostas ----------
    def _get(self, _bus, _sender, _path, interface, name):
        if interface == MENU:
            return {"Version": GLib.Variant("u", 3), "TextDirection": GLib.Variant("s", "ltr"),
                    "Status": GLib.Variant("s", "normal"), "IconThemePath": GLib.Variant("as", [])}[name]
        if name == "IconPixmap":
            if self.alert not in self.cache:
                self.cache[self.alert] = GLib.Variant("a(iiay)", pixmaps(self.alert))
            return self.cache[self.alert]
        text = "Há uma atualização disponível" if self.alert else ""
        return {"Category": GLib.Variant("s", "Hardware"), "Id": GLib.Variant("s", APP_ID),
                "Title": GLib.Variant("s", "Jandaia"), "Status": GLib.Variant("s", "Active"),
                "WindowId": GLib.Variant("i", 0), "IconName": GLib.Variant("s", ""),
                "ToolTip": GLib.Variant("(sa(iiay)ss)", ("", [], "Jandaia", text)),
                "ItemIsMenu": GLib.Variant("b", False), "Menu": GLib.Variant("o", MENU_PATH)}[name]

    def _props(self, i):
        if i == 0:
            return {"children-display": GLib.Variant("s", "submenu")}
        item = self.items[i - 1]
        if item is None:
            return {"type": GLib.Variant("s", "separator")}
        return {"label": GLib.Variant("s", item[0].replace("_", "__")),
                "enabled": GLib.Variant("b", True), "visible": GLib.Variant("b", True)}

    def _node(self, i, depth):
        children = range(1, len(self.items) + 1) if i == 0 and depth != 0 else ()
        return i, self._props(i), [GLib.Variant("(ia{sv}av)", self._node(c, 0)) for c in children]

    def _known(self, i):
        return 0 <= i <= len(self.items)

    def _event(self, i, event):
        if event == "clicked" and 0 < i <= len(self.items) and self.items[i - 1]:
            # Responde à barra antes de agir: abrir a janela pode demorar.
            GLib.idle_add(lambda action=self.items[i - 1][1]: action() and False)

    def _call(self, _bus, _sender, _path, _interface, method, params, invocation):
        args, out = params.unpack(), None
        if method == "Activate":
            GLib.idle_add(lambda: self.on_open() and False)
        elif method == "ProvideXdgActivationToken":
            self.token = args[0]
        elif method == "GetLayout":
            if not self._known(args[0]):
                invocation.return_dbus_error(MENU + ".Error", "item desconhecido")
                return
            out = GLib.Variant("(u(ia{sv}av))", (self.revision, self._node(args[0], args[1])))
        elif method == "GetGroupProperties":
            ids = args[0] or range(len(self.items) + 1)
            out = GLib.Variant("(a(ia{sv}))", ([(i, self._props(i)) for i in ids if self._known(i)],))
        elif method == "GetProperty":
            value = self._props(args[0]).get(args[1]) if self._known(args[0]) else None
            if value is None:
                invocation.return_dbus_error(MENU + ".Error", "propriedade desconhecida")
                return
            out = GLib.Variant("(v)", (value,))
        elif method == "Event":
            self._event(args[0], args[1])
        elif method == "EventGroup":
            for i, event, *_ in args[0]:
                self._event(i, event)
            out = GLib.Variant("(ai)", ([i for i, *_ in args[0] if not self._known(i)],))
        elif method == "AboutToShow":
            out = GLib.Variant("(b)", (False,))
        elif method == "AboutToShowGroup":
            out = GLib.Variant("(aiai)", ([], [i for i in args[0] if not self._known(i)]))
        invocation.return_value(out)
