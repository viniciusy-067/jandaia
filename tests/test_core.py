import contextlib
import hashlib
import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jandaia import admin  # noqa: E402
from jandaia import drivers as D  # noqa: E402
from jandaia import health as H  # noqa: E402
from jandaia import colors  # noqa: E402
from jandaia import options as O  # noqa: E402
from jandaia import runners as R  # noqa: E402
from jandaia import steam as S  # noqa: E402
from jandaia import updater as U  # noqa: E402
from jandaia.catalog import APP, SETTINGS, build_launch, clean, problems  # noqa: E402
from jandaia.gpu import plausible_power  # noqa: E402
from jandaia.install import install_shim  # noqa: E402
from jandaia.profiles import Profiles  # noqa: E402

VDF = '''"UserLocalConfigStore"
{
\t"Outro"
\t{
\t\t"apps"
\t\t{
\t\t\t"10"
\t\t\t{
\t\t\t\t"LaunchOptions"\t\t"nao mexer"
\t\t\t}
\t\t}
\t}
\t"Software"
\t{
\t\t"Valve"
\t\t{
\t\t\t"Steam"
\t\t\t{
\t\t\t\t"apps"
\t\t\t\t{
\t\t\t\t\t"10"
\t\t\t\t\t{
\t\t\t\t\t\t"Playtime"\t\t"5"
\t\t\t\t\t}
\t\t\t\t\t"20"
\t\t\t\t\t{
\t\t\t\t\t\t"LaunchOptions"\t\t"A=\\"x y\\" %command% -w"
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t}
\t}
}
'''


class Vdf(unittest.TestCase):
    def test_read(self):
        self.assertEqual(S.get_launch_options(VDF), {"20": 'A="x y" %command% -w'})

    def test_set_and_revert_preserves_file(self):
        opts = S.get_launch_options(VDF)["20"]
        linked = S.set_launch_options(VDF, "20", S.link(opts, "/a b/jandaia-run"))
        self.assertEqual(S.get_launch_options(linked)["20"], 'A="x y" "/a b/jandaia-run" %command% -w')
        self.assertEqual(S.set_launch_options(linked, "20", S.unlink(S.get_launch_options(linked)["20"])), VDF)

    def test_insert(self):
        for appid in ("10", "999"):
            got = S.get_launch_options(S.set_launch_options(VDF, appid, 'q"\\z'))
            self.assertEqual(got[appid], 'q"\\z')
            self.assertEqual(got["20"], 'A="x y" %command% -w')

    def test_truncated_is_refused(self):
        with self.assertRaises(S.SteamError):
            S.set_launch_options(VDF[:-3], "20", "x")

    def test_link_roundtrip(self):
        for o in ("", "-novid", "A=1 %command%", "mangohud %command% -x", "ets2-run %command%"):
            once = S.link(o, "/usr/bin/jandaia-run")
            self.assertEqual(S.link(once, "/usr/bin/jandaia-run"), once)
            back = S.unlink(once)
            self.assertIn(back, (o, f"%command% {o}"))


class SteamFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name) / ".local/share/Steam"
        (root / "steamapps").mkdir(parents=True)
        self.cfg = root / "userdata/42/config/localconfig.vdf"
        self.cfg.parent.mkdir(parents=True)
        self.cfg.write_text(VDF)
        for i, n in (("20", "Jogo"), ("30", "Proton 11.0")):
            (root / f"steamapps/appmanifest_{i}.acf").write_text(
                f'"AppState"\n{{\n"appid" "{i}"\n"name" "{n}"\n"installdir" "x"\n}}')
        self.steam = S.Steam(self.tmp.name)

    def test_games_hide_tools(self):
        self.assertEqual([g.name for g in self.steam.games()], ["Jogo"])

    def test_change_backs_up(self):
        with mock.patch.object(S.Steam, "running", return_value=False):
            self.steam.change(["20"], lambda o: S.link(o, "/r/jandaia-run"))
        self.assertTrue(S.is_linked(self.steam.launch_options()["20"]))
        backup, = self.cfg.parent.glob("*.jandaia-*")
        self.assertEqual(backup.read_text(), VDF)

    def test_refuses_while_running(self):
        with mock.patch.object(S.Steam, "running", return_value=True):
            with self.assertRaises(S.SteamError):
                self.steam.change(["20"], lambda o: "x")
        self.assertEqual(self.cfg.read_text(), VDF)


class Launch(unittest.TestCase):
    def test_defaults_change_nothing(self):
        self.assertEqual(build_launch({}), ({}, []))
        self.assertEqual(build_launch({s.key: APP for s in SETTINGS}), ({}, []))

    def test_every_option_does_something(self):
        for s in SETTINGS:
            self.assertEqual(s.options[0][0], APP)
            for value, _ in s.options[1:]:
                if (s.key, value) != ("overlay", "off"):
                    self.assertNotEqual(build_launch({s.key: value}), ({}, []), (s.key, value))

    def test_limit_hides_overlay(self):
        env, wrap = build_launch({"fps_limit": "60"})
        self.assertEqual((env["MANGOHUD_CONFIG"], wrap), ("fps_limit=60,no_display=1", ["mangohud"]))

    def test_without_mangohud(self):
        env, wrap = build_launch({"fps_limit": "60"}, lambda n: False)
        self.assertEqual((env["DXVK_CONFIG"], env["VKD3D_FRAME_RATE"], wrap),
                         ("dxgi.maxFrameRate=60;d3d9.maxFrameRate=60", "60", []))
        self.assertEqual(build_launch({"fps_limit": "60"}, lambda n: False, R.Runner(R.NATIVE)), ({}, []))

    def test_clean(self):
        self.assertEqual(clean({"vsync": "on", "x": "1", "gpu": "zzz", "sharpen": []}), {"vsync": "on"})

    def test_power(self):
        self.assertIsNone(plausible_power(312.23, 65))
        self.assertEqual(plausible_power(40, 65), 40)


