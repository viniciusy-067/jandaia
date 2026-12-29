"""Confere a consulta de drivers com os repositórios reais. Uso, em um contêiner:
docker run --rm -v "$PWD:/src:ro" fedora sh /src/tests/distro_check.sh
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jandaia import drivers as D  # noqa: E402

os.environ["HOME"] = "/tmp"
if os.geteuid() == 0:
    os.setgroups([])
    os.setgid(1000)
    os.setuid(1000)  # o app nunca consulta como administrador
found = D.available()
for d in found:
    print(d.package, "disponível:", d.version, "instalado:", d.installed, "|", d.title, "|", d.kind)
print(D.family(), "|", D.summary(found), "|", D.guide(found))
assert D.family() == sys.argv[1], D.family()
assert found and all(d.branch >= 390 for d in found), found
if len(sys.argv) > 2:
    old = next(d for d in found if d.installed)
    assert old.installed == sys.argv[2] and old.update and D.guide(found).command, old
else:
    assert not any(d.installed for d in found) and not D.guide(found).command
