# Banco de dados

O schema `central_av` contém as tabelas nucleares e as tabelas comerciais de homologação: `usuarios`, `clientes`, `conversas`, `mensagens`, `atendimentos`, `campanhas`, `campanha_destinatarios`, `classificacoes_ia`, `historico_eventos`, `consentimentos_contato`, `produtos`, `ofertas` e `campanha_itens`. `campanha_itens` preserva preços e texto no momento da inclusão na campanha.

A integração Força de Vendas acrescenta `produto_estoques` (custo e saldo por filial, acessível na API somente para administradores) e `integracao_sincronizacoes` (auditoria preservada). Produtos importados guardam `vencimento`; `preco_referencia` pode ficar nulo até o administrador cadastrar o preço de venda local. Campanhas rejeitam produtos sem preço de venda e continuam guardando snapshots não nulos.

A migration `0001_nucleo_mvp` e a aprovada `0002_homologacao_comercial` são a fonte versionada. A role de migrations é separada da role de produção; o aplicativo não possui DDL nem acesso à tabela Alembic. Nenhum dado real foi inserido.

O ambiente Alembic consulta a existência de `central_av` antes de criá-lo e encerra essa transação de leitura antes de iniciar a migration. Assim, migrations em um banco provisionado não exigem privilégio `CREATE` no banco; esse privilégio só é necessário quando o schema ainda não existe.

As alterações da Etapa 7 reutilizam as colunas existentes da migration `0002_homologacao_comercial`. Atualizações de catálogo não alteram `campanha_itens`; os campos `*_snapshot` continuam representando o estado histórico da campanha. Nenhuma migration estrutural foi criada ou executada.

A migration `0003_autenticacao_usuarios` adiciona `nome_usuario`, `senha_hash`, `tipo_usuario` e `ultimo_login_em` como campos nullable para preservar usuários antigos sem credenciais. Cria índice único case-insensitive para o nome de usuário e restrição para `ADMINISTRADOR`/`VENDEDOR`. Não altera nem apaga dados existentes e não cria administrador automaticamente. A migration está aplicada no PostgreSQL.

O fluxo de composição não altera o schema. `campanha_itens` continua sendo a fonte histórica de código, descrição, embalagem, preço de referência, preço promocional, texto e validade. O resultado composto é persistido no campo existente `campanhas.mensagem`; a tabela `mensagens` recebe exatamente esse texto durante a simulação.

O contexto comercial usa `mensagens.campanha_id` como vínculo existente entre uma conversa e a campanha que originou a mensagem promocional. A consulta seleciona a mensagem de campanha mais recente e lê `campanha_itens` pelo `campanha_id`; preços atuais de `produtos` e `ofertas` não substituem os snapshots. Nenhuma migration foi criada.

### Limpeza controlada da homologação

A limpeza permanente fica disponível somente em `Configurações → Manutenção do Sistema` para sessões de `ADMINISTRADOR`. O serviço `backend/app/services/maintenance.py` inspeciona as tabelas reais do schema `central_av`, bloqueia se encontrar tabela não classificada e calcula a ordem de exclusão a partir das FKs vivas; o frontend não envia nomes de tabelas.

São removidos clientes, consentimentos, produtos, ofertas, campanhas, itens, destinatários, conversas, mensagens, classificações, revisões, atendimentos e eventos. `usuarios` e `alembic_version` são preservados. Não são usados `DROP`, `TRUNCATE CASCADE` ou constraints desabilitadas.

A transação adquire lock advisory e locks `ACCESS EXCLUSIVE` nas tabelas removíveis, valida novamente o inventário, exclui em ordem derivada das FKs e confere contagens zero antes do commit. A limpeza pelo painel não cria backup automático e é exclusiva da homologação fictícia. Qualquer falha faz rollback e registra o administrador no log estruturado; a senha nunca é registrada.

O recurso exige simultaneamente `CENTRAL_AV_HOMOLOGATION_CLEANUP_ENABLED=true` e ambiente `homologacao`/`homologation`; permanece desabilitado por padrão e não é ativado em produção.