def fake_proton(folder, script="", nvapi=b"DXVK_NVAPI_DRS_ DXVK_NVAPI_SET_NGX_DEBUG_OPTIONS"):
    dll = Path(folder) / "files/lib/wine/nvapi/x86_64-windows/nvapi64.dll"
    dll.parent.mkdir(parents=True)
    dll.write_bytes(nvapi)
    (Path(folder) / "proton").write_text("#!/usr/bin/python3\n" + script)
    return Path(folder)


class Runners(unittest.TestCase):
    """O que cada runner recebe, com pastas iguais às de verdade."""

    DLSS = {"dlss_dll": "latest", "dlss_mode": "quality", "dlss_preset": "k", "dlss_indicator": "on"}
    MODE = "DXVK_NVAPI_DRS_NGX_DLSS_SR_MODE"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="casa com espaço ")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def runner(self, name, *args, **kw):
        return R.proton(fake_proton(self.dir / name, *args, **kw))

    def check(self, runner, driver_updater):
        env, _ = build_launch(self.DLSS, lambda n: True, runner, driver_updater)
        return env, set(problems(self.DLSS, runner, lambda n: True, driver_updater))

    def test_valve_with_updater(self):
        for new_driver in (True, False):
            env, bad = self.check(self.runner(f"Proton{new_driver}", "nvngx_update.exe"), new_driver)
            self.assertEqual((env["PROTON_ENABLE_NGX_UPDATER"], env[self.MODE], bad), ("1", "quality", set()))
            self.assertEqual(env["DXVK_NVAPI_DRS_NGX_DLSS_FG_OVERRIDE"], "on")

    def test_valve_without_updater_warns_only_on_new_driver(self):
        runner = self.runner("Proton 11.0")
        self.assertEqual(self.check(runner, True)[1], {"dlss_dll"})
        env, bad = self.check(runner, False)
        self.assertEqual((env["PROTON_ENABLE_NGX_UPDATER"], bad), ("1", set()))

    def test_ge_uses_its_own_download_on_old_driver(self):
        runner = self.runner("GE-Proton", "nvngx_update.exe PROTON_DLSS_UPGRADE")
        env, bad = self.check(runner, False)
        self.assertEqual((env["PROTON_DLSS_UPGRADE"], bad), ("1", set()))
        self.assertNotIn("PROTON_ENABLE_NGX_UPDATER", env)
        env, bad = self.check(runner, True)
        self.assertEqual((env["PROTON_ENABLE_NGX_UPDATER"], bad), ("1", set()))
        self.assertNotIn("PROTON_DLSS_UPGRADE", env)

    def test_ge_without_updater(self):
        env, bad = self.check(self.runner("cachyos", "PROTON_DLSS_UPGRADE"), True)
        self.assertEqual((env["PROTON_DLSS_UPGRADE"], bad), ("1", set()))

    def test_old_proton_warns(self):
        _, bad = self.check(self.runner("Proton 8.0", nvapi=b"velho"), False)
        self.assertEqual(bad, {"dlss_mode", "dlss_preset", "dlss_indicator"})

    def test_native(self):
        env, bad = self.check(R.Runner(R.NATIVE), True)
        self.assertEqual(bad, {"dlss_dll", "dlss_mode", "dlss_preset"})
        self.assertFalse([k for k in env if k.startswith(("PROTON_", "DXVK_NVAPI_DRS_"))])
        self.assertEqual(set(problems({"fps_limit": "60"}, R.Runner(R.NATIVE), lambda n: False)), {"fps_limit"})

    def test_unknown_gets_everything_without_warning(self):
        (self.dir / "estranho").mkdir()
        for runner in (R.Runner(), R.Runner(R.WINE, "Wine"), R.proton(self.dir / "estranho")):
            env, bad = self.check(runner, True)
            self.assertEqual((env["PROTON_ENABLE_NGX_UPDATER"], env[self.MODE], bad), ("1", "quality", set()))

    def test_from_command(self):
        folder = fake_proton(self.dir / "Proton - Experimental")
        steam = ["/s/reaper", "SteamLaunch", "AppId=7", "--"]
        run = R.from_command([*steam, "/s/_v2-entry-point", "--", f"{folder}/proton", "waitforexitandrun",
                              "/j/a.exe"], {})
        self.assertEqual((run.kind, run.name, run.lacks(R.DRS)), (R.PROTON, "Proton - Experimental", False))
        for argv, env, kind in (([*steam, "/j/bin/jogo", "-x"], {}, R.NATIVE),
                                ([*steam, "/outro/compat", "/j/a.exe"], {}, R.UNKNOWN),
                                (["/j/bin/jogo"], {}, R.UNKNOWN),
                                (["/opt/wine-ge/bin/wine64", "a.exe"], {}, R.WINE),
                                (["umu-run", "a.exe"], {}, R.PROTON),
                                (["/usr/bin/umu-run", "a.exe"], {"PROTONPATH": str(folder)}, R.PROTON)):
            self.assertEqual(R.from_command(argv, env).kind, kind, argv)

    def test_driver_updater(self):
        self.assertFalse(R.driver_has_updater([self.dir]))
        (self.dir / "nvidia/wine").mkdir(parents=True)
        (self.dir / "nvidia/wine/nvngx_update.exe").touch()
        self.assertTrue(R.driver_has_updater([self.dir]))


