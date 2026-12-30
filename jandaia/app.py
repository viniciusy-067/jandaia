"""Interface GTK4/libadwaita."""

import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from . import APP_ID, __version__, admin, colors, drivers, gpu, health, options, runners, steam, updater  # noqa: E402
from .catalog import APP, SETTINGS, problems  # noqa: E402
from .install import install_shim, shim_path  # noqa: E402
from .profiles import Profiles  # noqa: E402
from .tray import Tray  # noqa: E402

REPO = updater.REPO
INHERIT = None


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

    def __init__(self, window, appid=None, runner=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.runner, self.hints = runner, {}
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
            self.rows[s.key], self.hints[s.key] = (row, values), hint
            group.add(row)
        self.initial = self.values()
        if appid in window.drafts:
            for key, (row, values) in self.rows.items():
                row.set_selected(values.index(window.drafts[appid].get(key, INHERIT if appid else APP)))
        for row, _ in self.rows.values():
            row.connect("notify::selected", self.on_change)
        self.warn()

    def warn(self):
        """Troca a explicação pelo aviso nos ajustes que o runner do jogo não aceita."""
        if self.runner is None:
            return
        bad = problems({**self.window.profiles.globals, **self.values()}, self.runner,
                       lambda n: shutil.which(n) is not None, runners.driver_has_updater())
        for key, (row, _) in self.rows.items():
            row.set_subtitle(GLib.markup_escape_text(bad.get(key, self.hints[key])))
            (row.add_css_class if key in bad else row.remove_css_class)("unsupported")

    def values(self):
        out = {}
        for key, (row, values) in self.rows.items():
            v = values[row.get_selected()]
            if v is not INHERIT and not (self.appid is None and v == APP):
                out[key] = v
        return out

    def on_change(self, *_):
        self.warn()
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
        super().__init__(content_height=130, hexpand=True, css_classes=["graph"])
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
        Gdk.cairo_set_source_rgba(cr, self.get_color())  # a cor de destaque
        cr.set_line_width(2)
        cr.stroke()


class Window(Adw.ApplicationWindow):
    PAGES = (("home", "Início"), ("drivers", "Drivers"), ("graphics", "Gráficos"),
             ("system", "Sistema"), ("settings", "Ajustes"))
    TOOLS = (("MangoHud", "Estatísticas e limite de FPS", "mangohud", "https://github.com/flightlessmango/MangoHud"),
             ("GameMode", "Prioridade para os jogos", "gamemoderun", "https://github.com/FeralInteractive/gamemode"),
             ("LACT", "Overclock e ventoinhas", "lact", "https://github.com/ilya-zlobintsev/LACT"),
             ("GPU Screen Recorder", "Gravação e replay", "gpu-screen-recorder",
              "https://git.dec05eba.com/gpu-screen-recorder/about/"))

    def __init__(self, app):
        super().__init__(application=app, title="Jandaia", default_width=1180, default_height=780)
        self.app = app
        app.window = self
        self.profiles, self.steam = Profiles(), steam.Steam()
        self.drafts = {}  # mudanças ainda não aplicadas, por jogo (None = global)
        self.games = self.steam.games()
        self.form = self.monitor = self.current = None
        self.timer = 0
        self.busy = self.updating = self.installing = False

        self.stack = Gtk.Stack(hexpand=True, vexpand=True)
        for key, title in self.PAGES:
            page = box(spacing=0)
            page.append(label(title, "page-head"))
            page.append(getattr(self, "page_" + key)())
            self.stack.add_named(page, key)

        self.nav = Gtk.ListBox()
        for key, text in self.PAGES:
            item = box(spacing=5, valign=Gtk.Align.CENTER)
            item.append(Gtk.Image(icon_name=f"jandaia-{key}-symbolic", pixel_size=20))
            item.append(Gtk.Label(label=text))
            self.nav.append(item)
        self.nav.connect("row-selected", self.on_nav)
        self.nav.add_css_class("nav")

        body = box(False, 0)
        body.append(self.nav)
        body.append(self.stack)
        view = Adw.ToolbarView(content=body)
        # Botões à direita, como no Windows, em qualquer ambiente gráfico.
        bar = Adw.HeaderBar(show_title=False, decoration_layout=":minimize,maximize,close")
        bar.add_css_class("titlebar-slim")
        bar.pack_start(Gtk.Image.new_from_paintable(self.logo(16)))
        bar.pack_start(label("Jandaia"))
        view.add_top_bar(bar)
        self.banner = Adw.Banner(button_label="Atualizar")
        self.banner.connect("button-clicked", lambda *_: self.offer_update())
        view.add_top_bar(self.banner)
        self.toasts = Adw.ToastOverlay(child=view)
        self.set_content(self.toasts)
        self.connect("close-request", self.on_close)
        self.go("home")
        GLib.idle_add(self.refresh_links)
        if app.new_version:
            self.show_version()
        elif updater.enabled():
            self.check_update()

    # ---------- atualização do app ----------
    def check_update(self, asked=False):
        """asked: a pessoa clicou em Procurar e espera uma resposta."""
        def work():
            version = error = None
            try:
                version = updater.check(force=asked)
            except (updater.UpdateError, OSError) as e:
                error = str(e)
            GLib.idle_add(show, version, error)

        def show(version, error):
            if version and not self.updating:
                self.app.set_version(version)
                if asked:
                    self.offer_update()
            elif asked:
                self.toast(f"Não deu certo: {error}" if error else "Você já está com a versão mais nova.")
        threading.Thread(target=work, daemon=True).start()

    def show_version(self):
        if not self.updating:
            self.banner.set_title(f"Nova versão disponível: Jandaia {self.app.new_version}")
            self.banner.set_revealed(True)

    def offer_update(self):
        version, how = self.app.new_version, updater.kind()
        if self.updating or self.installing:
            return

        def answer(r):
            if r != "ok":
                return
            if how:
                self.run_update(version, how)
            else:
                Gio.AppInfo.launch_default_for_uri(f"{REPO}/releases/tag/v{version}")

        def show(text):
            text = text or "Veja as novidades na página do projeto."
            if how == "deb":
                text += "\n\nO sistema vai pedir sua senha para instalar."
            self.ask(f"Atualizar para o Jandaia {version}?", text,
                     (("no", "Agora não"), ("ok", "Atualizar" if how else "Abrir a página")), answer, "ok")

        def work():
            GLib.idle_add(show, updater.notes(version))
        threading.Thread(target=work, daemon=True).start()

    def run_update(self, version, how):
        self.updating = True
        self.banner.set_button_label(None)

        def progress(part):
            GLib.idle_add(self.banner.set_title, f"Baixando o Jandaia {version}: {part:.0%}" if part < 1
                          else f"Instalando o Jandaia {version}…")

        def work():
            program = error = None
            try:
                program = updater.update(version, how, progress)
            except (updater.UpdateError, OSError) as e:
                error = str(e)
            GLib.idle_add(finish, program, error)

        def finish(program, error):
            self.updating = False
            if error:
                self.banner.set_title(f"Nova versão disponível: Jandaia {version}")
                self.banner.set_button_label("Atualizar")
                self.toast(f"O Jandaia continua na versão atual: {error}")
                return
            self.banner.set_revealed(False)
            lost = " Há mudanças não aplicadas, que serão perdidas." if self.drafts else ""
            self.ask("Jandaia atualizado", f"Reabra o app para usar a versão {version}.{lost}",
                     (("no", "Depois"), ("ok", "Reabrir agora")),
                     lambda r: r == "ok" and self.restart(program), "ok")
        progress(0)
        threading.Thread(target=work, daemon=True).start()

    def restart(self, program):
        updater.reopen(program)
        self.app.quit()

    def refresh_links(self):
        """Atualiza o lançador e troca ligações antigas, que quebrariam ao desinstalar."""
        old = self.linked()
        if not old and not shim_path().exists():
            return False
        try:
            runner = install_shim()
        except OSError as e:
            self.toast(str(e).capitalize())
            return False
        old -= self.linked(runner)
        if old:
            self.ask("Atualizar a ligação dos jogos?",
                     "Uma versão anterior ligou seus jogos de um jeito que os impediria de abrir se o "
                     "Jandaia fosse desinstalado. A atualização corrige isso e mantém seus ajustes.",
                     (("no", "Agora não"), ("ok", "Atualizar")),
                     lambda r: r == "ok" and self.edit_steam(
                         sorted(old), lambda o: steam.link(o, runner), "Jogos atualizados."), "ok")
        return False

    @staticmethod
    def logo(size):
        here = Path(__file__).resolve().parent
        pb = GdkPixbuf.Pixbuf.new_from_file_at_size(str(here / "icons/jandaia.svg"), size, size)
        return Gdk.Texture.new_for_pixbuf(pb)

    # ---------- navegação ----------
    def go(self, key):
        self.nav.select_row(self.nav.get_row_at_index([p[0] for p in self.PAGES].index(key)))

    def on_nav(self, _list, row):
        if row is None:
            return
        key = self.PAGES[row.get_index()][0]
        self.stack.set_visible_child_name(key)
        if key == "drivers":
            self.app.drivers_seen()
            self.load_health()
        self.update_monitor()

    def update_monitor(self):
        if (self.stack.get_visible_child_name() == "system"
                and self.system_tabs.get_visible_child_name() == "performance"):
            self.start_monitor()
        else:
            self.stop_monitor()

    def on_close(self, *_):
        if self.updating or self.installing:
            self.toast("Espere a instalação terminar.")
            return True
        self.stop_monitor()
        keep = options.get("background")
        if not self.app.tray.ready or keep is False:
            self.app.quit()
            return False
        if keep is None:
            self.ask("Manter o Jandaia na barra?",
                     "A janela fecha, e o Jandaia continua no ícone perto do relógio, para avisar de "
                     "atualizações. Os ajustes dos jogos valem dos dois jeitos. Você pode mudar em Ajustes.",
                     (("ok", "Manter na barra"), ("quit", "Encerrar")), self.choose_background, "ok")
        else:
            self.hide_to_tray()
        return True

    def choose_background(self, answer):
        keep = answer == "ok"
        self.save_option("background", keep)
        self.background_row.set_active(keep)
        if keep:
            self.hide_to_tray()
        else:
            self.app.quit()

    def hide_to_tray(self):
        self.stop_monitor()
        self.set_visible(False)

        def release():
            if not self.is_visible():
                self.unrealize()  # devolve a memória de vídeo e deixa a placa repousar
        GLib.timeout_add(300, release)

    def save_option(self, key, value):
        try:
            options.put(key, value)
        except OSError as e:
            self.toast(f"Não foi possível salvar: {e}")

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

    def linked(self, runner=None):
        """Jogos ligados ao Jandaia; com runner, só os que usam esse lançador."""
        try:
            return {a for a, o in self.steam.launch_options().items()
                    if (steam.uses(o, runner) if runner else steam.is_linked(o))}
        except (steam.SteamError, OSError):
            return set()

    # ---------- páginas ----------
    @staticmethod
    def tab_bar(stack):
        tabs = Gtk.StackSwitcher(stack=stack, halign=Gtk.Align.START)
        tabs.add_css_class("tabs")
        line = box(spacing=0)
        line.add_css_class("tabline")
        line.append(tabs)
        return line

    def page_home(self):
        p = box(spacing=0)
        info = gpu.static_info()
        hero = box(False, 28, height_request=190)
        hero.add_css_class("hero")
        logo = Gtk.Picture(paintable=self.logo(116), can_shrink=False, valign=Gtk.Align.CENTER)
        hero.append(logo)
        text = box(spacing=4, valign=Gtk.Align.CENTER)
        text.append(label("JANDAIA", "brand"))
        text.append(label(info.get("Model", "Nenhuma placa NVIDIA encontrada"), "banner"))
        text.append(label(f"Driver {info.get('driver') or 'não carregado'}", "dim-label"))
        hero.append(text)
        p.append(hero)

        inner = box(spacing=12, margin=20)
        head = box(False)
        head.append(label("Biblioteca", "section", hexpand=True))
        head.append(button("Ver tudo", lambda: self.go("graphics"), "flat", "caps"))
        inner.append(head)
        if self.games:
            grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
            recent = self.games[:8]
            for i in range(max(4, len(recent))):
                cell = self.game_card(recent[i]) if i < len(recent) else Gtk.Box()
                grid.attach(cell, i % 4, i // 4, 1, 1)
            inner.append(grid)
        else:
            inner.append(label("Nenhum jogo da Steam encontrado.", "dim-label"))

        inner.append(label("Descobrir", "section", margin_top=14))
        grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
        for i, (name, what, program, url) in enumerate(self.TOOLS):
            card = box(spacing=2)
            card.add_css_class("card-flat")
            card.add_css_class("tool")
            card.append(label(name, "heading", ellipsize=Pango.EllipsizeMode.END))
            card.append(label(what, "dim-label", ellipsize=Pango.EllipsizeMode.END))
            foot = box(False, margin_top=26)
            foot.append(label("Instalado" if shutil.which(program) else "", "ok", hexpand=True))
            foot.append(button("Conhecer", lambda url=url: Gio.AppInfo.launch_default_for_uri(url),
                               "suggested-action", "caps"))
            card.append(foot)
            grid.attach(card, i, 0, 1, 1)
        inner.append(grid)
        p.append(inner)
        return scrolled(p)

    def game_card(self, g):
        item = box(spacing=0)
        art = g.header or g.cover
        tex = picture(art, 460, 215) if art else None
        if tex:
            item.append(Gtk.Picture(paintable=tex, content_fit=Gtk.ContentFit.COVER, height_request=118))
        else:
            item.append(Gtk.Image(icon_name="jandaia-game-symbolic", pixel_size=48, height_request=118))
        item.append(label(g.name, "caption-bar", ellipsize=Pango.EllipsizeMode.END, max_width_chars=10))
        b = Gtk.Button(child=item, tooltip_text=f"Ajustar {g.name}")
        b.add_css_class("card-flat")
        b.connect("clicked", lambda *_: self.open_game(g))
        return b

    def page_drivers(self):
        p = box(spacing=18, margin=20)
        group = Adw.PreferencesGroup()
        self.driver_row = Adw.ActionRow(title="Driver em uso", subtitle="Verificando…")
        self.update_row = Adw.ActionRow(title="Situação", subtitle="Verificando…")
        group.add(self.driver_row)
        group.add(self.update_row)
        p.append(group)
        actions = box(False, 10)
        self.refresh_btn = None
        if admin.available():
            self.refresh_btn = button("Procurar atualizações", self.refresh_drivers, "suggested-action", "caps")
            actions.append(self.refresh_btn)
        if shutil.which("software-properties-gtk"):
            actions.append(button("Abrir Drivers adicionais", lambda: subprocess.Popen(
                ["software-properties-gtk", "--open-tab=4"], start_new_session=True), "caps"))
        self.restore_driver_btn = button("Voltar ao anterior", self.restore_driver, "caps")
        self.restore_driver_btn.set_visible(False)
        actions.append(self.restore_driver_btn)
        p.append(actions)
        self.install_box = box(spacing=8, visible=False)
        self.install_label = label("", wrap=True)
        self.install_bar = Gtk.ProgressBar()
        self.install_box.append(self.install_label)
        self.install_box.append(self.install_bar)
        p.append(self.install_box)

        self.guide = drivers.Guide("", "")
        self.guide_box = Adw.PreferencesGroup(visible=False)
        self.guide_row = Adw.ActionRow(title="Como instalar")
        self.guide_row.add_suffix(button("Guia oficial", lambda: Gio.AppInfo.launch_default_for_uri(self.guide.url),
                                         "caps"))
        self.command_row = Adw.ActionRow(title_selectable=True)
        self.command_row.add_suffix(button("Copiar", self.copy_command, "caps"))
        self.guide_box.add(self.guide_row)
        self.guide_box.add(self.command_row)
        p.append(self.guide_box)

        group = Adw.PreferencesGroup()
        self.health_row = Adw.ExpanderRow(title="Saúde do driver", subtitle="Verificando…")
        self.health_items = []
        group.add(self.health_row)
        p.append(group)

        self.versions = box(spacing=0, visible=False)
        self.versions.add_css_class("table")
        self.server_check = Gtk.CheckButton(label="Mostrar versões para servidores", visible=False)
        self.server_check.connect("toggled", lambda *_: self.show_versions())
        self.versions_help = label(
            "Módulo aberto e proprietário são o mesmo driver, com partes diferentes no kernel. A NVIDIA indica o "
            "aberto para as placas GTX 16 e RTX; as mais antigas só funcionam com o proprietário. Na dúvida, "
            "fique com o recomendado. Se o driver atual funciona bem com seus jogos, não é obrigatório trocar.",
            "dim-label", wrap=True, visible=False)
        for w in (self.versions, self.server_check, self.versions_help):
            p.append(w)
        self.driver_list = []
        self.load_drivers()
        return scrolled(p)

    def copy_command(self):
        self.get_clipboard().set(self.guide.command)
        self.toast("Comando copiado.")

    def show_guide(self, found):
        """Onde o app não instala o driver, mostra o caminho oficial da distribuição."""
        self.guide = drivers.guide(found)
        self.guide_box.set_visible(not (admin.available() and any(d.ready for d in found)))
        self.guide_row.set_title("Como atualizar" if any(d.installed for d in found) else "Como instalar")
        self.guide_row.set_subtitle(GLib.markup_escape_text(self.guide.text))
        self.command_row.set_title(GLib.markup_escape_text(self.guide.command))
        self.command_row.set_visible(bool(self.guide.command))

    def load_drivers(self):
        def show(found, version):
            self.driver_list = found
            self.app.set_drivers(found)
            current = next((d for d in found if d.installed), None)
            self.driver_row.set_subtitle((version or "não carregado") + (f" ({current.package})" if current else ""))
            self.update_row.set_subtitle(drivers.summary(found))
            self.show_guide(found)
            self.show_versions()

        def work():
            GLib.idle_add(show, drivers.available(), gpu.static_info().get("driver"))
        threading.Thread(target=work, daemon=True).start()

    def load_health(self):
        """Verifica de novo a cada visita à página: leva uma fração de segundo."""
        def show(checks):
            for row in self.health_items:
                self.health_row.remove(row)
            self.health_items = []
            for c in checks:
                row = Adw.ActionRow(title=c.title, subtitle=GLib.markup_escape_text(c.text),
                                    subtitle_selectable=True)
                text, *style = {health.OK: ("Certo",), health.WARNING: ("Atenção", "badge-warning"),
                                health.ERROR: ("Corrigir", "badge-error")}[c.status]
                row.add_suffix(Gtk.Label(label=text, valign=Gtk.Align.CENTER, css_classes=["badge", *style]))
                self.health_row.add_row(row)
                self.health_items.append(row)
            self.health_row.set_subtitle(health.summary(checks))
            if any(c.status != health.OK for c in checks):
                self.health_row.set_expanded(True)

        def work():
            try:
                checks = health.check()
            except OSError as e:
                GLib.idle_add(self.health_row.set_subtitle, f"Não foi possível verificar: {e}")
            else:
                GLib.idle_add(show, checks)
        threading.Thread(target=work, daemon=True).start()

    def show_versions(self):
        self.clear(self.versions)
        head = box(False, 0)
        head.add_css_class("table-head")
        # Só o ubuntu-drivers escolhe pela placa; nas outras distribuições, é o que há no repositório.
        chosen = any(d.recommended for d in self.driver_list)
        head.append(label("Versões para a sua placa" if chosen else "Versões do sistema", hexpand=True))
        self.versions.append(head)
        everything = self.server_check.get_active()
        before = drivers.previous(self.driver_list) if admin.available() else ""
        self.restore_driver_btn.set_visible(bool(before))
        self.restore_driver_btn.set_label(f"Voltar ao driver {drivers.Driver(before).branch}")
        self.restore_driver_btn.set_sensitive(not self.installing)
        for d in self.driver_list:
            if d.server and not everything and not d.installed:
                continue
            line = box(False, 12)
            line.add_css_class("table-row")
            line.append(label(d.title, width_request=220))
            line.append(label(drivers.short(d.version or d.installed), width_request=130))
            line.append(label(d.kind, "dim-label", hexpand=True))
            if d.update:
                line.append(label("Atualização disponível", "badge", "badge-on"))
            if d.installed:
                line.append(label("Instalado", "badge"))
            if d.recommended:
                line.append(label("Recomendado", "badge", "badge-on"))
            if admin.available() and d.ready and (d.update or not d.installed):
                b = button("Atualizar" if d.installed else "Instalar", lambda d=d: self.offer_driver(d), "caps")
                b.set_sensitive(not self.installing)
                line.append(b)
            self.versions.append(line)
        self.versions.set_visible(bool(self.driver_list))
        self.versions_help.set_visible(any(d.recommended for d in self.driver_list))
        self.server_check.set_visible(any(d.server for d in self.driver_list))

    def offer_driver(self, driver):
        old = next((d for d in self.driver_list if d.installed), None)
        if old == driver:
            title = f"Atualizar o driver para {drivers.short(driver.version)}?"
            back = "Esta atualização não pode ser desfeita pelo app, porque a versão atual pode sair do repositório."
        else:
            title = f"Instalar o {driver.title[0].lower()}{driver.title[1:]} ({drivers.short(driver.version)})?"
            back = (f"Se algo der errado, use Voltar ao driver {old.branch}, nesta página." if old and old.branch
                    else "")
        self.confirm_driver(title, back, ("driver-install", driver.package))

    def restore_driver(self):
        before = drivers.Driver(drivers.previous(self.driver_list))
        self.confirm_driver(f"Voltar ao driver {before.branch}?",
                            "Será instalada a versão mais nova dessa série que o sistema oferece.",
                            ("driver-restore",))

    def confirm_driver(self, title, back, request):
        if self.installing or self.updating:
            return
        text = ("Feche os jogos e salve seus trabalhos. A tela pode piscar. No notebook, ligue o carregador.\n\n"
                "O download pode passar de 500 MB. Depois, será preciso reiniciar. Se houver uma versão mais nova "
                "do kernel, ela pode ser instalada junto.")
        self.ask(title, text + (f"\n\n{back}" if back else ""), (("no", "Agora não"), ("ok", "Continuar")),
                 lambda r: r == "ok" and self.run_driver(request), "ok")

    def run_driver(self, request):
        stages = {"conferindo": "Conferindo o sistema…", "baixando": "Baixando o driver…",
                  "instalando": "Instalando o driver. Não desligue o computador…"}
        self.installing = True
        self.install_label.set_text("Esperando a sua senha…")
        self.install_bar.set_fraction(0)
        self.install_box.set_visible(True)
        if self.refresh_btn:
            self.refresh_btn.set_sensitive(False)
        self.show_versions()

        def show(stage, percent):
            self.install_label.set_text(stages.get(stage, "Trabalhando…"))
            self.install_bar.set_fraction(percent / 100)

        def work():
            error, code = None, 0
            try:
                # Voltar ao anterior também conserta uma instalação interrompida.
                blocks = [c.text for c in health.check() if c.blocks] if request[0] == "driver-install" else []
                if blocks:
                    raise admin.AdminError(blocks[0])
                admin.run(*request, progress=lambda *a: GLib.idle_add(show, *a))
            except (admin.AdminError, OSError) as e:
                error, code = str(e), getattr(e, "code", 0)
            try:
                after = health.check()
            except OSError:
                after = []
            GLib.idle_add(finish, error, code, after)

        def finish(error, code, after):
            self.installing = False
            self.install_box.set_visible(False)
            if self.refresh_btn:
                self.refresh_btn.set_sensitive(True)
            self.load_drivers()
            self.load_health()
            risk = next((c.text for c in after if c.title == health.NEXT and c.status == health.ERROR), None)
            if code == admin.BROKEN or (risk and not error):
                self.ask("Não reinicie ainda", "A troca do driver não terminou bem. "
                         + (risk or "Veja a Saúde do driver nesta página.")
                         + "\n\nUse Voltar ao driver anterior, nesta página, ou tente instalar de novo.",
                         (("ok", "Entendi"),), lambda _r: None)
            elif error:
                self.ask("O driver não foi trocado", f"{error[0].upper()}{error[1:]}.".replace("..", "."),
                         (("ok", "Entendi"),), lambda _r: None)
            else:
                self.ask("Driver instalado", "Reinicie o computador para usar o driver novo. Até lá, jogos podem não "
                         "abrir. Salve seus trabalhos antes.", (("no", "Depois"), ("ok", "Reiniciar agora")),
                         lambda r: r == "ok" and self.reboot(), "ok")
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def reboot():
        gnome = "GNOME" in (GLib.getenv("XDG_CURRENT_DESKTOP") or "") and shutil.which("gnome-session-quit")
        # O GNOME avisa dos programas com trabalho não salvo.
        subprocess.Popen([gnome, "--reboot"] if gnome else ["systemctl", "reboot"], start_new_session=True)

    def refresh_drivers(self):
        self.refresh_btn.set_sensitive(False)
        self.update_row.set_subtitle("Procurando…")

        def work():
            error = None
            try:
                admin.run("driver-refresh")
            except (admin.AdminError, OSError) as e:
                error = str(e)
            GLib.idle_add(finish, error)

        def finish(error):
            self.refresh_btn.set_sensitive(True)
            self.load_drivers()
            self.load_health()
            self.toast(f"Não deu certo: {error}" if error else "Lista de drivers atualizada.")
        threading.Thread(target=work, daemon=True).start()

    def page_graphics(self):
        outer = box(spacing=0)
        self.tabs = Gtk.Stack(vexpand=True)
        outer.append(self.tab_bar(self.tabs))

        split = box(False, 16, margin_start=20, margin_top=14)
        left = box(spacing=8, width_request=290)
        n = len(self.games)
        left.append(label(f"{n} programa" + ("" if n == 1 else "s"), "section", margin_top=8, margin_start=8))
        self.search = Gtk.SearchEntry(placeholder_text="Procurar")
        self.search.connect("search-changed", lambda *_: self.game_list.invalidate_filter())
        left.append(self.search)
        self.game_list = Gtk.ListBox()
        self.game_list.add_css_class("games")
        self.game_list.set_filter_func(
            lambda r: self.search.get_text().casefold() in self.games[r.get_index()].name.casefold())
        for g in self.games:
            line = box(False, 12)
            tex = self.thumb(g)
            line.append(Gtk.Picture(paintable=tex, can_shrink=False) if tex else
                        Gtk.Image(icon_name="jandaia-game-symbolic", pixel_size=40))
            line.append(label(g.name, ellipsize=Pango.EllipsizeMode.END))
            self.game_list.append(line)
        self.game_list.connect("row-selected", self.on_game)
        names = scrolled(self.game_list)
        names.set_hexpand(False)
        left.append(names)
        left.set_hexpand(False)
        split.append(left)
        self.program = box(spacing=16, margin_end=20, margin_bottom=20)
        self.program.append(label("Escolha um jogo na lista." if self.games
                                  else "Nenhum jogo da Steam encontrado.", "dim-label"))
        split.append(scrolled(self.program))
        self.tabs.add_titled(split, "program", "Configurações de programa")

        self.global_box = box(margin=20)
        self.tabs.add_titled(scrolled(self.global_box), "global", "Configurações globais")
        outer.append(self.tabs)

        bar = box(False, 10)
        bar.add_css_class("actionbar")
        self.status = label("", "dim-label", hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        self.restore_btn = button("Restaurar", lambda: self.form and self.form.restore(), "caps")
        self.cancel_btn = button("Cancelar", self.cancel, "caps")
        self.apply_btn = button("Aplicar", self.apply, "suggested-action", "caps")
        for w in (self.status, self.restore_btn, self.cancel_btn, self.apply_btn):
            bar.append(w)
        outer.append(bar)
        self.tabs.connect("notify::visible-child-name", lambda *_: self.reload_form())
        self.refresh_actions()
        return outer

    @staticmethod
    def thumb(g):
        art = g.cover or g.header
        return picture(art, 40, 40) if art else None

    def page_performance(self):
        p = box(spacing=16, margin=20)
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
        self.system_tabs = Gtk.Stack(vexpand=True)
        self.system_tabs.add_titled(self.page_computer(), "computer", "Meu computador")
        self.system_tabs.add_titled(self.page_performance(), "performance", "Desempenho")
        self.system_tabs.connect("notify::visible-child-name", lambda *_: self.update_monitor())
        outer = box(spacing=0)
        outer.append(self.tab_bar(self.system_tabs))
        outer.append(self.system_tabs)
        return outer

    def page_computer(self):
        p, info = box(spacing=16, margin=20), gpu.static_info()
        tables = (
            ("Informações do sistema",
             (("Sistema operacional", GLib.get_os_info("PRETTY_NAME")),
              ("Ambiente gráfico", GLib.getenv("XDG_CURRENT_DESKTOP")),
              ("Sessão gráfica", (GLib.getenv("XDG_SESSION_TYPE") or "").capitalize()))),
            ("Informações da placa de vídeo",
             (("Placa", info.get("Model")), ("Versão do driver", info.get("driver")),
              ("Versão da BIOS de vídeo", info.get("Video BIOS")), ("Tipo de barramento", info.get("Bus Type")),
              ("Endereço no barramento", info.get("Bus Location")))))
        for title, rows in tables:
            table = box(spacing=0)
            table.add_css_class("table")
            for i, (name, value) in enumerate(((title, ""),) + rows):
                line = box(False, 0)
                line.add_css_class("table-row" if i else "table-head")
                line.append(label(name, width_request=300))
                if i:
                    line.append(label(value or "Não informado", selectable=True, hexpand=True, wrap=True))
                table.append(line)
            p.append(table)
        return scrolled(p)

    def page_settings(self):
        p = box(spacing=18, margin=20)
        group = Adw.PreferencesGroup(title="Aparência")
        keys = list(colors.COLORS)
        self.color_row = Adw.ComboRow(title="Cor de destaque", subtitle="Muda na hora em todo o app.",
                                      model=Gtk.StringList.new([colors.COLORS[k][0] for k in keys]),
                                      selected=keys.index(colors.chosen()))
        self.color_row.connect("notify::selected", lambda r, _p: self.on_color(keys[r.get_selected()]))
        group.add(self.color_row)
        p.append(group)
        group = Adw.PreferencesGroup(title="Steam")
        row = Adw.ActionRow(title="Remover o Jandaia de todos os jogos",
                            subtitle="Devolve as opções de inicialização da Steam. Recomendado antes de desinstalar.")
        row.add_suffix(button("Remover", self.unlink_all, "caps"))
        group.add(row)
        p.append(group)
        self.tray_group = group = Adw.PreferencesGroup(title="Segundo plano")
        self.background_row = Adw.SwitchRow(title="Continuar na barra ao fechar a janela",
                                            subtitle="Para encerrar, use Sair no menu do ícone.",
                                            active=options.get("background") is not False)
        self.background_row.connect("notify::active",
                                    lambda r, _p: self.save_option("background", r.get_active()))
        group.add(self.background_row)
        row = Adw.SwitchRow(title="Iniciar com o sistema", subtitle="Abre direto na barra, sem mostrar a janela.",
                            active=options.autostart())
        row.connect("notify::active", self.on_autostart)
        group.add(row)
        p.append(group)
        self.tray_changed()
        group = Adw.PreferencesGroup(title="Atualizações")
        row = Adw.SwitchRow(title="Avisar quando houver versão nova",
                            subtitle="Consulta a página do projeto no máximo uma vez por dia.",
                            active=updater.enabled())
        row.connect("notify::active", lambda r, _p: updater.set_enabled(r.get_active()))
        group.add(row)
        row = Adw.ActionRow(title="Procurar agora")
        row.add_suffix(button("Procurar", lambda: self.check_update(asked=True), "caps"))
        group.add(row)
        p.append(group)
        group = Adw.PreferencesGroup(title="Sobre")
        row = Adw.ActionRow(title=f"Jandaia {__version__}",
                            subtitle="Projeto livre da comunidade, sem vínculo com a NVIDIA.")
        row.add_suffix(button("Código no GitHub", lambda: Gio.AppInfo.launch_default_for_uri(REPO), "caps"))
        group.add(row)
        p.append(group)
        return scrolled(p)

    def on_color(self, key):
        self.app.set_color(key)
        self.save_option("color", key)

    def on_autostart(self, row, _p):
        if row.get_active() == options.autostart():
            return
        try:
            options.set_autostart(row.get_active())
        except OSError as e:
            self.toast(f"Não foi possível salvar: {e}")
            row.set_active(options.autostart())

    def tray_changed(self):
        self.tray_group.set_description("" if self.app.tray.ready else
                                        "Seu ambiente não está mostrando ícones na barra, então fechar a janela "
                                        "encerra o app. No GNOME, a extensão AppIndicator resolve.")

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
            head.add_css_class("program-head")
            tex = self.thumb(g)
            if tex:
                head.append(Gtk.Picture(paintable=tex, can_shrink=False, valign=Gtk.Align.CENTER))
            names = box(spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
            names.append(label(g.name, "section", ellipsize=Pango.EllipsizeMode.END))
            runner = self.steam.runner(g)
            self.runner_label = label(self.runner_text(runner), "dim-label", ellipsize=Pango.EllipsizeMode.END)
            names.append(self.runner_label)
            head.append(names)
            head.append(button("Jogar", lambda: Gio.AppInfo.launch_default_for_uri(
                f"steam://rungameid/{g.appid}"), "suggested-action", "caps"))
            self.program.append(head)
            self.form = SettingsForm(self, g.appid, runner)
            self.program.append(self.form)
        self.refresh_actions()

    @staticmethod
    def runner_text(runner):
        if runner.kind == runners.NATIVE:
            return "Nativo do Linux, sem Proton"
        return f"Abre com: {runner.name}" if runner.name else "Runner não identificado: todos os ajustes serão aplicados"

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
            runner = install_shim()
            form.store()
        except OSError as e:
            self.toast(f"Não foi possível salvar: {e}")
            return
        self.refresh_actions()
        targets = [form.appid] if form.appid else [g.appid for g in self.games]
        ready = self.linked(runner)
        pending = [a for a in targets if a not in ready]
        if not pending:
            self.toast("Aplicado. Vale na próxima vez que o jogo abrir.")
            return
        self.edit_steam(pending, lambda o: steam.link(o, runner),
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
    HOUR = 3600
    TRAY_WAIT = 90  # ao ligar o computador, a barra pode demorar a aparecer

    def __init__(self, background=False):
        super().__init__(application_id=APP_ID)
        self.background = background
        self.window = self.tray = self.new_version = None
        self.driver_news = ""
        self.hours = 0
        self.color_css = Gtk.CssProvider()

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.get_style_manager().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        css = Gtk.CssProvider()
        css.load_from_path(str(Path(__file__).with_name("style.css")))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.set_color(colors.chosen())
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.color_css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER)
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(
            str(Path(__file__).resolve().parent / "icons"))
        Gtk.Window.set_default_icon_name(APP_ID)
        self.tray = Tray(self.get_dbus_connection(), self.show, self.tray_changed)
        self.refresh_tray()
        GLib.timeout_add_seconds(self.HOUR, self.look_for_news)
        try:
            options.refresh_autostart()
        except OSError:
            pass

    def set_color(self, key):
        self.color_css.load_from_string(colors.css(key))

    def do_activate(self):
        if self.background:
            self.background = False
            self.hold()  # sem janela, o GTK encerraria o app
            GLib.timeout_add_seconds(self.TRAY_WAIT, self.leave_if_hidden)
            self.look_for_news()
        else:
            self.show()

    def leave_if_hidden(self):
        """Sem ícone e sem janela, o app ficaria escondido: encerra."""
        if not self.window and not self.tray.ready:
            self.quit()
        return False

    # ---------- barra ----------
    def show(self, *_):
        window = self.window or Window(self)
        token = self.tray.take_token()
        if token:
            window.set_startup_id(token)
        window.present()
        window.update_monitor()
        return window

    def show_drivers(self):
        self.show().go("drivers")

    def show_performance(self):
        window = self.show()
        window.go("system")
        window.system_tabs.set_visible_child_name("performance")

    def leave(self):
        if self.window and (self.window.updating or self.window.installing):
            self.show().toast("Espere a instalação terminar.")
        else:
            self.quit()

    def tray_changed(self):
        if self.window:
            self.window.tray_changed()

    def refresh_tray(self):
        pending = self.driver_news and self.driver_news != options.get("driver_seen")
        items = [("Abrir o Jandaia", self.show),
                 ("Drivers (novidade para a sua placa)" if self.driver_news else "Drivers", self.show_drivers),
                 ("Desempenho", self.show_performance), None, ("Sair", self.leave)]
        if self.new_version:
            items.insert(0, (f"Atualizar para o Jandaia {self.new_version}",
                             lambda: self.show().offer_update()))
        self.tray.update(items, bool(pending or self.new_version))

    # ---------- novidades ----------
    def set_version(self, version):
        self.new_version = version
        self.refresh_tray()
        if self.window:
            self.window.show_version()

    def set_drivers(self, found):
        self.driver_news = drivers.news(found)
        self.refresh_tray()
        if self.window and self.window.is_visible() and self.window.stack.get_visible_child_name() == "drivers":
            self.drivers_seen()

    def drivers_seen(self):
        """A pessoa já viu a novidade: tira o aviso do ícone até surgir outra."""
        if self.driver_news and self.driver_news != options.get("driver_seen"):
            try:
                options.put("driver_seen", self.driver_news)
            except OSError:
                return
            self.refresh_tray()

    def look_for_news(self):
        """Roda a cada hora, mas consulta a internet e os pacotes uma vez por dia."""
        with_drivers, self.hours = self.hours % 24 == 0, self.hours + 1

        def work():
            version = None
            try:
                version = updater.check() if updater.enabled() else None
            except (updater.UpdateError, OSError):
                pass  # sem internet: tenta de novo na próxima hora
            if version:
                GLib.idle_add(self.set_version, version)
            if with_drivers:
                GLib.idle_add(self.set_drivers, drivers.available())
        threading.Thread(target=work, daemon=True).start()
        return True


def main(argv=None):
    background = "--background" in (sys.argv[1:] if argv is None else argv)
    app = App(background)
    if background:
        try:
            app.register(None)
        except GLib.Error:
            return 1
        if app.get_is_remote():
            return 0  # já está aberto: não traz a janela para a frente
    return app.run(None)
