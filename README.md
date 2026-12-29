# Jandaia

Painel nativo para placas NVIDIA no Linux, com uma organização familiar para quem acabou de sair do Windows.

*[English below](#english)*

![Tela de ajustes por jogo](docs/graficos.png)

> Projeto da comunidade, **sem vínculo com a NVIDIA**. NVIDIA, GeForce, DLSS e G-SYNC são marcas da NVIDIA Corporation.

## O que faz

- **Ajustes globais e por jogo:** DLSS, limite de FPS, sincronização vertical, filtragem anisotrópica, nitidez, placa preferencial, cache de sombreador, modo de jogo e estatísticas na tela.
- **Biblioteca da Steam** detectada sozinha, em todos os discos.
- **Desempenho:** uso, temperatura, memória, clocks e consumo.
- **Drivers:** versão instalada e aviso de atualização (sistemas com `apt`).

Escolha, clique em **Aplicar** e abra o jogo pela Steam.

## Situação

Versão inicial (0.1.0), testada em um notebook com RTX 3050, driver 580, Zorin OS 18 e X11. As opções de DLSS e Smooth Motion seguem a documentação, mas ainda precisam de testes em jogos. Procuramos quem teste em Wayland, em placas de desktop, nas séries RTX 40 e 50 e em outras distribuições.

Limitações conhecidas:

- só jogos da Steam, por enquanto;
- interface só em português;
- a Steam em Flatpak ainda não é compatível, e os jogos dela não aparecem;
- alguns ajustes valem só para OpenGL ou só para jogos via Proton, como indicado na tela.

## Instalar

Ubuntu 24.04, Zorin OS 18, Debian 13 e derivados:

```sh
git clone https://github.com/viniciusy-067/jandaia
cd jandaia
./build-deb.sh
sudo apt install ./dist/jandaia_*_all.deb
```

Para testar sem instalar: `./bin/jandaia`. É preciso ter GTK 4, libadwaita 1.4 ou mais novo e PyGObject. O MangoHud e o GameMode são opcionais.

**Antes de desinstalar**, use *Sistema > Remover o Jandaia de todos os jogos*. Sem isso, a Steam continuará chamando um programa que não existe mais.

## Como funciona

O Jandaia coloca o `jandaia-run` antes de `%command%` nas opções de inicialização da Steam, preservando o que já estava lá e guardando uma cópia do arquivo. Quando o jogo abre, o `jandaia-run` lê `~/.config/jandaia/profiles.json`, define as variáveis do driver, do DXVK-NVAPI e do MangoHud e entrega o processo ao jogo. Nada fica rodando em segundo plano, e o app não pede senha de administrador.

Veja [CONTRIBUTING.md](CONTRIBUTING.md) para ajudar.

## English

Jandaia is a native Linux panel for NVIDIA cards, laid out to feel familiar to people coming from Windows: global and per-game settings (DLSS overrides, FPS limit, V-Sync, sharpening, preferred GPU and more), Steam library detection, and live monitoring. It is an early release, tested on a single RTX 3050 laptop on X11, and the interface is in Portuguese for now. Translations and testers are very welcome. Not affiliated with NVIDIA.

## Licença

[GPL-3.0-or-later](LICENSE)