class SteamRunner(unittest.TestCase):
    """O runner de cada jogo, lido dos arquivos da Steam."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / ".local/share/Steam"
        self.common = self.root / "steamapps/common"
        for name in ("Proton 11.0", "Proton 6.3", "Proton - Experimental"):
            fake_proton(self.common / name)
        ge = fake_proton(self.root / "compatibilitytools.d/pasta-ge")
        (ge / "compatibilitytool.vdf").write_text(
            '"compatibilitytools"\n{\n"compat_tools"\n{\n"GE-X" // nome interno\n{\n"install_path" "."\n'
            '"display_name" "GE Bonito"\n}\n}\n}')
        self.steam = S.Steam(tmp.name)

    def choose(self, **tools):
        (self.root / "config").mkdir(exist_ok=True)
        body = "".join(f'"{k[1:]}"\n{{\n"name" "{v}"\n}}\n' for k, v in tools.items())
        (self.root / "config/config.vdf").write_text(
            f'"InstallConfigStore"\n{{\n"Software"\n{{\n"CompatToolMapping"\n{{\n{body}}}\n}}\n}}')

    def game(self, appid, *files):
        folder = self.common / f"jogo{appid}"
        for name in files:
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"MZ" if name.endswith(".exe") else b"\x7fELF")
        return S.Game(appid, "Jogo", folder)

    def test_chosen_in_steam(self):
        self.choose(_1="proton_11", _2="proton_63", _3="proton_experimental", _4="GE-X", _5="sumiu")
        names = [self.steam.runner(self.game(str(i))).name for i in range(1, 6)]
        self.assertEqual(names, ["Proton 11.0", "Proton 6.3", "Proton - Experimental", "GE Bonito", "sumiu"])
        self.assertEqual(self.steam.runner(self.game("5")).kind, R.UNKNOWN)

    def test_not_chosen(self):
        self.choose(_0="proton_11")
        self.assertEqual(self.steam.runner(self.game("1", "bin/x64/jogo")).kind, R.NATIVE)
        self.assertEqual(self.steam.runner(self.game("2", "a.exe")).name, "Proton 11.0")
        self.assertEqual(self.steam.runner(self.game("3", "a.exe", "jogo")).kind, R.UNKNOWN)
        self.assertEqual(self.steam.runner(self.game("4")).kind, R.UNKNOWN)
        info = self.root / "steamapps/compatdata/2/config_info"
        info.parent.mkdir(parents=True)
        info.write_text(f"11.0-100\n{self.common}/Proton - Experimental/files/share/fonts/\n")
        self.assertEqual(self.steam.runner(self.game("2")).name, "Proton - Experimental")

    def test_broken_files(self):
        self.choose(_1="proton_11")
        (self.root / "config/config.vdf").write_text('"cortado" {')
        (self.root / "compatibilitytools.d/pasta-ge/compatibilitytool.vdf").write_text("}")
        self.assertEqual(self.steam.runner(self.game("1")).kind, R.UNKNOWN)


class Runner(unittest.TestCase):
    def run_it(self, content, **env):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "jandaia").mkdir()
            (Path(d) / "jandaia/profiles.json").write_text(content)
            base = {"PATH": os.environ["PATH"], "HOME": d, "XDG_CONFIG_HOME": d, **env}
            r = subprocess.run([ROOT / "bin/jandaia-run", "env"], env=base, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            return dict(x.split("=", 1) for x in r.stdout.splitlines())

    def test_game_beats_global_and_user_beats_all(self):
        data = json.dumps({"global": {"threaded": "on", "sharpen": "25"}, "games": {"7": {"sharpen": "75"}}})
        out = self.run_it(data, SteamAppId="7")
        self.assertEqual((out["__GL_SHARPEN_VALUE"], out["__GL_THREADED_OPTIMIZATIONS"]), ("75", "1"))
        self.assertEqual(self.run_it(data, SteamAppId="8")["__GL_SHARPEN_VALUE"], "25")
        self.assertEqual(self.run_it(data, SteamAppId="7", __GL_SHARPEN_VALUE="9")["__GL_SHARPEN_VALUE"], "9")

    def test_applies_what_the_proton_accepts(self):
        with tempfile.TemporaryDirectory() as d:
            folder = fake_proton(d + "/GE", "PROTON_DLSS_UPGRADE")
            (folder / "proton").write_text("#!/bin/sh\n# PROTON_DLSS_UPGRADE\nexec env\n")
            (folder / "proton").chmod(0o755)
            (Path(d) / "jandaia").mkdir()
            (Path(d) / "jandaia/profiles.json").write_text('{"global": {"dlss_dll": "latest"}}')
            r = subprocess.run([ROOT / "bin/jandaia-run", folder / "proton", "run", "a.exe"], capture_output=True,
                               text=True, env={"PATH": os.environ["PATH"], "HOME": d, "XDG_CONFIG_HOME": d})
            self.assertIn("PROTON_DLSS_UPGRADE=1", r.stdout.splitlines(), r.stderr)

    def test_broken_profile_still_runs(self):
        for bad in ("{nada", "[]", '{"global": 3, "games": []}'):
            self.assertIn("HOME", self.run_it(bad))


class Shim(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="casa com espaço ")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        (self.home / "jandaia").mkdir()
        (self.home / "jandaia/profiles.json").write_text('{"global": {"threaded": "on"}}')

    def run_shim(self, path, *args):
        r = subprocess.run([path, *args], env={"PATH": os.environ["PATH"], "XDG_CONFIG_HOME": self.tmp.name},
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_appimage_copy_then_uninstalled(self):
        with mock.patch.dict(os.environ, {"APPIMAGE": "/x"}):
            for _ in range(2):  # instalar por cima também precisa funcionar
                path = install_shim(self.home)
        self.assertIn("__GL_THREADED_OPTIMIZATIONS=1", self.run_shim(path, "env"))
        shutil.rmtree(self.home / ".local/share/jandaia/app")
        self.assertNotIn("__GL_THREADED", self.run_shim(path, "env"))
        self.assertEqual(self.run_shim(path, "--", "printf", "%s|", "a b", "c"), "a b|c|")

    def test_link_recognizes_old_runner(self):
        path = install_shim(self.home)
        old = S.link("A=1 %command%", "/usr/bin/jandaia-run")
        self.assertFalse(S.uses(old, path))
        self.assertEqual(S.link(old, path), f'A=1 "{path}" %command%')
        self.assertTrue(S.uses(S.link(old, path), path))


class Updater(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.site = self.dir / "releases/download/v9.9.9"
        self.site.mkdir(parents=True)
        (self.site / "Jandaia-x86_64.AppImage").write_bytes(b"novo" * 100000)
        self.sums(hashlib.sha256(b"novo" * 100000).hexdigest())

        class Handler(http.server.SimpleHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/releases/latest":
                    self.send_response(302)
                    self.send_header("Location", "/releases/tag/v9.9.9")
                    self.end_headers()
                elif self.path == "/releases/tag/v9.9.9":
                    self.send_response(200)
                    self.end_headers()
                else:
                    super().do_GET()

            def log_message(self, *_):
                pass
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=self.tmp.name))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        self.image = self.dir / "Meu Jandaia.AppImage"
        self.image.write_bytes(b"antigo")
        for p in (mock.patch.object(U, "REPO", self.url), mock.patch.object(U, "RAW", self.url),
                  mock.patch.dict(os.environ, {"XDG_CACHE_HOME": self.tmp.name + "/cache",
                                               "XDG_CONFIG_HOME": self.tmp.name + "/config",
                                               "APPIMAGE": str(self.image)})):
            p.start()
            self.addCleanup(p.stop)

    def sums(self, digest):
        (self.site / "SHA256SUMS").write_text(f"{digest}  Jandaia-x86_64.AppImage\n")

    def test_versions(self):
        self.assertTrue(U.is_newer("0.10.0", "0.9.9"))
        for v in ("0.1.0", "0.0.9", "1.0", "1.0.0-rc1", "", None):
            self.assertFalse(U.is_newer(v, "0.1.0"), v)

    def test_checks_once_a_day(self):
        self.assertEqual(U.check(), "9.9.9")
        with mock.patch.object(U, "latest", side_effect=U.UpdateError("sem internet")):
            self.assertEqual(U.check(), "9.9.9")
            with self.assertRaises(U.UpdateError):
                U.check(force=True)

    def test_offline(self):
        with mock.patch.object(U, "REPO", "http://127.0.0.1:9"), mock.patch.object(U, "RAW", "http://127.0.0.1:9"):
            with self.assertRaises(U.UpdateError):
                U.check()
            self.assertEqual(U.notes("9.9.9"), "")

    def test_notes_only_newer(self):
        (self.dir / "v9.9.9").mkdir()
        (self.dir / "v9.9.9/CHANGELOG.md").write_text(
            "## [9.9.9] - x\n\n### Novo\n\n- **A** `b`\n\n## [0.0.1] - x\n\n- velho\n")
        self.assertEqual(U.notes("9.9.9"), "Novo:\n\n• A b")

    def test_appimage_replaced(self):
        self.assertEqual(U.kind(), "appimage")
        seen = []
        self.assertEqual(U.update("9.9.9", "appimage", seen.append), str(self.image))
        self.assertEqual(self.image.read_bytes(), b"novo" * 100000)
        self.assertTrue(os.access(self.image, os.X_OK))
        self.assertEqual(seen[-1], 1)

    def test_tampered_file_is_refused(self):
        self.sums("0" * 64)
        with self.assertRaisesRegex(U.UpdateError, "não confere"):
            U.update("9.9.9", "appimage")
        self.assertEqual(self.image.read_bytes(), b"antigo")
        self.assertFalse((self.dir / "cache/jandaia/download").exists())

    def test_can_be_disabled(self):
        self.assertTrue(U.enabled())
        U.set_enabled(False)
        self.assertFalse(U.enabled())


class Helper(unittest.TestCase):
    """O programa que roda como administrador."""

    path = ROOT / "helper/jandaia-helper"

    def setUp(self):
        loader = importlib.machinery.SourceFileLoader("helper", str(self.path))
        spec = importlib.util.spec_from_loader("helper", loader)
        with mock.patch.object(sys, "dont_write_bytecode", True):
            self.helper = importlib.util.module_from_spec(spec)
            loader.exec_module(self.helper)

    def test_refuses_anything_outside_the_list(self):
        with mock.patch.object(os, "geteuid", return_value=0), \
                mock.patch.object(subprocess, "run", side_effect=AssertionError("executou")), \
                contextlib.redirect_stderr(io.StringIO()):
            for argv in ([], ["sh"], ["driver-refresh", "x"], ["driver-refresh;id"], ["--help"], [""]):
                self.assertEqual(self.helper.main(argv), self.helper.INVALID, argv)

    def test_refuses_common_user(self):
        if os.geteuid() == 0:
            self.skipTest("rodando como administrador")
        r = subprocess.run([self.path, "driver-refresh"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_ignores_planted_modules_and_environment(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("subprocess.py", "syslog.py", "fcntl.py"):
                Path(d, name).write_text("raise SystemExit(99)")
            r = subprocess.run([self.path, "nada"], cwd=d, env={"PYTHONPATH": d}, capture_output=True)
            self.assertEqual(r.returncode, 2)

    def test_every_action_asks_for_the_password(self):
        tree = ElementTree.parse(next((ROOT / "helper").glob("*.policy")))
        found = {}
        for action in tree.iter("action"):
            notes = {a.get("key").rsplit(".", 1)[1]: a.text for a in action.iter("annotate")}
            self.assertEqual(notes["path"], admin.HELPER)
            self.assertEqual(action.get("id"), f"io.github.viniciusy-067.jandaia.{notes['argv1']}")
            defaults = {e.tag: e.text for e in action.find("defaults")}
            self.assertEqual((defaults["allow_any"], defaults["allow_inactive"]), ("no", "no"))
            self.assertIn(defaults["allow_active"], ("auth_admin", "auth_admin_keep"))
            found[notes["argv1"]] = action
        self.assertEqual(set(found), set(self.helper.ACTIONS))

    def test_app_only_trusts_system_helper(self):
        with tempfile.NamedTemporaryFile() as f, mock.patch.object(shutil, "which", return_value="/x"), \
                mock.patch.dict(os.environ):
            os.environ.pop("APPIMAGE", None)
            with mock.patch.object(admin, "HELPER", f.name):
                self.assertEqual(admin.available(), os.geteuid() == 0)
            with mock.patch.object(admin, "HELPER", "/usr/bin/env"):
                self.assertEqual(admin.available(), not os.path.islink("/usr/bin/env"))
                os.environ["APPIMAGE"] = "/x"
                self.assertFalse(admin.available())

    def test_denied_password(self):
        with self.assertRaisesRegex(admin.AdminError, "permissão"):
            self.pretend("exit 126")

    def pretend(self, script, progress=lambda *_: None):
        """Troca o pkexec por um programa que só fala."""
        real = subprocess.Popen
        with mock.patch.object(subprocess, "Popen", lambda _c, **k: real(["/bin/sh", "-c", script], **k)), \
                contextlib.redirect_stdout(io.StringIO()):
            return admin.run("driver-install", "x", progress=progress)

    def test_progress_and_reasons(self):
        seen = []
        out = self.pretend("echo @etapa baixando 40; echo solto; echo @etapa x y; echo @etapa instalando 100",
                           lambda *a: seen.append(a))
        self.assertEqual(seen, [("baixando", 40), ("instalando", 100)])
        self.assertIn("solto", out)
        with self.assertRaisesRegex(admin.AdminError, "outros programas: steam") as e:
            self.pretend("echo @motivo remocao steam; exit 5")
        self.assertEqual(e.exception.code, 5)
        with self.assertRaises(admin.AdminError) as e:
            self.pretend("exit 6")
        self.assertEqual(e.exception.code, admin.BROKEN)

    def test_every_reason_has_a_text(self):
        used = set(re.findall(r'refuse\("(\w+)"', self.path.read_text("utf-8")))
        self.assertEqual(used, set(admin.REASONS))

    def test_only_driver_packages_can_be_removed(self):
        for name in ("nvidia-driver-580-open", "libnvidia-gl-580", "libnvidia-cfg1-580-server", "nvidia-dkms-580-open",
                     "linux-modules-nvidia-580-open-7.0.0-56-generic", "nvidia-firmware-580-580.196.07",
                     "xserver-xorg-video-nvidia-580", "nvidia-kernel-source-580-open", "nvidia-utils-580"):
            self.assertTrue(self.helper.REMOVABLE.fullmatch(name), name)
        for name in ("steam", "nvidia-prime", "nvidia-settings", "nvidia-container-toolkit", "nvidia-cuda-toolkit",
                     "linux-image-7.0.0-56-generic", "linux-modules-7.0.0-56-generic", "libnvidia-egl-wayland1",
                     "xserver-xorg", "zorin-desktop-580", "linux-modules-nvidia-580\nsteam"):
            self.assertFalse(self.helper.REMOVABLE.fullmatch(name), name)

    def test_driver_targets(self):
        packages = {"linux-image-generic-hwe-24.04": "1", "linux-headers-generic-hwe-24.04": "1",
                    "libnvidia-gl-580:i386": "1", "nvidia-driver-580-open": "1"}
        module = "linux-modules-nvidia-620-open-generic-hwe-24.04"
        self.assertEqual(self.helper.targets("nvidia-driver-620-open", module, packages),
                         ["nvidia-driver-620-open", module, "linux-image-generic-hwe-24.04",
                          "linux-headers-generic-hwe-24.04", "libnvidia-gl-620:i386"])
        self.assertEqual(self.helper.targets("nvidia-driver-620-open", module, {}), ["nvidia-driver-620-open", module])
        self.assertIsNone(self.helper.targets("nvidia-driver-620", module, {}))


class Drivers(unittest.TestCase):
    DEVICES = """== /sys/devices/pci0000:00/0000:01:00.0 ==
