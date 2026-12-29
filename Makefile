# Instala o Jandaia para os pacotes das distribuições: make install DESTDIR=... PREFIX=/usr
PREFIX ?= /usr
DEST = $(DESTDIR)$(PREFIX)
ID = io.github.viniciusy_067.Jandaia

all:
	@echo "Nada para compilar. Use make install, e make install-helper só em sistemas com apt."

install:
	install -Dm755 -t $(DEST)/bin bin/jandaia bin/jandaia-run
	install -Dm644 -t $(DEST)/share/jandaia/jandaia jandaia/*.py jandaia/style.css
	install -Dm644 -t $(DEST)/share/jandaia/jandaia/icons jandaia/icons/*.svg
	install -Dm644 -t $(DEST)/share/applications data/$(ID).desktop
	install -Dm644 -t $(DEST)/share/metainfo data/$(ID).metainfo.xml
	install -Dm644 -t $(DEST)/share/icons/hicolor/scalable/apps data/$(ID).svg

# Troca de driver: usa apt e ubuntu-drivers, por isso fica fora do Arch e do Fedora.
install-helper:
	install -Dm755 -t $(DEST)/libexec helper/jandaia-helper
	install -Dm644 -t $(DEST)/share/polkit-1/actions helper/io.github.viniciusy-067.jandaia.policy

.PHONY: all install install-helper
