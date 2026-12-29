# Segurança

Só a versão mais recente recebe correções.

Encontrou uma falha? **Não abra uma issue pública.** Use [Report a vulnerability](https://github.com/viniciusy-067/jandaia/security/advisories/new), em português ou inglês, e descreva como reproduzir.

O Jandaia não envia dados e só altera as opções de inicialização da Steam, com cópia de segurança. A senha de administrador é pedida pela janela do próprio sistema, para instalar uma atualização do `.deb` que você confirmou ou para as ações listadas abaixo. O arquivo é conferido com o `SHA256SUMS` da versão, o que detecta download corrompido, mas não uma invasão da conta do projeto. Qualquer comportamento fora disso é uma falha.

## Ações de administrador

O aplicativo nunca roda como administrador. Só o `/usr/libexec/jandaia-helper` roda, chamado pelo `pkexec`:

- aceita apenas ações de uma lista fechada e confere os argumentos por conta própria;
- não carrega código nem arquivos da pasta da pessoa;
- cada ação tem sua mensagem na janela de senha e fica registrada no sistema.

| Ação | O que faz |
|---|---|
| `driver-refresh` | Atualiza a lista de pacotes. Não instala nada |

No AppImage essas ações não existem, porque o programa que roda como administrador precisa pertencer ao sistema.
