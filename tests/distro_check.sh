#!/bin/sh
# Consulta os drivers nos repositórios reais e, no Fedora, no Arch e no openSUSE, também com um
# driver antigo registrado como instalado. Muda o sistema: use só dentro de um contêiner.
#   docker run --rm -v "$PWD:/src:ro" archlinux sh /src/tests/distro_check.sh
set -eu
[ -f /.dockerenv ] || { echo "rode dentro de um contêiner"; exit 1; }
export PYTHONDONTWRITEBYTECODE=1
. /etc/os-release
fake_rpm() { # nome versão
    mkdir -p /tmp/r
    printf 'Name: %s\nVersion: %s\nRelease: 1\nSummary: t\nLicense: t\n%%description\nt\n%%files\n' "$1" "$2" > /tmp/r/t.spec
    rpmbuild -bb --quiet --define '_topdir /tmp/r' /tmp/r/t.spec
    rpm -i --nodeps --nosignature /tmp/r/RPMS/*/*.rpm
}
check() { python3 /src/tests/distro_check.py "$@"; }
case "$ID" in
    debian)
        sed -i 's/^Components: main$/Components: main contrib non-free/' /etc/apt/sources.list.d/debian.sources
        apt-get update -qq
        apt-get install -y -qq --no-install-recommends python3 >/dev/null 2>&1
        check debian ;;
    fedora)
        v=$(rpm -E %fedora)
        dnf -q -y install python3 rpm-build \
            "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$v.noarch.rpm" \
            "https://mirrors.rpmfusion.org/nonfree/fedora/rpmfusion-nonfree-release-$v.noarch.rpm" >/dev/null 2>&1
        dnf -q makecache
        check fedora
        fake_rpm akmod-nvidia 570.1
        check fedora 570.1 ;;
    arch)
        pacman -Sy --noconfirm --needed python >/dev/null 2>&1
        check arch
        d=/var/lib/pacman/local/nvidia-utils-570.1-1; mkdir "$d"
        printf '%%NAME%%\nnvidia-utils\n\n%%VERSION%%\n570.1-1\n\n' > "$d/desc"; printf '%%FILES%%\n' > "$d/files"
        check arch 570.1 ;;
    opensuse*)
        zypper -q -n refresh >/dev/null 2>&1
        zypper -q -n install --no-recommends python3 rpm-build >/dev/null 2>&1
        check suse
        fake_rpm nvidia-open-driver-G07-signed-kmp-default 570.1_k6.12.0_1
        check suse 570.1 ;;
    *) echo "sem teste para $ID"; exit 1 ;;
esac
