# Testes e validações

Validações executadas: `ruff`, `compileall` e `pytest` com autenticação de sessão/CSRF; build TypeScript/Vite; smoke test HTTP local com login, cookies, CSRF, snapshot, simulação, classificação Qwen3, transferência humana, bloqueio de automação e finalização. Os dados fictícios foram removidos e não houve envio externo. O Nginx foi instalado, mas desabilitado após a confirmação de que a instalação padrão abriu a porta 80 sem HTTPS.

Na Etapa 6, o mesmo fluxo foi repetido através de `127.0.0.1:8080`, incluindo cliente, produto, oferta, campanha, destinatário, simulação, resposta, classificação, transferência, bloqueio e finalização. O teste visual em navegador Windows não foi automatizado neste ambiente; o procedimento manual é o túnel SSH documentado no README.

Etapa 7: `pytest` passou com 13 testes; Ruff, `compileall`, `git diff --check` e build Vite/TypeScript passaram. O benchmark executado contra o classificador local usou 50 mensagens fictícias: 43 acertos (86%), 17 revisões humanas. Não houve envio externo. A tentativa de reiniciar o serviço para validar o código novo via proxy não foi possível porque o ambiente exigiu autenticação interativa de sudo; portanto, a validação HTTP pós-alteração permanece pendente de execução administrativa autorizada.

Após a validação manual do administrador, foram registradas 20 de 20 verificações aprovadas no navegador. Essa validação confirma o fluxo de homologação sem envio externo.

Etapa 8: 18 testes automatizados passam, incluindo hash Argon2id, contexto de sessão, logout, expiração, CSRF, limitação de tentativas e autorização por perfil. A migration `0003` está aplicada e o administrador/vendedor de teste autenticaram manualmente. A Etapa 8.1 adiciona validação de troca de sessão, responsabilidade do vendedor e proteção backend; a concorrência real de dois navegadores ainda deve ser confirmada na homologação manual.

Etapa 9: `ruff check backend/app backend/scripts backend/tests`, `python -m compileall -q backend/app backend/scripts`, `pytest -q backend/tests` e `cd frontend && npm run build` passaram; resultado atual: 18 testes backend aprovados e build Vite/TypeScript aprovado. A validação de renderização, responsividade e navegação visual não foi automatizada neste ambiente e permanece como homologação manual pelo navegador. Nenhuma migration, alteração de banco, reinício de serviço ou commit foi executado nesta etapa.

Etapa 9.1: o build TypeScript/Vite passou com os componentes de fila, mensagens, detalhes e modal. Ruff, `compileall`, `pytest` (18 aprovados) e `git diff --check` também passaram. A busca, a transição automática do filtro, o modal e a rolagem são implementações frontend; a confirmação visual em desktop, tablet e celular permanece pendente de execução manual no navegador. Nenhum registro operacional foi criado ou alterado pelos testes desta etapa.

Correção pontual da Etapa 9.1: identificada a diferença entre os campos persistidos e o contrato atual de leitura de mensagens. Como `modo`/`status_envio` não são retornados pelo endpoint, a apresentação agora reconhece somente identificadores explícitos de homologação (`simulacao:`, `hml-ui-` e `hml-op-`) como `Simulação`; outros registros mantêm seu status real. O bundle foi reconstruído e a confirmação manual deve usar atualização forçada do navegador.

Correção de largura da Etapa 9.1: a área principal passou a ter largura explícita, a grade usa `minmax(0, ...)` e os contêineres com rolagem reservam gutter estável. A alternância entre filtros deve alterar apenas conteúdo e seleção, mantendo dimensões e posição da estrutura. A validação visual deve cobrir `Todas`, filtros com resultados e filtros vazios em desktop e resoluções menores.

Auditoria e correção funcional de campanhas: adicionados testes determinísticos de composição para preço de referência, preço promocional, múltiplos itens e item sem oferta. O backend passa a gerar prévia e mensagem final a partir dos snapshots; o frontend exibe essa composição antes da simulação e em `Ver resultado`. Não houve migration, envio externo ou alteração de registros existentes.

