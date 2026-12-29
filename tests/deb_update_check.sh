#!/bin/sh
# Atualiza o .deb instalado para uma versão 9.9.9 de mentira, servida neste computador.
# Instala pacotes: use só no CI ou em um contêiner.
set -eu
work=$(mktemp -d); site=$work/site/releases/download/v9.9.9
mkdir -p "$site"; cp -r . "$work/src"
sed -i 's/^__version__ = .*/__version__ = "9.9.9"/' "$work/src/jandaia/__init__.py"
"$work/src/build-deb.sh"
cp "$work/src/dist/jandaia_9.9.9_all.deb" "$site/jandaia.deb"
(cd "$site" && sha256sum jandaia.deb > SHA256SUMS)
python3 -m http.server 8931 --bind 127.0.0.1 --directory "$work/site" >/dev/null 2>&1 &
server=$!; trap 'kill $server' EXIT; sleep 1
/usr/bin/python3 - <<'P'
import sys
sys.path.insert(0, "/usr/share/jandaia")
from jandaia import updater
assert updater.kind() == "deb", updater.kind()
updater.REPO = "http://127.0.0.1:8931"
print(updater.update("9.9.9", "deb", root=("sudo",)))
P
[ "$(dpkg-query -W -f '${Version}' jandaia)" = 9.9.9 ]
echo "ATUALIZAÇÃO DO .DEB OK"
