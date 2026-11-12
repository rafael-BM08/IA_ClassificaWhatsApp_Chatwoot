# Banco de dados

O schema `central_av` contém as tabelas nucleares e as tabelas comerciais de homologação: `usuarios`, `clientes`, `conversas`, `mensagens`, `atendimentos`, `campanhas`, `campanha_destinatarios`, `classificacoes_ia`, `historico_eventos`, `consentimentos_contato`, `produtos`, `ofertas` e `campanha_itens`. `campanha_itens` preserva preços e texto no momento da inclusão na campanha.

A migration `0001_nucleo_mvp` e a aprovada `0002_homologacao_comercial` são a fonte versionada. A role de migrations é separada da role de produção; o aplicativo não possui DDL nem acesso à tabela Alembic. Nenhum dado real foi inserido.

As alterações da Etapa 7 reutilizam as colunas existentes da migration `0002_homologacao_comercial`. Atualizações de catálogo não alteram `campanha_itens`; os campos `*_snapshot` continuam representando o estado histórico da campanha. Nenhuma migration estrutural foi criada ou executada.

