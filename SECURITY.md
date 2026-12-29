# Segurança

Só a versão mais recente recebe correções.

Encontrou uma falha? **Não abra uma issue pública.** Use [Report a vulnerability](https://github.com/viniciusy-067/jandaia/security/advisories/new), em português ou inglês, e descreva como reproduzir.

O Jandaia não envia dados e só altera as opções de inicialização da Steam, com cópia de segurança. A senha de administrador só é pedida, pela janela do próprio sistema, para instalar uma atualização do `.deb` que você confirmou. O arquivo é conferido com o `SHA256SUMS` da versão, o que detecta download corrompido, mas não uma invasão da conta do projeto. Qualquer comportamento fora disso é uma falha.
