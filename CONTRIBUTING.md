# Como ajudar

Issues e pull requests em português ou inglês são bem-vindos. *Issues and pull requests in English are welcome.*

## Relatar um problema

Informe a placa, a versão do driver, a distribuição, X11 ou Wayland, o jogo, a versão do Proton e os ajustes usados. Confira se não há dados pessoais nas capturas de tela.

## Onde fica cada coisa

| Arquivo | Função |
|---|---|
| `jandaia/catalog.py` | Lista de ajustes e tradução para variáveis de ambiente |
| `jandaia/runner.py` | `jandaia-run`, que abre o jogo com o perfil |
| `jandaia/runners.py` | Descobre o Proton de cada jogo e o que ele aceita |
| `jandaia/steam.py` | Biblioteca, Proton escolhido e opções de inicialização da Steam |
| `jandaia/gpu.py` | Leituras da placa (NVML) |
| `jandaia/drivers.py` | Versões do driver oferecidas pela distribuição |
| `jandaia/health.py` | Verificação da saúde do driver |
| `jandaia/tray.py` | Ícone na barra |
| `jandaia/options.py` | Preferências do app e início com o sistema |
| `jandaia/colors.py` | Cores de destaque |
| `jandaia/app.py` | Interface |
| `helper/` | Programa que roda como administrador e as permissões dele |

Para criar um ajuste, acrescente um `Setting` no catálogo e trate o valor em `build_launch()`. Indique no pull request a documentação da variável usada.

## Regras

- Um erro do Jandaia nunca pode impedir um jogo de abrir.
- O arquivo da Steam só é alterado com ela fechada e com cópia de segurança.
- Mudanças em `helper/` precisam de revisão de segurança: lista fechada de ações, argumentos conferidos e nada da pasta da pessoa.
- Não use logotipos, ícones ou imagens da NVIDIA.
- Rode os testes: `python3 -m unittest discover -s tests`
- Mudou a troca de driver? Rode `tests/driver_check.sh` em um contêiner, como explicado no começo do arquivo. Nunca rode no seu sistema.
- Mudou a consulta de drivers? Rode `tests/distro_check.sh` em um contêiner de cada distribuição.
- Mudou a interface? Rode também `python3 tests/ui_check.py`, que usa uma Steam falsa e não toca na sua.
- Mudou os arquivos instalados ou `packaging/`? Rode `packaging/preparar.sh` e `tests/package_check.sh` em contêiner.
- Mudou o ícone na barra? Rode `dbus-run-session -- python3 tests/tray_check.py`, que usa uma barra falsa.

## Fluxo

1. Escolha ou abra uma issue.
2. Crie uma branch e faça uma mudança por pull request, citando a issue.
3. O merge na `main` acontece depois que todos os testes automáticos passarem.

## Boas primeiras tarefas

- tradução da interface;
- jogos do Lutris e do Heroic;
- Steam em Flatpak;
- gravação com o gpu-screen-recorder.

## Lançar uma versão

1. Em um pull request, atualize `__version__`, o `metainfo.xml` e o `CHANGELOG.md`.
2. Depois do merge, crie a tag `vX.Y.Z` na `main`. A automação monta, testa e publica os pacotes.

### Enviar para as lojas

Os pacotes usam o código da versão publicada. Na `main`, depois do lançamento, rode `packaging/preparar.sh --publicada`. Os arquivos ficam em `dist/lojas`:

- **AUR:** `aur/PKGBUILD`. Gere o `.SRCINFO` com `makepkg --printsrcinfo > .SRCINFO` e envie os dois.
- **COPR:** `copr/`, com o `.spec` e o código.
- **PPA:** `ppa/<série>`. Rode `debuild -S` com a sua chave GPG e envie com `dput`.
- **AppImageHub:** um arquivo `data/Jandaia` com o endereço do repositório. O teste deles roda no Ubuntu LTS mais antigo com suporte e só passa quando ele for o 24.04, porque o AppImage precisa da glibc 2.39.
