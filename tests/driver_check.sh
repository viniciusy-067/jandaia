#!/bin/sh
# Instala, atualiza, recusa e desfaz drivers de mentira com o jandaia-helper e o apt de verdade.
# Troca pacotes do sistema: use só dentro de um contêiner.
#   docker run --rm --init -v "$PWD:/src:ro" ubuntu:24.04 sh /src/tests/driver_check.sh
set -eu
[ -f /.dockerenv ] || { echo "rode dentro de um contêiner"; exit 1; }
if ! command -v python3 >/dev/null; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends python3 >/dev/null 2>&1
fi
helper=/usr/libexec/jandaia-helper
install -Dm755 /src/helper/jandaia-helper $helper
mkdir -p /repo /tmp/p

pack() { # nome versão campos-extras [script postinst]
    rm -rf /tmp/p; mkdir -p /tmp/p/DEBIAN
    printf 'Package: %s\nVersion: %s\nArchitecture: amd64\nMaintainer: teste <t@example.com>\nDescription: teste\n%s' \
        "$1" "$2" "$3" > /tmp/p/DEBIAN/control
    [ -z "${4:-}" ] || { printf '#!/bin/sh\n%s\n' "$4" > /tmp/p/DEBIAN/postinst; chmod 755 /tmp/p/DEBIAN/postinst; }
    dpkg-deb -b /tmp/p "/repo/$1_$2.deb" >/dev/null
}
driver() { # ramo versão [postinst]
    pack "libnvidia-gl-$1" "$2" "Provides: gl-nv
Conflicts: gl-nv
"
    pack "nvidia-driver-$1-open" "$2" "Depends: libnvidia-gl-$1 (= $2)
" "${3:-}"
    pack "linux-modules-nvidia-$1-open-generic" "$2" "Depends: libnvidia-gl-$1 (>= $2)
"
}
index() {
    (cd /repo; for f in *.deb; do
        dpkg-deb -f "$f"
        echo "Filename: ./$f"; echo "Size: $(stat -c %s "$f")"; echo "SHA256: $(sha256sum "$f" | cut -d' ' -f1)"; echo
    done > Packages)
    apt-get update -qq
}
has() { dpkg-query -W -f '${db:Status-Abbrev} ${Version}' "$1" 2>/dev/null | grep -q "^ii  *$2"; }
hasnt() { ! has "$@"; }
try() { # código esperado, texto esperado, ação...
    want=$1 text=$2; shift 2
    code=0; out=$($helper "$@" 2>&1) || code=$?
    if [ $code != "$want" ] || ! echo "$out" | grep -q "$text"; then
        echo "FALHOU: $* saiu $code, esperado $want com '$text'"; echo "$out"; tail -30 /var/log/jandaia-driver.log; exit 1
    fi
    echo "ok: $* -> $code $text"
}

driver 580 580.1; driver 620 620.1; driver 630 630.1 'exit 1'
rm -f /etc/apt/sources.list.d/* /etc/apt/sources.list
echo "deb [trusted=yes] file:/repo ./" > /etc/apt/sources.list
index
cat > /usr/bin/ubuntu-drivers <<'P'
#!/bin/sh
for n in 580 620 630; do
    echo "nvidia-driver-$n-open, (kernel modules provided by linux-modules-nvidia-$n-open-generic)"
done
echo "nvidia-driver-640-open, (kernel modules provided by outra-coisa)"
P
chmod 755 /usr/bin/ubuntu-drivers

echo "== pedidos inválidos"
try 2 inv driver-install
try 2 "" driver-install "nvidia-driver-620-open;id"
try 2 "" driver-install "-o=x"
try 2 "" driver-install bash
try 5 indisponivel driver-install nvidia-driver-470
try 5 indisponivel driver-install nvidia-driver-640-open
try 5 historico driver-restore

echo "== primeira instalação, troca e volta"
try 0 "instalando 100" driver-install nvidia-driver-580-open
has nvidia-driver-580-open 580.1; has linux-modules-nvidia-580-open-generic 580.1
try 5 nada driver-install nvidia-driver-580-open
try 0 instalando driver-install nvidia-driver-620-open
has nvidia-driver-620-open 620.1; hasnt nvidia-driver-580-open 580
try 0 instalando driver-restore
has nvidia-driver-580-open 580.1; has linux-modules-nvidia-580-open-generic 580.1; hasnt libnvidia-gl-620 620

echo "== atualização da mesma série"
driver 580 580.2; index
try 0 instalando driver-install nvidia-driver-580-open
has nvidia-driver-580-open 580.2; has libnvidia-gl-580 580.2

echo "== recusa remover outro programa"
pack programa-importante 1 "Depends: nvidia-driver-580-open
"; index
apt-get install -y -qq programa-importante >/dev/null 2>&1
try 5 "remocao programa-importante" driver-install nvidia-driver-620-open
has programa-importante 1; has nvidia-driver-580-open 580.2
apt-get remove -y -qq programa-importante >/dev/null 2>&1

echo "== download com defeito não altera nada"
apt-get clean; mv /repo/nvidia-driver-620-open_620.1.deb /tmp/guardado.deb
try 5 download driver-install nvidia-driver-620-open
has nvidia-driver-580-open 580.2
mv /tmp/guardado.deb /repo/nvidia-driver-620-open_620.1.deb

echo "== instalação que quebra no meio, e a recuperação"
try 6 instalando driver-install nvidia-driver-630-open
try 5 interrompida driver-install nvidia-driver-620-open
try 0 instalando driver-restore
has nvidia-driver-580-open 580.2; [ -z "$(dpkg --audit)" ]

echo "== o app fecha no meio e a instalação termina"
pack nvidia-driver-620-open 620.1 "Depends: libnvidia-gl-620 (= 620.1)
" 'sleep 4'; index; apt-get clean
($helper driver-install nvidia-driver-620-open & echo $! > /tmp/pid; sleep 2; kill -TERM "$(cat /tmp/pid)"; kill -HUP "$(cat /tmp/pid)") | head -1
sleep 5
has nvidia-driver-620-open 620.1; [ -z "$(dpkg --audit)" ]

python3 -c 'import json; e = json.load(open("/var/lib/jandaia/driver-history.json")); assert e[0]["package"] == "nvidia-driver-580-open", e; print(len(e), "no histórico")'
[ "$(stat -c '%U %a' /var/lib/jandaia/driver-history.json)" = "root 644" ]
echo "TROCA DE DRIVER OK"