A composição é idempotente: campanhas antigas que ainda possuam apenas a abertura manual são compostas no momento da confirmação/simulação; campanhas já compostas não recebem blocos duplicados. A suíte atual passou com 20 testes.

Etapa 9.2: Ruff, compileall, Pytest (`20 passed`), build Vite/TypeScript e `git diff --check` foram executados. Foram adicionados testes de composição e a leitura de contexto foi implementada sem migration. A validação manual deve cobrir prévia, revisão obrigatória, contagens após recarregar, snapshots em `Ver resultado` e contexto no atendimento. A frase `consegue um desconto?` permanece registrada como caso de revisão da IA; não houve alteração automática do classificador.

### Testes da Etapa 9.2.1

Foram adicionados testes de contrato para snapshots históricos e para a separação entre leitura de contexto por vendedor e escrita administrativa. Também foi validado que o frontend exibe a mensagem final persistida, os valores históricos e os resultados individuais sem recalcular o catálogo.

Foi adicionado teste HTTP com FastAPI `TestClient` e sessão isolada para campanhas com e sem oferta, múltiplos destinatários, campos opcionais nulos, UUIDs, datas, `Decimal` e mensagem final persistida. O endpoint deve retornar HTTP 200, nunca a entidade SQLAlchemy crua.

Na Etapa 9.3 foram adicionados testes para interesse contextual (`Quero`, `Gostei`), negociação (`Consegue um desconto?`), prioridade de não contato e rejeição de interesse universal sem contexto.

O benchmark real foi executado posteriormente com 100 casos e está reproduzível por:

```bash
PYTHONPATH=backend .venv/bin/python backend/scripts/benchmark_qwen_classifier.py \
  --output /tmp/central_av_benchmark_qwen.json
```

O relatório distingue regras determinísticas, Qwen3 e decisão final, registra latência individual, matriz de confusão, duração e snapshot de memória. A execução de referência obteve 68,0% de acurácia final, sem falhas de transporte, mas com recall de 75,0% para `NAO_CONTATAR` e precisão de 25,0% para `INDEFINIDO`. Os números recomendam manter revisão humana para casos ambíguos e reforçar a proteção de não contato antes de qualquer ampliação de automação.

Na Etapa 9.3.1, o benchmark original final alcançou 89/100. A avaliação inédita equilibrada alcançou 62/100 após os ajustes, com `NAO_CONTATAR` em 20/20. Os relatórios estão em `/tmp/central_av_benchmark_qwen_9_3_1_final.json` e `/tmp/central_av_benchmark_qwen_9_3_1_inedita_post.json`.

 Foram adicionados testes da ferramenta de limpeza para confirmar os nove UUIDs autorizados e a confirmação forte do modo destrutivo. Não foram executados testes destrutivos no PostgreSQL operacional.

Para a limpeza total pelo painel, foram adicionados testes de confirmação literal, ambiente permitido, rate limit e contrato de integração PostgreSQL opt-in por `CENTRAL_AV_TEST_DATABASE_URL`. O conjunto PostgreSQL isolado nunca usa o banco operacional por padrão; a exclusão real e a homologação transacional ainda devem ser executadas pelo administrador em banco de teste dedicado antes de habilitar a flag.

Correção da prévia integral: a contagem de mensagens passou a considerar todas as mensagens das conversas explicitamente selecionadas, inclusive as removidas pela cascata de `mensagens.conversa_id`. Foram adicionados testes isolados para essa contagem e para rollback transacional sem perda parcial. A rotina de execução agora reutiliza a seleção de conversas do fingerprint e valida as contagens operacionais previstas antes do commit. A nova prévia operacional ainda depende da execução manual com `central_comercial_av_app`, pois o ambiente Codex não possui autenticação sudo interativa.