modalias : pci:v000010DE
vendor   : NVIDIA Corporation
driver   : nvidia-driver-580-server-open - distro non-free
driver   : nvidia-driver-620-open - distro non-free recommended
driver   : nvidia-driver-580 - distro non-free
driver   : nvidia-driver-580-open - distro non-free
driver   : xserver-xorg-video-nouveau - distro free builtin
"""
    POLICY = """nvidia-driver-580:
  Installed: (none)
  Candidate: 580.2-0ubuntu1
nvidia-driver-580-open:
  Installed: 580.1-0ubuntu1
  Candidate: 580.2-0ubuntu1
  Version table:
     580.2-0ubuntu1 500
nvidia-driver-580-server-open:
  Installed: (none)
  Candidate: 580.2-0ubuntu1
nvidia-driver-620-open:
  Installed: (none)
  Candidate: 620.5-0ubuntu1
"""

    def available(self, devices=DEVICES, installed=("nvidia-driver-580-open",)):
        def run(program, *_a, **_k):
            if _a[0] == "list":
                return "nvidia-driver-620-open, (kernel modules provided by linux-modules-nvidia-620-open-generic)\n"
            return {"ubuntu-drivers": devices, "apt-cache": self.POLICY}[program]
        with mock.patch.object(D, "_run", run), mock.patch.object(D, "installed_packages", lambda: list(installed)), \
                mock.patch.object(shutil, "which", return_value="/x"):
            return D.available()

    def test_order_and_flags(self):
        found = self.available()
        self.assertEqual([d.package[14:] for d in found], ["620-open", "580-open", "580", "580-server-open"])
        self.assertEqual([d.package[14:] for d in found if d.recommended], ["620-open"])
        self.assertEqual([(d.package[14:], d.update) for d in found if d.installed], [("580-open", True)])

    def test_summary(self):
        text = D.summary(self.available())
        self.assertIn("atualização para o seu driver: 580.2.", text)
        self.assertIn("recomenda o driver 620", text)
        same = [D.Driver("nvidia-driver-620-open", "620.5", "620.5", True)]
        self.assertEqual(D.summary(same), "O driver 620 está em dia.")
        self.assertIn("não foi instalado", D.summary([D.Driver("nvidia-driver-620-open", "620.5")]))

    def test_without_ubuntu_drivers(self):
        self.assertEqual([d.package for d in self.available(devices="")], ["nvidia-driver-580-open"])
        with mock.patch.object(shutil, "which", return_value=None):
            self.assertEqual(D.available(), [])

    def test_ready_and_previous(self):
        found = self.available()
        self.assertEqual([d.package for d in found if d.ready], ["nvidia-driver-620-open"])
        with tempfile.TemporaryDirectory() as d, mock.patch.object(D, "HISTORY", Path(d, "h.json")):
            self.assertEqual(D.previous(found), "")
            for text, expected in (("[1]", ""), ("{}", ""), ('[{"package": "bash"}]', ""),
                                   ('[{"package": "nvidia-driver-595-open"}, {"package": "nvidia-driver-580-open"}]',
                                    "nvidia-driver-595-open")):
                D.HISTORY.write_text(text)
                self.assertEqual(D.previous(found), expected)

    def test_debian_name(self):
        d = D.Driver("nvidia-driver", "550.1-1", "550.1-1")
        self.assertEqual((d.title, d.branch, d.kind), ("Driver 550", 550, ""))
        self.assertEqual(D.Driver("nvidia-driver").title, "Driver NVIDIA")
        self.assertEqual(D.short("1:550.1-1"), "550.1")
        self.assertEqual(D.short("580.1_k6.12.0_1-1.4"), "580.1")

    def distro(self, folder, text):
        root = Path(folder)
        (root / "etc").mkdir(exist_ok=True)
        (root / "etc/os-release").write_text(text)
        return root

    def test_family(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(D.family(d), "")
            for text, expected in (('ID=zorin\nID_LIKE="ubuntu debian"\n', "ubuntu"), ("ID=debian\n", "debian"),
                                   ('ID="nobara"\nID_LIKE="rhel centos fedora"\n', "fedora"),
                                   ("ID=cachyos\nID_LIKE=arch\n", "arch"),
                                   ('ID="opensuse-leap"\nID_LIKE="suse opensuse"\n', "suse"),
                                   ("ID=nixos\nVARIANT_ID=arch\n", "")):
                self.assertEqual(D.family(self.distro(d, text)), expected, text)

    def test_guide(self):
        found = [D.Driver("nvidia-utils", "620.5", "620.5")]
        with tempfile.TemporaryDirectory() as d:
            for text, command in (("ID=arch", "sudo pacman -Syu"), ("ID=nixos", ""),
                                  ('ID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"', "sudo zypper dup"),
                                  ('ID="opensuse-leap"\nID_LIKE="suse opensuse"', "sudo zypper update"),
                                  ('ID="opensuse-slowroll"\nID_LIKE="opensuse suse"', "sudo zypper dup"),
                                  ('ID="opensuse-microos"\nID_LIKE="suse opensuse opensuse-tumbleweed"', ""),
                                  ('ID="aeon"\nID_LIKE="suse opensuse"', ""),
                                  ("ID=fedora", "sudo dnf upgrade --refresh")):
                root = self.distro(d, text)
                self.assertEqual(D.guide(found, root).command, command)
                # Sem o driver, o pacote depende da placa: só o guia oficial.
                self.assertEqual(D.guide([], root).command, "")
                self.assertTrue(D.guide([], root).url.startswith("https://"))
            root = self.distro(d, "ID=debian")
            old, new = ([D.Driver("nvidia-driver", v, v)] for v in ("550.163.01-2", "620.5-1"))
            self.assertIn("sem manutenção", D.guide(old, root).text)
            self.assertNotIn("sem manutenção", D.guide(new, root).text)  # veio do repositório da NVIDIA
            self.assertEqual(D.guide(old, root).command, "sudo apt update && sudo apt upgrade")
            root = self.distro(d, "ID=fedora")
            (root / "run").mkdir()
            (root / "run/ostree-booted").touch()
            self.assertEqual(D.guide(found, root).command, "rpm-ostree upgrade")

    def other(self, name, answers):
        def run(*command, **_k):
            return answers.get(command[0] + (" " + command[1] if command[0] == "pacman" else ""), "")
        with mock.patch.object(D, "family", lambda: name), mock.patch.object(D, "_run", run), \
                mock.patch.object(shutil, "which", return_value="/x"):
            return [(d.package, d.version, d.installed, d.update) for d in D.available()]

    def test_fedora(self):
        listed = "akmod-nvidia-580xx|580.9\nakmod-nvidia|620.10\nakmod-nvidia|615.78\n"
        missing = "package akmod-nvidia is not installed\n"
        self.assertEqual(self.other("fedora", {"rpm": missing, "dnf": listed}),
                         [("akmod-nvidia", "620.10", "", False), ("akmod-nvidia-580xx", "580.9", "", False)])
        self.assertEqual(self.other("fedora", {"rpm": missing + "akmod-nvidia-580xx|580.9\n", "dnf": listed}),
                         [("akmod-nvidia-580xx", "580.9", "580.9", False)])
        # A lista guardada pelo sistema pode ser mais antiga que o driver instalado.
        self.assertEqual(self.other("fedora", {"rpm": "akmod-nvidia|620.11\n", "dnf": listed}),
                         [("akmod-nvidia", "620.11", "620.11", False)])
        self.assertEqual(self.other("fedora", {}), [])

    def test_arch(self):
        listed = "Repository      : extra\nName            : nvidia-utils\nVersion         : 620.5-2\n"
        self.assertEqual(self.other("arch", {"pacman -Q": "lib32-nvidia-utils 620.4-1\nnvidia-utils 620.4-1\n",
                                             "pacman -Si": listed}), [("nvidia-utils", "620.5", "620.4", True)])
        self.assertEqual(self.other("arch", {"pacman -Q": "nvidia-utils 620.5-1\n", "pacman -Si": listed}),
                         [("nvidia-utils", "620.5", "620.5", False)])  # só refeito para outro kernel
        self.assertEqual(self.other("arch", {"pacman -Q": "nvidia-580xx-utils 580.9-1\n", "pacman -Si": listed}),
                         [("nvidia-580xx-utils", "580.9", "580.9", False)])

    def test_suse(self):
        row = '<solvable status="x" name="{}" kind="package" edition="{}" arch="x86_64" repository="r"/>\n'
        listed = (row.format("nvidia-open-driver-G07-signed-kmp-default", "620.5_k7.3.10_1-1.4")
                  + row.format("nvidia-open-driver-G07-signed-kmp-longterm", "620.5_k6.18_1-1.4")
                  + row.format("nvidia-open-driver-G06-signed-kmp-default", "580.9_k7.3.10_1-1.6")
                  + row.format("nvidia-settings", "580.9-1.1"))
        new, old = "nvidia-open-driver-G07-signed", "nvidia-open-driver-G06-signed"
        self.assertEqual(self.other("suse", {"zypper": listed}), [(new, "620.5", "", False), (old, "580.9", "", False)])
        self.assertEqual(self.other("suse", {"zypper": listed, "rpm": "nvidia-open-driver-G06-signed-kmp-default|"
                                             "580.8_k7.3.9_1\nnvidia-settings|580.9\n"}), [(old, "580.9", "580.8", True)])
        self.assertEqual(self.other("suse", {"rpm": "nvidia-gfxG05-kmp-default|470.256.02_k6.12_1\n"}),
                         [("nvidia-gfxG05", "470.256.02", "470.256.02", False)])
        self.assertEqual(D.Driver(new, "620.5").kind, "Módulo aberto")


class Docs(unittest.TestCase):
    def test_readme_lists_every_setting(self):
        readme = (ROOT / "README.md").read_text("utf-8")
        self.assertEqual([s.title for s in SETTINGS if f"| {s.title} |" not in readme], [])

    def test_changelog_has_current_version(self):
        r = subprocess.run([sys.executable, ROOT / "packaging/release_notes.py"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class Storage(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Profiles(Path(d) / "a/p.json")
            p.globals, p.games = {"vsync": "on"}, {"7": {"vsync": "app"}, "8": {}}
            p.save()
            q = Profiles(p.path)
            self.assertEqual((q.effective("7"), q.effective("8"), q.games),
                             ({"vsync": "app"}, {"vsync": "on"}, {"7": {"vsync": "app"}}))


class OptionsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp.name})
        patch.start()
        self.addCleanup(patch.stop)

    def test_options_keep_each_other(self):
        O.put("background", True)
        U.set_enabled(False)
        self.assertTrue(O.get("background"))
        self.assertFalse(U.enabled())

    def test_autostart_entry_survives_strange_paths(self):
        from gi.repository import GLib
        for target in ("/usr/bin/jandaia", '/home/a b/50% "$x"`\\/Jandaia.AppImage'):
            f = GLib.KeyFile()
            f.load_from_data(O.entry(target), len(O.entry(target).encode()), GLib.KeyFileFlags.NONE)
            _, argv = GLib.shell_parse_argv(f.get_string("Desktop Entry", "Exec"))
            self.assertEqual([a.replace("%%", "%") for a in argv], [target, "--background"])
            self.assertEqual(f.get_string("Desktop Entry", "TryExec"), target)

    def test_autostart_on_off_and_moved(self):
        self.assertFalse(O.autostart())
        O.refresh_autostart()
        self.assertFalse(O.autostart_path().exists())
        with mock.patch.dict(os.environ, {"APPIMAGE": "/a/J.AppImage"}):
            O.set_autostart(True)
            self.assertTrue(O.autostart())
        with mock.patch.dict(os.environ, {"APPIMAGE": "/b/J.AppImage"}):
            O.refresh_autostart()
        self.assertIn("/b/J.AppImage", O.autostart_path().read_text())
        # desligado pelas ferramentas do sistema: continua desligado
        O.autostart_path().write_text(O.entry("/x") + "Hidden=true\n")
        O.refresh_autostart()
        self.assertFalse(O.autostart())
        self.assertIn("/x", O.autostart_path().read_text())
        O.set_autostart(False)
        self.assertFalse(O.autostart_path().exists())

    def test_driver_news(self):
        old = D.Driver("nvidia-driver-580-open", "580.1", "580.1")
        self.assertEqual(D.news([]), "")
        self.assertEqual(D.news([D.Driver("nvidia-driver-620-open", "620.5", "", True)]), "")
        self.assertEqual(D.news([old]), "")
        self.assertEqual(D.news([D.Driver("nvidia-driver-580-open", "580.2", "580.1")]),
                         "nvidia-driver-580-open 580.2")
        self.assertEqual(D.news([D.Driver("nvidia-driver-620-open", "620.5", "", True), old]),
                         "nvidia-driver-620-open 620.5")


if __name__ == "__main__":
    unittest.main()


class Colors(unittest.TestCase):
    @staticmethod
    def contrast(a, b):
        def light(color):
            parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            r, g, b = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b
        high, low = sorted((light(a), light(b)), reverse=True)
        return (high + 0.05) / (low + 0.05)

    def test_every_color_is_complete_and_readable(self):
        for key, (_, values) in colors.COLORS.items():
            with self.subTest(key):
                self.assertEqual(len(values), len(colors.NAMES))
                c = dict(zip(colors.NAMES, values))
                for text, back in ((c["accent_fg_color"], c["accent_bg_color"]), (c["accent_color"], "#262626"),
                                   (c["notice_fg"], c["notice_bg"]), (c["attention_fg"], c["attention_bg"])):
                    self.assertGreaterEqual(self.contrast(text, back), 4.5, (text, back))
                self.assertNotEqual(c["attention_bg"], c["accent_bg_color"])

    def test_style_only_uses_known_colors(self):
        style = (Path(colors.__file__).with_name("style.css")).read_text("utf-8")
        known = set(colors.NAMES) | set(re.findall(r"@define-color (\w+)", style))
        self.assertLessEqual(set(re.findall(r"@(\w+)", style)) - {"define"}, known)

    def test_unknown_choice_uses_the_default(self):
        for saved, expected in (("blue", "blue"), ("roxo", colors.DEFAULT), (["blue"], colors.DEFAULT),
                                (None, colors.DEFAULT)):
            with mock.patch.object(O, "get", return_value=saved):
                self.assertEqual(colors.chosen(), expected)


class Health(unittest.TestCase):
    """Um sistema de mentira, montado em uma pasta, com um problema por vez."""

    NOW, NEXT = "7.0.0-44-generic", "7.0.0-56-generic"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.write("sys/bus/pci/devices/0000:01:00.0/vendor", "0x10de\n")
        self.write("sys/bus/pci/devices/0000:01:00.0/class", "0x030000\n")
        self.write("proc/driver/nvidia/version", "NVRM version: NVIDIA UNIX Open Kernel Module  580.196.07  Release\n")
        self.write("proc/modules", "nvidia 14741504 35 - Live 0x0\n")
        self.write("var/lib/dpkg/status", "")
        self.write("usr/bin/ls", "")
        self.secure_boot(0)
        (self.root / "boot").mkdir()
        (self.root / "boot/vmlinuz").symlink_to(f"vmlinuz-{self.NEXT}")
        self.modules = {self.NOW: ("580.196.07", "Canonical"), self.NEXT: ("580.196.07", "Canonical")}
        self.audit, self.packages, self.modinfo = "", "ii  nvidia-driver-580-open\n", True
        self.free = 100 * H.GB
        for patch in (mock.patch.object(H, "_run", self.run_command), mock.patch.object(H, "_free", lambda p: self.free),
                      mock.patch.object(H.os, "uname", lambda: mock.Mock(release=self.NOW))):
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def secure_boot(self, value):
        path = self.root / H.SECURE_BOOT
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bytes([6, 0, 0, 0, value]))

    def run_command(self, *command):
        if command[0] == "modinfo":
            if not self.modinfo:
                return ""
            if command[1] == "--version":
                return "kmod version 31\n"
            version, signer = self.modules.get(command[2], ("", "")) if command[5] == "nvidia" else ("", "")
            return {"version": version, "signer": signer}[command[4]] + "\n"
        return self.audit if command[0] == "dpkg" else self.packages

    def problems(self):
        return {c.title: (c.status, c.text) for c in H.check(self.root) if c.status != H.OK}

    def only(self, title, status, *words):
        problems = self.problems()
        self.assertEqual(list(problems), [title])
        self.assertEqual(problems[title][0], status)
        for word in words:
            self.assertIn(word, problems[title][1])

    def test_healthy(self):
        self.assertEqual(self.problems(), {})
        self.assertEqual(len(H.check(self.root)), 6)
        self.secure_boot(1)
        self.assertEqual(self.problems(), {})

    def test_next_kernel_without_driver(self):
        del self.modules[self.NEXT]
        self.only("Próxima vez que ligar", H.ERROR, self.NEXT, "antes de reiniciar")

    def test_updated_but_not_restarted(self):
        self.modules[self.NOW] = ("620.73.04", "Canonical")
        self.only("Driver em funcionamento", H.WARNING, "620.73.04", "580.196.07", "Reinicie")

    def test_nouveau_in_use(self):
        (self.root / "proc/driver/nvidia/version").unlink()
        self.write("proc/modules", "nouveau 1 0 - Live 0x0\n")
        self.only("Driver em funcionamento", H.ERROR, "nouveau")

    def test_nothing_installed(self):
        (self.root / "proc/driver/nvidia/version").unlink()
        self.write("proc/modules", "")
        self.modules.clear()
        (self.root / "boot/vmlinuz").unlink()
        self.write(f"lib/modules/{self.NOW}/modules.dep", "")
        self.only("Driver em funcionamento", H.ERROR, "não está instalado")

    def test_secure_boot_refuses_the_module(self):
        (self.root / "proc/driver/nvidia/version").unlink()
        self.secure_boot(1)
        self.modules = {k: ("580.196.07", "") for k in self.modules}
        problems = self.problems()
        self.assertEqual(set(problems), {"Driver em funcionamento", "Secure Boot"})
        self.assertIn("não tem assinatura", problems["Secure Boot"][1])

    def test_next_module_unsigned(self):
        self.secure_boot(1)
        self.modules[self.NEXT] = ("580.196.07", "")
        self.only("Secure Boot", H.WARNING, "próximo kernel")

    def test_run_file(self):
        self.write("usr/bin/nvidia-uninstall", "")
        self.only("Origem do driver", H.ERROR, "misturados")
        self.packages = "rc  nvidia-driver-580-open\n"
        self.only("Origem do driver", H.WARNING, ".run")

    def test_interrupted_and_full_disk(self):
        self.audit = "The following packages are only half configured"
        self.only("Pacotes do sistema", H.ERROR, "dpkg --configure -a")
        self.audit, self.free = "", H.GB
        self.only("Espaço em disco", H.WARNING, "1.0 GB")

    def test_without_card(self):
        self.write("sys/bus/pci/devices/0000:01:00.0/vendor", "0x8086\n")
        self.only("Driver em funcionamento", H.WARNING, "Nenhuma placa")

    def test_missing_tools_are_not_a_problem(self):
        self.modinfo = False
        (self.root / "var/lib/dpkg/status").unlink()
        self.assertEqual(self.problems(), {})

    def test_newest_kernel_when_there_is_no_link(self):
        (self.root / "boot/vmlinuz").unlink()
        for release in ("6.9.1-1", "6.10.0-2", "6.10.0-1"):
            self.write(f"lib/modules/{release}/modules.dep", "")
        self.write("lib/modules/7.0.0-sobra/outro", "")
        self.assertEqual(H.next_kernel(self.root), "6.10.0-2")
