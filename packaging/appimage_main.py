"""Entrada do AppImage: carrega o que vem no pacote e limpa o ambiente,
para que a Steam e outros programas abertos pelo app não herdem nada dele."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jandaia import app  # noqa: E402
from gi.repository import GdkPixbuf, Gio, GLib  # noqa: E402

# Cada chamada faz a biblioteca ler agora a variável que será removida abaixo.
GLib.get_system_data_dirs()
Gio.SettingsSchemaSource.get_default()
Gio.ProxyResolver.get_default()
GdkPixbuf.Pixbuf.new_from_file(str(Path(app.__file__).parent / "icons/jandaia.svg"))

cache = os.environ.pop("GDK_PIXBUF_MODULE_FILE", None)
if cache:
    Path(cache).unlink(missing_ok=True)
for name in ("GSETTINGS_SCHEMA_DIR", "GI_TYPELIB_PATH", "GIO_MODULE_DIR", "PYTHONHOME",
             "PYTHONDONTWRITEBYTECODE", "PYTHONNOUSERSITE"):
    os.environ.pop(name, None)
for name, old in (("LD_LIBRARY_PATH", "JANDAIA_OLD_LD"), ("XDG_DATA_DIRS", "JANDAIA_OLD_DATA")):
    value = os.environ.pop(old, "")
    if value:
        os.environ[name] = value
    else:
        os.environ.pop(name, None)

if __name__ == "__main__":
    sys.exit(app.main())
