#!/bin/sh
# Testa o AppImage dentro de um contêiner: appimage_check.sh <arquivo> (o repositório é a pasta atual)
set -eu
image=$(readlink -f "$1"); repo=$PWD
. /etc/os-release
case $ID in
    debian) apt-get update -qq
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends xvfb libgl1 libegl1 \
            libgles2 fontconfig fonts-dejavu-core ca-certificates libharfbuzz0b libfribidi0 libwayland-client0 \
            libwayland-egl1 libwayland-cursor0 python3 >/dev/null 2>&1 ;;
    fedora) dnf install -y -q xorg-x11-server-Xvfb mesa-libGL mesa-libEGL mesa-libgbm fontconfig \
            dejavu-sans-fonts harfbuzz fribidi libwayland-client libwayland-egl libwayland-cursor python3 >/dev/null 2>&1 ;;
    arch) pacman -Syu --noconfirm --needed xorg-server-xvfb mesa libglvnd fontconfig ttf-dejavu \
            harfbuzz fribidi wayland python >/dev/null 2>&1 ;;
esac
cd "$(mktemp -d)"
"$image" --appimage-extract >/dev/null
Xvfb :9 -screen 0 1280x800x24 >/dev/null 2>&1 &
sleep 1
export DISPLAY=:9 GSK_RENDERER=cairo HOME="$PWD/casa"
mkdir -p "$HOME"

echo "== abre e continua aberto"
code=0; timeout 6 squashfs-root/AppRun || code=$?
[ $code = 124 ] || { echo "o app fechou sozinho (saída $code)"; exit 1; }

echo "== consulta segura à página de versões"
app=squashfs-root/usr/app
cp $app/packaging/appimage_main.py principal.py
sed -i '/^if __name__/,$d' $app/packaging/appimage_main.py
cat >> $app/packaging/appimage_main.py <<'P'
from jandaia import updater
print("última versão publicada:", updater.latest())
P
squashfs-root/AppRun
cp principal.py $app/packaging/appimage_main.py

echo "== uso completo"
app=squashfs-root/usr/app
cp -r "$repo/tests" $app/
main=$app/packaging/appimage_main.py
sed -i '/^if __name__/,$d' $main
cat >> $main <<'P'
assert not [k for k, v in os.environ.items() if "squashfs-root" in v and k != "PWD"], "ambiente vazou"
P
cat "$repo/tests/ui_check.py" >> $main
UI_CHECK_HOME="$HOME" APPIMAGE="$image" timeout 60 squashfs-root/AppRun

echo "== lançador fixo funciona sem o AppImage"
rm -rf squashfs-root
"$HOME/.local/share/jandaia/bin/jandaia-run" echo "lançador ok"
rm -rf "$HOME/.local/share/jandaia/app"
"$HOME/.local/share/jandaia/bin/jandaia-run" echo "abre mesmo sem o Jandaia"
