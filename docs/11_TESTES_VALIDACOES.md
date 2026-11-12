# Testes e validações

Validações executadas: `ruff`, `compileall` e `pytest` com autenticação de sessão/CSRF; build TypeScript/Vite; smoke test HTTP local com login, cookies, CSRF, snapshot, simulação, classificação Qwen3, transferência humana, bloqueio de automação e finalização. Os dados fictícios foram removidos e não houve envio externo. O Nginx foi instalado, mas desabilitado após a confirmação de que a instalação padrão abriu a porta 80 sem HTTPS.

Na Etapa 6, o mesmo fluxo foi repetido através de `127.0.0.1:8080`, incluindo cliente, produto, oferta, campanha, destinatário, simulação, resposta, classificação, transferência, bloqueio e finalização. O teste visual em navegador Windows não foi automatizado neste ambiente; o procedimento manual é o túnel SSH documentado no README.

Etapa 7: `pytest` passou com 13 testes; Ruff, `compileall`, `git diff --check` e build Vite/TypeScript passaram. O benchmark executado contra o classificador local usou 50 mensagens fictícias: 43 acertos (86%), 17 revisões humanas. Não houve envio externo. A tentativa de reiniciar o serviço para validar o código novo via proxy não foi possível porque o ambiente exigiu autenticação interativa de sudo; portanto, a validação HTTP pós-alteração permanece pendente de execução administrativa autorizada.

Após a validação manual do administrador, foram registradas 20 de 20 verificações aprovadas no navegador. Essa validação confirma o fluxo de homologação sem envio externo.

