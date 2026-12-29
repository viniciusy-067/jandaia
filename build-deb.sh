#!/bin/sh
# Gera dist/jandaia_<versão>_all.deb
set -eu
cd "$(dirname "$0")"
id=io.github.viniciusy_067.Jandaia
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' jandaia/__init__.py)
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
chmod 755 "$root"
install -Dm755 -t "$root/usr/bin" bin/jandaia bin/jandaia-run
install -Dm755 -t "$root/usr/libexec" helper/jandaia-helper
install -Dm644 -t "$root/usr/share/polkit-1/actions" helper/*.policy
install -Dm644 -t "$root/usr/share/jandaia/jandaia" jandaia/*.py jandaia/style.css
install -Dm644 -t "$root/usr/share/jandaia/jandaia/icons" jandaia/icons/*.svg
install -Dm644 -t "$root/usr/share/applications" "data/$id.desktop"
install -Dm644 -t "$root/usr/share/metainfo" "data/$id.metainfo.xml"
install -Dm644 -t "$root/usr/share/icons/hicolor/scalable/apps" "data/$id.svg"
install -Dm644 LICENSE "$root/usr/share/doc/jandaia/copyright"
mkdir -p "$root/DEBIAN" dist
cat > "$root/DEBIAN/control" <<EOF
Package: jandaia
Version: $version
Architecture: all
Maintainer: viniciusy-067 <157183731+viniciusy-067@users.noreply.github.com>
Depends: python3 (>= 3.10), python3-gi, python3-gi-cairo, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.4), librsvg2-common
Recommends: mangohud, gamemode, pkexec
Section: utils
Priority: optional
Homepage: https://github.com/viniciusy-067/jandaia
Description: Painel para placas NVIDIA no Linux
 Ajustes por jogo e monitoramento, com organizacao familiar
 para quem vem do Windows. Sem vinculo com a NVIDIA.
EOF
install -m755 packaging/prerm "$root/DEBIAN/prerm"
dpkg-deb --root-owner-group --build "$root" "dist/jandaia_${version}_all.deb"
