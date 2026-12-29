"""Mostra a parte do CHANGELOG da versão atual, seguida de como instalar."""

import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
version = re.search(r'__version__ = "(.+)"', (root / "jandaia/__init__.py").read_text())[1]
found = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## |\Z)",
                  (root / "CHANGELOG.md").read_text(), re.S | re.M)
if not found:
    sys.exit(f"O CHANGELOG.md não tem a versão {version}")
print(found[1].strip())
print("\nComo instalar: https://github.com/viniciusy-067/jandaia#instalar")
