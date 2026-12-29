#!/bin/sh
# Prepara em dist/lojas os arquivos para o AUR, o COPR e o PPA.
#   packaging/preparar.sh              usa o código desta pasta (para testar)
#   packaging/preparar.sh --publicada  baixa o código da versão publicada (para enviar)
# SERIES escolhe as versões do Ubuntu do PPA (padrão: noble).
set -eu
cd "$(dirname "$0")/.."
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' jandaia/__init__.py)
out=$PWD/dist/lojas; tar=jandaia-$version.tar.gz
rm -rf "$out"; mkdir -p "$out/aur" "$out/copr" "$out/ppa"
if [ "${1:-}" = --publicada ]; then
    curl -fsSLo "$out/$tar" "https://github.com/viniciusy-067/jandaia/archive/refs/tags/v$version.tar.gz"
    tar -tzf "$out/$tar" "jandaia-$version/Makefile" >/dev/null
else
    git ls-files -z --cached --others --exclude-standard |
        tar --null -T - --transform "s|^|jandaia-$version/|" --owner=0 --group=0 -czf "$out/$tar"
fi
sum=$(sha256sum "$out/$tar" | cut -d' ' -f1)
fill() { # arquivo série
    sed "s/@VERSAO@/$version/g;s/@SHA256@/$sum/g;s/@SERIE@/$2/g;s/@DATA_RPM@/$(LC_ALL=C date '+%a %b %d %Y')/g;s/@DATA_DEB@/$(date -R)/g" "$1"
}
fill packaging/arch/PKGBUILD - > "$out/aur/PKGBUILD"
fill packaging/fedora/jandaia.spec - > "$out/copr/jandaia.spec"
cp "$out/$tar" "$out/copr/"
cp "$out/$tar" "$out/ppa/jandaia_$version.orig.tar.gz"
for serie in ${SERIES:-noble}; do
    dir=$out/ppa/$serie; mkdir "$dir"
    tar -xzf "$out/$tar" -C "$dir" --strip-components=1
    cp -r packaging/debian "$dir/debian"
    fill packaging/debian/changelog "$serie" > "$dir/debian/changelog"
    { cat packaging/prerm; printf '\n#DEBHELPER#\n'; } > "$dir/debian/prerm"
done
echo "Pronto: $out"
