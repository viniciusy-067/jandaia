#!/bin/sh
# Gera dist/Jandaia-x86_64.AppImage dentro de um Ubuntu 24.04 limpo (precisa do Docker).
set -eu
cd "$(dirname "$0")"
mkdir -p dist
if [ "${1:-}" != "--dentro" ]; then
    exec docker run --rm -v "$PWD:/src:ro" -v "$PWD/dist:/out" -e OWNER="$(id -u):$(id -g)" \
        ubuntu:24.04 sh /src/build-appimage.sh --dentro
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends python3 python3-gi python3-gi-cairo gir1.2-gtk-4.0 \
    gir1.2-adw-1 librsvg2-common libgdk-pixbuf2.0-bin libglib2.0-bin libglib2.0-dev-bin \
    adwaita-icon-theme hicolor-icon-theme shared-mime-info curl ca-certificates file desktop-file-utils >/dev/null
A=/tmp/AppDir; L=/usr/lib/x86_64-linux-gnu; id=io.github.viniciusy_067.Jandaia
mkdir -p $A/usr/bin $A/usr/lib/loaders $A/usr/lib/girepository-1.0 $A/usr/lib/gio-modules \
    $A/usr/app $A/usr/share/icons/Adwaita $A/usr/share/icons/hicolor $A/usr/share/glib-2.0/schemas

cp /usr/bin/python3.12 $A/usr/bin/python3
cp -a /usr/lib/python3.12 $A/usr/lib/
rm -rf $A/usr/lib/python3.12/test $A/usr/lib/python3.12/sitecustomize.py
mkdir -p $A/usr/lib/python3/dist-packages
cp -a /usr/lib/python3/dist-packages/gi /usr/lib/python3/dist-packages/cairo $A/usr/lib/python3/dist-packages/
cp $L/girepository-1.0/*.typelib $A/usr/lib/girepository-1.0/
cp $L/gdk-pixbuf-2.0/2.10.0/loaders/libpixbufloader-svg.so $A/usr/lib/loaders/
$L/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders $L/gdk-pixbuf-2.0/2.10.0/loaders/libpixbufloader-svg.so |
    sed "s|$L/gdk-pixbuf-2.0/2.10.0/loaders|@HERE@/usr/lib/loaders|" > $A/usr/lib/loaders.cache.in
cp /usr/share/glib-2.0/schemas/*.xml $A/usr/share/glib-2.0/schemas/
glib-compile-schemas $A/usr/share/glib-2.0/schemas
cp -a /usr/share/icons/Adwaita/index.theme /usr/share/icons/Adwaita/symbolic $A/usr/share/icons/Adwaita/
cp /usr/share/icons/hicolor/index.theme $A/usr/share/icons/hicolor/
# Sem a base de tipos MIME, os ícones SVG não são reconhecidos em sistemas mínimos.
cp -a /usr/share/mime $A/usr/share/

# Bibliotecas que devem vir do sistema (driver de vídeo, glibc, Wayland...).
curl -fsSL https://raw.githubusercontent.com/AppImage/pkg2appimage/master/excludelist |
    sed 's/#.*//;s/ *$//;/^$/d;/^libcom_err/d;/^libgpg-error/d' > /tmp/exclude
printf 'libwayland-client.so.0\nlibwayland-cursor.so.0\nlibwayland-egl.so.1\n' >> /tmp/exclude
{ find $A -name '*.so' -o -name python3 -type f; echo $L/libgtk-4.so.1; echo $L/libadwaita-1.so.0; } |
    xargs ldd 2>/dev/null | awk '$2=="=>" && $3 ~ /^\// {print $3}' | sort -u > /tmp/libs
printf '%s\n' $L/libgtk-4.so.1 $L/libadwaita-1.so.0 $L/libgirepository-1.0.so.1 >> /tmp/libs
sort -u /tmp/libs | while read -r lib; do
    grep -qxF "$(basename "$lib")" /tmp/exclude || cp -L "$lib" $A/usr/lib/
done

# Licenças do que vai junto.
for lib in $A/usr/lib/*.so*; do
    dpkg -S "*/$(basename "$lib")" 2>/dev/null | cut -d: -f1
done | sort -u | while read -r pkg; do
    [ -f "/usr/share/doc/$pkg/copyright" ] && install -Dm644 "/usr/share/doc/$pkg/copyright" "$A/usr/share/doc/$pkg/copyright"
done || true

cp -r /src/jandaia /src/bin /src/packaging /src/LICENSE $A/usr/app/
find $A/usr/app -name __pycache__ -prune -exec rm -rf {} +
install -m755 /src/packaging/AppRun $A/AppRun
cp /src/data/$id.desktop /src/data/$id.svg $A/
ln -s $id.svg $A/.DirIcon
install -Dm644 -t $A/usr/share/icons/hicolor/scalable/apps /src/data/$id.svg
install -Dm644 -t $A/usr/share/applications /src/data/$id.desktop
install -Dm644 /src/data/$id.metainfo.xml $A/usr/share/metainfo/$id.appdata.xml

cd /tmp
curl -fsSLo appimagetool https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
chmod +x appimagetool
ARCH=x86_64 ./appimagetool --appimage-extract-and-run --no-appstream $A /out/Jandaia-x86_64.AppImage
chown "$OWNER" /out/Jandaia-x86_64.AppImage
