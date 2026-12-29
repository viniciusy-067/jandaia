"""Interface GTK4/libadwaita."""

import shutil
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from . import APP_ID, __version__, gpu, steam  # noqa: E402
from .catalog import APP, SETTINGS  # noqa: E402
from .profiles import Profiles  # noqa: E402

REPO = "https://github.com/viniciusy-067/jandaia"
INHERIT = None


def runner_path():
    here = Path(__file__).resolve().parent.parent
    local = here / "bin/jandaia-run"
    return str(local) if local.exists() else shutil.which("jandaia-run") or "/usr/bin/jandaia-run"


def label(text="", *classes, **props):
    w = Gtk.Label(label=text, xalign=0, **props)
    for c in classes:
        w.add_css_class(c)
    return w


def box(vertical=True, spacing=12, margin=0, **props):
    o = Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL
    margins = {f"margin_{side}": margin for side in ("top", "bottom", "start", "end")}
    return Gtk.Box(orientation=o, spacing=spacing, **{**margins, **props})


def button(text, callback, *classes):
    b = Gtk.Button(label=text, valign=Gtk.Align.CENTER)
    for c in classes:
        b.add_css_class(c)
    b.connect("clicked", lambda *_: callback())
    return b


def scrolled(child):
    return Gtk.ScrolledWindow(child=child, vexpand=True, hexpand=True,
                              hscrollbar_policy=Gtk.PolicyType.NEVER)


