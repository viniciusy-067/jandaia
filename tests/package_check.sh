#!/bin/sh
# Monta, instala e usa o pacote da distribuição. Muda o sistema: use só em contêiner.
#   packaging/preparar.sh
#   docker run --rm -v "$PWD:/src:ro" archlinux sh /src/tests/package_check.sh
set -eu
[ -f /.dockerenv ] || { echo "rode dentro de um contêiner"; exit 1; }
. /etc/os-release
lojas=/src/dist/lojas; helper=nao
quiet() { "$@" > /tmp/log 2>&1 || { tail -n 40 /tmp/log; exit 1; }; }
echo "== monta e instala"
case $ID in
    arch)
        quiet pacman -Syu --noconfirm --needed base-devel namcap xorg-server-xvfb ttf-dejavu desktop-file-utils
        useradd -m montador; cp "$lojas"/aur/PKGBUILD "$lojas"/jandaia-*.tar.gz /home/montador/; chown -R montador /home/montador
        cd /home/montador
        su montador -c 'makepkg --printsrcinfo > .SRCINFO'; quiet su montador -c 'makepkg -d --noconfirm'
        namcap PKGBUILD jandaia-*.pkg.tar.zst | tee /tmp/lint | grep -v ' W: ' || true
        quiet pacman -U --noconfirm jandaia-*.pkg.tar.zst ;;
    fedora)
        quiet dnf install -y rpm-build rpmlint make desktop-file-utils libappstream-glib xorg-x11-server-Xvfb dejavu-sans-fonts
        quiet rpmbuild -ba --define "_sourcedir $lojas/copr" --define '_topdir /tmp/rpm' "$lojas/copr/jandaia.spec"
        rpmlint /tmp/rpm/RPMS/noarch/*.rpm /tmp/rpm/SRPMS/*.rpm | tee /tmp/lint || true
        quiet dnf install -y --setopt=install_weak_deps=False /tmp/rpm/RPMS/noarch/*.rpm ;;
    ubuntu)
        export DEBIAN_FRONTEND=noninteractive
        quiet apt-get update
        quiet apt-get install -y --no-install-recommends build-essential debhelper lintian xvfb fonts-dejavu-core desktop-file-utils
        cp -r "$lojas/ppa" /tmp/ppa; cd "/tmp/ppa/$VERSION_CODENAME"
        quiet dpkg-buildpackage -us -uc; cd ..
        lintian --allow-root --fail-on error ./*.changes
        quiet apt-get install -y --no-install-recommends ./jandaia_*_all.deb
        helper=sim ;;
    *) echo "sem teste para $ID"; exit 1 ;;
esac

if grep -qs ' E: ' /tmp/lint; then echo "o verificador da distribuição achou erros"; exit 1; fi

echo "== arquivos instalados"
desktop-file-validate /usr/share/applications/io.github.viniciusy_067.Jandaia.desktop
[ "$(jandaia-run echo abriu)" = abriu ]
if [ $helper = sim ]; then [ "$(stat -c '%U:%G %a' /usr/libexec/jandaia-helper)" = "root:root 755" ]
else [ ! -e /usr/libexec/jandaia-helper ]; fi

echo "== interface do pacote instalado"
mkdir -p /tmp/uso/casa; cp -r /src/tests /tmp/uso/; ln -s /usr/share/jandaia/jandaia /tmp/uso/jandaia
Xvfb :9 -screen 0 1280x800x24 >/dev/null 2>&1 &
sleep 1
export DISPLAY=:9 GSK_RENDERER=cairo HOME=/tmp/uso/casa PYTHONDONTWRITEBYTECODE=1
/usr/bin/python3 -c 'import gi; gi.require_version("GdkPixbuf", "2.0"); from gi.repository import GdkPixbuf
assert GdkPixbuf.Pixbuf.new_from_file("/usr/share/jandaia/jandaia/icons/jandaia.svg").get_width() > 0'
code=0; timeout 6 jandaia >/tmp/app.log 2>&1 || code=$?
[ $code = 124 ] || { cat /tmp/app.log; echo "o app fechou sozinho (saída $code)"; exit 1; }
UI_CHECK_HOME=$HOME timeout 60 /usr/bin/python3 /tmp/uso/tests/ui_check.py
