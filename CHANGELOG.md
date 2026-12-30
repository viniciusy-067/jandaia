# Mudanças

Segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o [versionamento semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

## [0.6.0] - 2026-12-29

**Os ajustes por Proton ainda não foram testados em jogos.** O que cada Proton aceita veio da leitura dos arquivos e da documentação dele. Conte como foi no seu jogo, dando certo ou errado: https://github.com/viniciusy-067/jandaia/issues/1

### Adicionado

- Página Drivers no Debian, Fedora, Arch, openSUSE e derivados: mostra a versão instalada e a disponível, avisa de atualização e indica o comando do sistema e o guia oficial. A instalação pelo app continua só nos sistemas baseados no Ubuntu.
- Escolha da cor de destaque em Ajustes: laranja, amarelo ou azul.
- A página do jogo mostra com qual Proton ele abre, ou se é nativo do Linux, e avisa quando um ajuste não funciona nele.
- Os ajustes de DLSS se adaptam ao Proton de cada jogo, incluindo Proton-GE, Proton-CachyOS e outros.
- Imagens, descrição completa e novidades de cada versão nas lojas de aplicativos, também dentro do AppImage.

### Mudado

- O verde deu lugar às cores próprias do Jandaia, com o laranja do bico da ave como padrão. A organização das telas é a mesma.

### Corrigido

- O limite de FPS sem o MangoHud não funcionava: o DXVK atual não lê mais a variável usada.
- "Substituição do DLSS: versão" agora também pede ao jogo que use a versão baixada, e não a que veio com ele.

## [0.5.0] - 2026-12-29

**A troca de driver é nova.** Ela foi testada com os drivers 580 e 620 em contêiner, mas ainda não em um computador real. Antes de usar, salve seus trabalhos e veja no README como voltar ao driver anterior pelo terminal. Conte como foi, dando certo ou errado: https://github.com/viniciusy-067/jandaia/issues

### Adicionado

- Instalar e atualizar o driver pela página Drivers, com progresso, em sistemas baseados no Ubuntu (pacote `.deb`). Tudo é conferido e baixado antes, e a troca é recusada se fosse remover outros programas.
- Voltar ao driver anterior com um clique, ou pelo terminal se a tela não abrir.

## [0.4.0] - 2026-12-29

### Adicionado

- Ícone na barra, perto do relógio: ao fechar a janela, o Jandaia pode continuar em segundo plano. Ele pergunta na primeira vez, e dá para mudar em Ajustes.
- Menu do ícone com Abrir, Drivers, Desempenho e Sair, e um ponto vermelho quando houver versão nova do Jandaia ou do driver.
- Opção para iniciar com o sistema, direto na barra (desligada por padrão).
- Saúde do driver, na página Drivers: confere se o driver está em uso e pronto para o próximo kernel, o Secure Boot, instalações misturadas ou interrompidas e o espaço em disco, com a correção sugerida.

## [0.3.0] - 2026-12-29

### Adicionado

- Lista das versões do driver para a sua placa, com a instalada e a recomendada, em sistemas baseados no Ubuntu.
- Botão para procurar atualizações do driver, com a senha pedida pela janela do sistema (pacote `.deb`).

### Corrigido

- A tela de Drivers não diz mais que está tudo em dia quando o sistema recomenda uma versão mais nova.

## [0.2.0] - 2026-12-29

### Adicionado

- Aviso de versão nova dentro do app, com as novidades e atualização em um clique. Dá para desligar em Ajustes.

## [0.1.1] - 2026-12-29

### Corrigido

- Desinstalar o Jandaia não impede mais os jogos de abrir. Quem usou a versão 0.1.0 recebe um aviso para atualizar a ligação dos jogos.

## [0.1.0] - 2026-12-29

### Adicionado

- Ajustes globais e por jogo: DLSS, limite de FPS, sincronização vertical, imagem, desempenho e estatísticas na tela.
- Biblioteca da Steam, com ligação automática dos jogos e cópia de segurança do arquivo da Steam.
- Monitoramento da placa e informações do sistema.
- Versão do driver instalada e aviso de atualização em sistemas com `apt`.
- Pacotes `.deb` e AppImage.
