import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jandaia import steam as S  # noqa: E402
from jandaia import updater as U  # noqa: E402
from jandaia.catalog import APP, SETTINGS, build_launch, clean  # noqa: E402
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
        self.assertEqual(build_launch({"fps_limit": "60"}, lambda n: False), ({"DXVK_FRAME_RATE": "60"}, []))

    def test_clean(self):
        self.assertEqual(clean({"vsync": "on", "x": "1", "gpu": "zzz", "sharpen": []}), {"vsync": "on"})

    def test_power(self):
        self.assertIsNone(plausible_power(312.23, 65))
        self.assertEqual(plausible_power(40, 65), 40)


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


if __name__ == "__main__":
    unittest.main()
