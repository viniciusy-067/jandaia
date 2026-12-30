<div align="center">

<img src="data/io.github.viniciusy_067.Jandaia.svg" width="112" alt="">

# Jandaia

Painel nativo para placas NVIDIA no Linux, familiar para quem vem do Windows.

[![Testes](https://github.com/viniciusy-067/jandaia/actions/workflows/testes.yml/badge.svg?branch=main)](https://github.com/viniciusy-067/jandaia/actions/workflows/testes.yml)
[![Versão](https://img.shields.io/github/v/release/viniciusy-067/jandaia?label=vers%C3%A3o)](https://github.com/viniciusy-067/jandaia/releases/latest)
[![Licença](https://img.shields.io/github/license/viniciusy-067/jandaia?label=licen%C3%A7a)](LICENSE)

**Português** · [English](README.en.md)

![Tela inicial](docs/inicio.png)

</div>

> Projeto da comunidade, **sem vínculo com a NVIDIA**. NVIDIA, GeForce, DLSS e G-SYNC são marcas da NVIDIA Corporation.

- [Recursos](#recursos)
- [Instalar](#instalar)
- [Usar](#usar)
- [Ajustes disponíveis](#ajustes-disponíveis)
- [Compatibilidade](#compatibilidade)
- [Problemas comuns](#problemas-comuns)
- [Como funciona](#como-funciona)
- [Desenvolvimento](#desenvolvimento)

## Recursos

- **Configurações globais e por jogo**, aplicadas com um clique e sem digitar comandos.
- **Biblioteca da Steam** encontrada sozinha, em todos os discos.
- **Desempenho ao vivo:** uso, temperatura, memória, clocks e consumo.
- **Driver:** instalar, atualizar e voltar ao anterior com um clique, em sistemas baseados no Ubuntu (pacote `.deb`). No Debian, Fedora, Arch, openSUSE e derivados, mostra a versão instalada, a disponível e o caminho oficial para atualizar.
- **Saúde do driver:** mostra problemas com kernel, Secure Boot e instalação, e como corrigir.
- **Ícone na barra**, com avisos de versão nova do app e do driver, como a Steam.
- **Mesmo visual em qualquer distribuição.**

![Ajustes por jogo](docs/graficos.png)

## Instalar

### Ubuntu, Zorin OS, Linux Mint, Debian e derivados

Ubuntu 24.04, Zorin OS 18, Mint 22, Debian 13 ou mais novos. Este comando baixa e instala:

```sh
curl -fLO https://github.com/viniciusy-067/jandaia/releases/latest/download/jandaia.deb && sudo apt install ./jandaia.deb
```

### Outras distribuições (AppImage)

Precisa de um sistema de 2024 ou mais novo (glibc 2.39).

```sh
curl -fLO https://github.com/viniciusy-067/jandaia/releases/latest/download/Jandaia-x86_64.AppImage
chmod +x Jandaia-x86_64.AppImage
./Jandaia-x86_64.AppImage
```

Prefere não usar o terminal? Baixe pela [página de versões](https://github.com/viniciusy-067/jandaia/releases/latest).

O [MangoHud](https://github.com/flightlessmango/MangoHud) e o [GameMode](https://github.com/FeralInteractive/gamemode) são opcionais, mas alguns ajustes dependem deles. O app avisa quando faltarem.

### Atualizar

O app avisa quando houver versão nova e atualiza com um clique, sempre com a sua confirmação. A 0.1.0 e a 0.1.1 ainda não têm esse recurso: repita o comando de instalação uma vez.

Para saber da versão nova, o Jandaia abre a página do projeto no GitHub no máximo uma vez por dia. Nenhum dado seu é enviado, e você pode desligar em **Ajustes**.

### Desinstalar

1. No app, use **Ajustes > Remover o Jandaia de todos os jogos**, para devolver as opções originais da Steam.
2. Rode `sudo apt remove jandaia` ou apague o AppImage.

Esqueceu o primeiro passo? Os jogos continuam abrindo: a Steam usa um lançador pequeno em `~/.local/share/jandaia`, que sem o Jandaia só abre o jogo. Não apague essa pasta enquanto houver jogos ligados. Na versão 0.1.0 instalada pelo `.deb`, o primeiro passo é obrigatório.

## Usar

1. Abra **Gráficos** e escolha um jogo, ou vá em **Configurações globais** para valer em todos.
2. Mude o que quiser e clique em **Aplicar**. Na primeira vez de cada jogo, a Steam precisa ser reiniciada.
3. Abra o jogo pela Steam, como sempre. O Jandaia não precisa ficar aberto.

Ao fechar a janela, você escolhe se o app continua na barra, perto do relógio. No GNOME puro, isso precisa da extensão [AppIndicator](https://extensions.gnome.org/extension/615/appindicator-support/); sem ela, fechar encerra o app. Em **Ajustes**, dá para mudar a escolha, ligar o início com o sistema e trocar a cor de destaque do app (laranja, amarelo ou azul).

## Ajustes disponíveis

| Ajuste | Opções | Onde vale | Como é aplicado |
|---|---|---|---|
| Substituição do DLSS: versão | Mais recente | Proton | `PROTON_ENABLE_NGX_UPDATER` ou `PROTON_DLSS_UPGRADE`, conforme o Proton |
| Substituição do DLSS: modo de super resolução | DLAA, Qualidade, Equilibrado, Desempenho, Ultradesempenho | Proton | DXVK-NVAPI |
| Substituição do DLSS: predefinição do modelo | Recomendada, M, L, K, J, F, E | Proton | DXVK-NVAPI |
| Indicador do DLSS na tela | Mostrar, Ocultar | Proton e nativos | DXVK-NVAPI, `__NGX_SHOW_INDICATOR` |
| Smooth Motion | Ativado | Depende da placa | `NVPRESENT_ENABLE_SMOOTH_MOTION` |
| Taxa máxima de quadros | 30 FPS a 240 FPS | Vulkan e OpenGL | MangoHud (sem ele, o limite do DXVK e do VKD3D-Proton) |
| Sincronização vertical | Ativada, Desativada, Rápida, Adaptável | Vulkan e OpenGL | MangoHud |
| G-SYNC / taxa variável (OpenGL) | Permitir, Bloquear | OpenGL | `__GL_GSYNC_ALLOWED`, `__GL_VRR_ALLOWED` |
| Filtragem anisotrópica | 2x, 4x, 8x, 16x | Vulkan e OpenGL | MangoHud |
| Nitidez da imagem | Desativada, Leve, Média, Forte | Driver NVIDIA | `__GL_SHARPEN_ENABLE`, `__GL_SHARPEN_VALUE` |
| Processador gráfico preferencial | Processador NVIDIA de alto desempenho, Gráficos integrados | Notebooks com duas placas | PRIME |
| Otimização segmentada (OpenGL) | Ativada, Desativada | OpenGL | `__GL_THREADED_OPTIMIZATIONS` |
| Tamanho do cache de sombreador | 10 GB, 50 GB, Ilimitado | Driver NVIDIA | `__GL_SHADER_DISK_CACHE_*` |
| Modo de jogo do sistema | Ativado | Todos | GameMode |
| Estatísticas na tela | Só FPS, Completa, Desativada | Vulkan e OpenGL | MangoHud |

Todos começam em **Controlado pelo aplicativo**, que não altera nada.

### Ajustes por runner

O runner é o que abre o jogo: o Proton, o Proton-GE ou nenhum, nos jogos nativos do Linux. A página do jogo mostra qual ele usa e avisa quando um ajuste escolhido não funciona nele.

| Ajuste | Proton Experimental | Proton 11.0 | Proton-GE 11 | UMU-Proton 11 | Nativo do Linux |
|---|---|---|---|---|---|
| DLSS: versão, driver 620 | Sim | Pode não funcionar | Sim | Pode não funcionar | Não |
| DLSS: versão, driver anterior ao 620 | Sim | Sim | Sim, baixado pelo Proton-GE | Sim | Não |
| DLSS: modo e predefinição | Sim | Sim | Sim | Sim | Não |
| Indicador do DLSS | Sim | Sim | Sim | Sim | Sim |
| Limite de FPS sem o MangoHud | Sim | Sim | Sim | Sim | Não |
| Demais ajustes | Sim | Sim | Sim | Sim | Sim |

A tabela vem da leitura dos arquivos do Proton Experimental de 21/12/2026, Proton 11.0-3, GE-Proton11-20 e UMU-Proton 11.0-2e, não de testes em jogos, que estão [em validação](https://github.com/viniciusy-067/jandaia/issues/1). O Jandaia não usa essa tabela: ele olha os arquivos do Proton instalado, então serve também para outros, como o Proton-CachyOS e o Proton-EM. Se não reconhecer o runner, aplica todos os ajustes.

Fontes: [NVIDIA](https://download.nvidia.com/XFree86/Linux-x86_64/580.95.05/README/ngx.html), [Proton-GE](https://github.com/GloriousEggroll/proton-ge-custom#readme), [Proton-CachyOS](https://github.com/CachyOS/proton-cachyos#readme), [DXVK-NVAPI](https://github.com/jp7677/dxvk-nvapi#readme), [DXVK](https://github.com/doitsujin/dxvk#readme) e [VKD3D-Proton](https://github.com/HansKristian-Work/vkd3d-proton#readme).

## Compatibilidade

| Ambiente | Situação |
|---|---|
| Zorin OS 18, X11, notebook com RTX 3050, driver 580 | App e leituras da placa testados |
| Debian 13, Fedora e Arch | AppImage testado a cada mudança, sem placa NVIDIA |
| Debian 13, Fedora, Arch e openSUSE | Consulta de drivers testada a cada mudança com os repositórios reais, em contêiner |
| Ubuntu 24.04 | `.deb` testado a cada mudança, sem placa NVIDIA |
| Wayland, KDE, placas de desktop, RTX 40 e 50 | [Procuramos quem teste](https://github.com/viniciusy-067/jandaia/issues/3) |
| Jogos com os ajustes aplicados | [Em validação](https://github.com/viniciusy-067/jandaia/issues/1) |
| Steam em Flatpak | [Ainda não](https://github.com/viniciusy-067/jandaia/issues/6) |
| Lutris e Heroic | [Ainda não](https://github.com/viniciusy-067/jandaia/issues/5) |

## Problemas comuns

**A tela não abre depois de trocar o driver:**

1. Aperte `Ctrl+Alt+F3` e entre com seu usuário e sua senha.
2. Volte ao driver anterior, com a internet ligada:
   ```sh
   sudo /usr/libexec/jandaia-helper driver-restore
   ```
3. Reinicie com `sudo reboot`.

Se nem o terminal aparecer, ligue o computador segurando `Shift` ou apertando `Esc`, escolha as opções avançadas e o modo de recuperação, ative a rede, abra o terminal de root e use o mesmo comando. Isso só funciona para trocas feitas pelo Jandaia.

**O driver novo piorou um jogo:** em **Drivers**, use **Voltar ao driver**. Isso troca de série, por exemplo da 620 para a 580. Uma atualização dentro da mesma série não pode ser desfeita pelo app, porque o repositório nem sempre guarda a versão antiga.

**`Arquivo sem suporte ./jandaia.deb`:** o arquivo não está na pasta atual. Use o comando de instalação completo, que baixa e instala.

**Um jogo não abre depois de remover a versão 0.1.0 ou a pasta `~/.local/share/jandaia`:** na Steam, abra Propriedades do jogo e apague o trecho `jandaia-run` das opções de inicialização. O arquivo original fica guardado ao lado do `localconfig.vdf`, com `.jandaia-` e a data no nome.

**Meu jogo não aparece:** por enquanto, só entram jogos instalados pela Steam que não seja Flatpak.

**O consumo aparece como "Não informado":** algumas placas de notebook relatam valores impossíveis em repouso, e o Jandaia os descarta.

## Como funciona

O Jandaia coloca o `jandaia-run` antes de `%command%` nas opções de inicialização da Steam, preservando o que já estava lá e guardando uma cópia do arquivo. Quando o jogo abre, o `jandaia-run` lê `~/.config/jandaia/profiles.json`, define as variáveis do driver, do DXVK-NVAPI e do MangoHud e entrega o processo ao jogo. Os ajustes não dependem de nada em segundo plano: o ícone na barra é opcional. A senha só é pedida para instalar uma atualização do `.deb` ou para procurar e trocar drivers.

## Desenvolvimento

```sh
git clone https://github.com/viniciusy-067/jandaia
cd jandaia
./bin/jandaia          # abrir sem instalar
./build-deb.sh         # gera o .deb
./build-appimage.sh    # gera o AppImage (precisa do Docker)
```

Para abrir sem instalar, é preciso ter GTK 4, libadwaita 1.4 ou mais novo e PyGObject.

[Como ajudar](CONTRIBUTING.md) · [Mudanças](CHANGELOG.md) · [Próximas fases](https://github.com/viniciusy-067/jandaia/milestones) · [Segurança](SECURITY.md)

## Licença

[GPL-3.0-or-later](LICENSE)