def picture(path, w, h):
    """Recorta a imagem para preencher w x h."""
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(str(path))
    except GLib.Error:
        return None
    scale = max(w / pb.get_width(), h / pb.get_height())
    sw, sh = max(w, round(pb.get_width() * scale)), max(h, round(pb.get_height() * scale))
    pb = pb.scale_simple(sw, sh, GdkPixbuf.InterpType.BILINEAR)
    pb = pb.new_subpixbuf((sw - w) // 2, (sh - h) // 2, w, h)
    return Gdk.Texture.new_for_pixbuf(pb)


class SettingsForm(Gtk.Box):
    """Lista de ajustes. appid=None edita as configurações globais."""

    def __init__(self, window, appid=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.window, self.appid, self.rows = window, appid, {}
        profiles = window.profiles
        saved = profiles.games.get(appid, {}) if appid else profiles.globals
        group = current = None
        for s in SETTINGS:
            if s.group != current:
                group, current = Adw.PreferencesGroup(title=s.group), s.group
                if s.group == "DLSS":
                    group.set_description("Versão, modo e predefinição só funcionam em jogos via Proton.")
                self.append(group)
            values = [v for v, _ in s.options]
            names = [n for _, n in s.options]
            if appid:
                values.insert(0, INHERIT)
                value = profiles.global_value(s.key)
                names.insert(0, "Usar global" + ("" if value == APP else f" ({s.label(value)})"))
            missing = s.needs and not shutil.which(s.needs)
            hint = f"{s.help} Precisa do programa {s.needs}, que não está instalado." if missing else s.help
            row = Adw.ComboRow(title=s.title, subtitle=hint, model=Gtk.StringList.new(names))
            row.set_selected(values.index(saved.get(s.key, INHERIT if appid else APP)))
            self.rows[s.key] = (row, values)
            group.add(row)
        self.initial = self.values()
        if appid in window.drafts:
            for key, (row, values) in self.rows.items():
                row.set_selected(values.index(window.drafts[appid].get(key, INHERIT if appid else APP)))
        for row, _ in self.rows.values():
            row.connect("notify::selected", self.on_change)

    def values(self):
        out = {}
        for key, (row, values) in self.rows.items():
            v = values[row.get_selected()]
            if v is not INHERIT and not (self.appid is None and v == APP):
                out[key] = v
        return out

    def on_change(self, *_):
        if self.dirty():
            self.window.drafts[self.appid] = self.values()
        else:
            self.window.drafts.pop(self.appid, None)
        self.window.refresh_actions()

    def dirty(self):
        return self.values() != self.initial

    def restore(self):
        for row, _ in self.rows.values():
            row.set_selected(0)

    def store(self):
        if self.appid:
            self.window.profiles.games[self.appid] = self.values()
        else:
            self.window.profiles.globals = self.values()
        self.window.profiles.save()
        self.initial = self.values()
        self.window.drafts.pop(self.appid, None)


class Graph(Gtk.DrawingArea):
    def __init__(self):
        super().__init__(content_height=130, hexpand=True)
        self.points = deque(maxlen=60)
        self.set_draw_func(self.draw)

    def push(self, value):
        self.points.append(value or 0)
        self.queue_draw()

    def draw(self, _area, cr, w, h):
        cr.set_source_rgba(1, 1, 1, 0.07)
        for i in range(5):
            y = 1 + i * (h - 2) / 4
            cr.move_to(0, y)
            cr.line_to(w, y)
        cr.set_line_width(1)
        cr.stroke()
        if len(self.points) < 2:
            return
        step = w / (self.points.maxlen - 1)
        x0 = w - step * (len(self.points) - 1)
        for i, p in enumerate(self.points):
            cr.line_to(x0 + i * step, h - 2 - p / 100 * (h - 4))
        cr.set_source_rgb(0.97, 0.72, 0.2)
        cr.set_line_width(2)
        cr.stroke()


class Window(Adw.ApplicationWindow):
    PAGES = (("home", "Início", "go-home-symbolic"),
             ("drivers", "Drivers", "software-update-available-symbolic"),
             ("graphics", "Gráficos", "applications-games-symbolic"),
             ("performance", "Desempenho", "power-profile-performance-symbolic"),
             ("system", "Sistema", "computer-symbolic"))

    def __init__(self, app):
        super().__init__(application=app, title="Jandaia", default_width=1120, default_height=760)
        self.profiles, self.steam = Profiles(), steam.Steam()
        self.drafts = {}  # mudanças ainda não aplicadas, por jogo (None = global)
        self.games = self.steam.games()
        self.form = self.monitor = self.current = None
        self.timer = 0
        self.busy = False

        self.stack = Gtk.Stack(hexpand=True, vexpand=True)
        for key, _, _ in self.PAGES:
            self.stack.add_named(getattr(self, "page_" + key)(), key)

        self.nav = Gtk.ListBox()
        for _, text, icon in self.PAGES:
            line = box(False, 14)
            line.append(Gtk.Image(icon_name=icon))
            line.append(label(text))
            self.nav.append(line)
        self.nav.connect("row-selected", self.on_nav)
        side = box(spacing=8, width_request=190)
        side.add_css_class("nav")
        side.append(label("JANDAIA", "brand", margin_start=18, margin_top=18, margin_bottom=10))
        side.append(self.nav)

        body = box(False, 0)
        body.append(side)
        body.append(self.stack)
        view = Adw.ToolbarView(content=body)
        view.add_top_bar(Adw.HeaderBar(title_widget=Gtk.Label(label="Painel da placa de vídeo")))
        self.toasts = Adw.ToastOverlay(child=view)
        self.set_content(self.toasts)
        self.connect("close-request", self.on_close)
        self.go("home")

    # ---------- navegação ----------
    def go(self, key):
        self.nav.select_row(self.nav.get_row_at_index([p[0] for p in self.PAGES].index(key)))

    def on_nav(self, _list, row):
        if row is None:
            return
        key = self.PAGES[row.get_index()][0]
        self.stack.set_visible_child_name(key)
        if key == "performance":
            self.start_monitor()
        else:
            self.stop_monitor()

    def on_close(self, *_):
        self.stop_monitor()
        return False

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text), timeout=4))

    def ask(self, title, text, responses, callback, suggested=None):
        d = Adw.MessageDialog(transient_for=self, modal=True, heading=title, body=text)
        for key, name in responses:
            d.add_response(key, name)
        if suggested:
            d.set_response_appearance(suggested, Adw.ResponseAppearance.SUGGESTED)
        d.set_close_response(responses[0][0])
        d.connect("response", lambda _d, r: callback(r))
        d.present()

    def linked(self):
        try:
            return {a for a, o in self.steam.launch_options().items() if steam.is_linked(o)}
        except (steam.SteamError, OSError):
            return set()

    # ---------- páginas ----------
    def page(self, title):
        b = box(spacing=18, margin=28)
        b.append(label(title, "page-title"))
        return b

    def page_home(self):
        p = self.page("Início")
        info = gpu.static_info()
        card = box(spacing=6)
        card.add_css_class("tile")
        card.append(label(info.get("Model", "Nenhuma placa NVIDIA encontrada"), "banner"))
        card.append(label(f"Driver {info.get('driver') or 'não carregado'}", "dim-label"))
        p.append(card)
        head = box(False)
        head.append(label("Seus jogos", "heading", hexpand=True))
        head.append(button("Configurações gráficas", lambda: self.go("graphics")))
        p.append(head)
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=8,
                           min_children_per_line=max(1, min(4, len(self.games))),
                           column_spacing=14, row_spacing=14, valign=Gtk.Align.START, halign=Gtk.Align.START)
        for g in self.games:
            item = box(spacing=8, width_request=150)
            tex = picture(g.cover, 150, 225) if g.cover else None
            tex = tex or (picture(g.hero, 150, 225) if g.hero else None)
            if tex:
                item.append(Gtk.Picture(paintable=tex, can_shrink=False))
            else:
                item.append(Gtk.Image(icon_name="applications-games-symbolic", pixel_size=64, height_request=225))
            item.append(label(g.name, ellipsize=Pango.EllipsizeMode.END, max_width_chars=16))
            b = Gtk.Button(child=item, tooltip_text=f"Ajustar {g.name}")
            b.add_css_class("flat")
            b.connect("clicked", lambda _b, g=g: self.open_game(g))
            flow.append(b)
        p.append(flow if self.games else label("Nenhum jogo da Steam encontrado.", "dim-label"))
        return scrolled(p)

    def page_drivers(self):
        p = self.page("Drivers")
        group = Adw.PreferencesGroup()
        self.driver_row = Adw.ActionRow(title="Driver instalado", subtitle="Verificando…")
        self.update_row = Adw.ActionRow(title="Atualização", subtitle="Verificando…")
        group.add(self.driver_row)
        group.add(self.update_row)
        p.append(group)
        p.append(label("No Linux o driver vem dos repositórios do sistema, e é por lá que ele deve ser "
                       "atualizado. O Jandaia só avisa quando há versão nova na última lista baixada pelo sistema.",
                       "dim-label", wrap=True))
        if shutil.which("software-properties-gtk"):
            b = button("Abrir Drivers adicionais", lambda: subprocess.Popen(
                ["software-properties-gtk", "--open-tab=4"], start_new_session=True), "suggested-action")
            b.set_halign(Gtk.Align.START)
            p.append(b)

        def show(pkg, version):
            self.driver_row.set_subtitle(f"{version or 'não carregado'}" + (f" ({pkg[0]})" if pkg else ""))
            if not pkg:
                text = "Use o gerenciador de pacotes da sua distribuição."
            elif pkg[1] == pkg[2]:
                text = "Você já está com a versão mais nova deste pacote."
            else:
                text = f"Versão {pkg[2]} disponível."
            self.update_row.set_subtitle(text)

        def work():
            GLib.idle_add(show, gpu.driver_package(), gpu.static_info().get("driver"))
        threading.Thread(target=work, daemon=True).start()
        return scrolled(p)

    def page_graphics(self):
        outer = box(spacing=0)
        head = box(False, 24, margin_top=24, margin_start=28, margin_end=28)
        head.append(label("Gráficos", "page-title", hexpand=True))
        self.tabs = Gtk.Stack(vexpand=True, margin_top=16)
        head.append(Gtk.StackSwitcher(stack=self.tabs))
        outer.append(head)

        split = box(False, 0)
        left = box(spacing=8, width_request=270)
        left.add_css_class("games")
        self.search = Gtk.SearchEntry(placeholder_text="Procurar jogo", margin_top=10,
                                      margin_start=10, margin_end=10)
        self.search.connect("search-changed", lambda *_: self.game_list.invalidate_filter())
        left.append(self.search)
        self.game_list = Gtk.ListBox()
        self.game_list.add_css_class("games")
        self.game_list.set_filter_func(
            lambda r: self.search.get_text().casefold() in self.games[r.get_index()].name.casefold())
        for g in self.games:
            line = box(False, 12)
            tex = picture(g.cover or g.hero, 32, 44) if g.cover or g.hero else None
            line.append(Gtk.Picture(paintable=tex, can_shrink=False) if tex else
                        Gtk.Image(icon_name="applications-games-symbolic", pixel_size=32))
            line.append(label(g.name, ellipsize=Pango.EllipsizeMode.END))
            self.game_list.append(line)
        self.game_list.connect("row-selected", self.on_game)
        names = scrolled(self.game_list)
        names.set_hexpand(False)
        left.append(names)
        left.set_hexpand(False)
        split.append(left)
        self.program = box(margin=22, spacing=18)
        self.program.append(label("Escolha um jogo na lista." if self.games
                                  else "Nenhum jogo da Steam encontrado.", "dim-label"))
        split.append(scrolled(self.program))
        self.tabs.add_titled(split, "program", "Configurações de programa")

        self.global_box = box(margin=28)
        self.tabs.add_titled(scrolled(self.global_box), "global", "Configurações globais")
        outer.append(self.tabs)

        bar = box(False, 10)
        bar.add_css_class("actionbar")
        self.status = label("", "dim-label", hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        self.restore_btn = button("Restaurar", lambda: self.form and self.form.restore())
        self.cancel_btn = button("Cancelar", self.cancel)
        self.apply_btn = button("Aplicar", self.apply, "suggested-action")
        for w in (self.status, self.restore_btn, self.cancel_btn, self.apply_btn):
            bar.append(w)
        outer.append(bar)
        self.tabs.connect("notify::visible-child-name", lambda *_: self.reload_form())
        self.refresh_actions()
        return outer

    def page_performance(self):
        p = self.page("Desempenho")
        self.perf_status = label("", "dim-label")
        p.append(self.perf_status)
        grid = Gtk.Grid(column_spacing=14, row_spacing=14, column_homogeneous=True)
        self.tiles = {}
        for i, (key, name) in enumerate((("gpu", "Uso da placa"), ("temp", "Temperatura"),
                                         ("mem", "Memória de vídeo"), ("clock", "Clock do núcleo"),
                                         ("mem_clock", "Clock da memória"), ("power", "Consumo"))):
            t = box(spacing=4)
            t.add_css_class("tile")
            t.append(label(name, "dim-label"))
            self.tiles[key] = label("–", "value")
            t.append(self.tiles[key])
            grid.attach(t, i % 3, i // 3, 1, 1)
        p.append(grid)
        t = box(spacing=10)
        t.add_css_class("tile")
        t.append(label("Uso da placa no último minuto", "dim-label"))
        self.graph = Graph()
        t.append(self.graph)
        p.append(t)
        return scrolled(p)

    def page_system(self):
        p = self.page("Sistema")
        info, group = gpu.static_info(), Adw.PreferencesGroup(title="Informações")
        rows = (("Placa", info.get("Model")), ("Driver", info.get("driver")),
                ("Video BIOS", info.get("Video BIOS")), ("Barramento", info.get("Bus Location")),
                ("Sistema", GLib.get_os_info("PRETTY_NAME")),
                ("Sessão gráfica", (GLib.getenv("XDG_SESSION_TYPE") or "").capitalize()))
        for title, value in rows:
            group.add(Adw.ActionRow(title=title, subtitle=GLib.markup_escape_text(value or "Não informado"),
                                    subtitle_selectable=True))
        p.append(group)
        group = Adw.PreferencesGroup(title="Jandaia")
        row = Adw.ActionRow(title="Remover o Jandaia de todos os jogos",
                            subtitle="Devolve as opções de inicialização da Steam. Faça isto antes de desinstalar.")
        row.add_suffix(button("Remover", self.unlink_all, "destructive-action"))
        group.add(row)
        row = Adw.ActionRow(title=f"Versão {__version__}",
                            subtitle="Projeto livre da comunidade, sem vínculo com a NVIDIA.")
        row.add_suffix(button("Código no GitHub", lambda: Gio.AppInfo.launch_default_for_uri(REPO)))
        group.add(row)
        p.append(group)
        return scrolled(p)

    # ---------- gráficos ----------
    def open_game(self, game):
        self.go("graphics")
        self.tabs.set_visible_child_name("program")
        self.search.set_text("")
        self.game_list.select_row(self.game_list.get_row_at_index(self.games.index(game)))

    def on_game(self, _list, row):
        self.current = self.games[row.get_index()] if row else None
        self.reload_form()

    def cancel(self):
        if self.form:
            self.drafts.pop(self.form.appid, None)
        self.reload_form()

    def reload_form(self):
        self.form = None
        if self.tabs.get_visible_child_name() == "global":
            self.clear(self.global_box)
            self.global_box.append(label("Valem para todos os jogos que não tiverem um ajuste próprio.",
                                         "dim-label"))
            self.form = SettingsForm(self)
            self.global_box.append(self.form)
        elif self.current:
            g = self.current
            self.clear(self.program)
            head = box(False)
            head.append(label(g.name, "banner", hexpand=True, ellipsize=Pango.EllipsizeMode.END))
            head.append(button("Jogar", lambda: Gio.AppInfo.launch_default_for_uri(
                f"steam://rungameid/{g.appid}")))
            self.program.append(head)
            self.form = SettingsForm(self, g.appid)
            self.program.append(self.form)
        self.refresh_actions()

    @staticmethod
    def clear(container):
        while child := container.get_first_child():
            container.remove(child)

    def refresh_actions(self):
        dirty = bool(self.form and self.form.dirty())
        self.apply_btn.set_sensitive(dirty and not self.busy)
        self.cancel_btn.set_sensitive(dirty and not self.busy)
        self.restore_btn.set_sensitive(self.form is not None and not self.busy)
        self.status.set_text("Há mudanças não aplicadas" if dirty else "")

    def apply(self):
        form = self.form
        try:
            form.store()
        except OSError as e:
            self.toast(f"Não foi possível salvar: {e}")
            return
        self.refresh_actions()
        targets = [form.appid] if form.appid else [g.appid for g in self.games]
        pending = [a for a in targets if a not in self.linked()]
        if not pending:
            self.toast("Aplicado. Vale na próxima vez que o jogo abrir.")
            return
        self.edit_steam(pending, lambda o: steam.link(o, runner_path()),
                        "Aplicado. Vale na próxima vez que o jogo abrir.")

    def unlink_all(self):
        linked = self.linked()
        if not linked:
            self.toast("Nenhum jogo está usando o Jandaia.")
            return
        self.edit_steam(sorted(linked), steam.unlink, "O Jandaia foi removido de todos os jogos.")

    def edit_steam(self, appids, transform, done):
        if self.busy:
            return
        if not self.steam.running():
            self.run_edit(appids, transform, done, False)
            return

        def answer(r):
            if r == "ok":
                self.run_edit(appids, transform, done, True)
            else:
                self.toast("Ajustes salvos, mas a Steam ainda não foi alterada.")
        self.ask("Reiniciar a Steam?",
                 "Só na primeira vez de cada jogo, a Steam precisa ser reiniciada para usar os ajustes. "
                 "Feche qualquer jogo e espere os downloads antes de continuar.",
                 (("no", "Agora não"), ("ok", "Reiniciar a Steam")), answer, "ok")

    def run_edit(self, appids, transform, done, restart):
        self.busy = True
        self.refresh_actions()

        def work():
            error = None
            try:
                if restart:
                    subprocess.run(["steam", "-shutdown"], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=30)
                    limit = time.monotonic() + 45
                    while self.steam.running() and time.monotonic() < limit:
                        time.sleep(0.5)
                self.steam.change(appids, transform)
            except (steam.SteamError, OSError, subprocess.TimeoutExpired) as e:
                error = str(e)
            if restart and not self.steam.running():
                subprocess.Popen(["steam"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
            GLib.idle_add(finish, error)

        def finish(error):
            self.busy = False
            self.refresh_actions()
            self.toast(f"Não deu certo: {error}" if error else done)
        threading.Thread(target=work, daemon=True).start()

    # ---------- desempenho ----------
    def start_monitor(self):
        if not self.timer:
            self.timer = GLib.timeout_add_seconds(1, self.tick)
            self.tick()

    def stop_monitor(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.monitor:
            self.monitor.close()
            self.monitor = None

    def tick(self):
        if self.monitor is None:
            if gpu.suspended():
                self.perf_status.set_text("A placa está em repouso para economizar energia.")
                return True
            try:
                self.monitor = gpu.Monitor()
            except OSError as e:
                self.perf_status.set_text(str(e).capitalize())
                return True
        r = self.monitor.read()
        self.perf_status.set_text("Atualiza a cada segundo.")

        def show(key, text):
            self.tiles[key].set_text(text)

        def unit(v, u):
            return "Não informado" if v is None else f"{v:.0f} {u}"
        show("gpu", unit(r["gpu"], "%"))
        show("temp", unit(r["temp"], "°C"))
        show("clock", unit(r["clock"], "MHz"))
        show("mem_clock", unit(r["mem_clock"], "MHz"))
        show("power", unit(r["power"], "W"))
        show("mem", "Não informado" if r["mem_used"] is None else
             f"{r['mem_used'] / 1024**3:.1f} / {r['mem_total'] / 1024**3:.1f} GB")
        self.graph.push(r["gpu"])
        return True


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.get_style_manager().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        css = Gtk.CssProvider()
        css.load_from_path(str(Path(__file__).with_name("style.css")))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER)
        Gtk.Window.set_default_icon_name(APP_ID)

    def do_activate(self):
        (self.get_active_window() or Window(self)).present()


def main():
    return App().run(None)
