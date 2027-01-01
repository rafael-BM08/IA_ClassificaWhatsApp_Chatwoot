# Integrações

O adaptador de IA local está implementado. Mensageria usa conector independente com identificador externo idempotente. A Força de Vendas fornece catálogo por API em modo somente leitura; não há conexão direta ao banco do ERP. Nginx, quando habilitado, deve servir o bundle e encaminhar `/api` e `/auth` para o backend local.

O proxy local escuta em `127.0.0.1:8080`. O túnel Windows é `ssh -N -L 8080:127.0.0.1:8080 iaserver`. Não há Cloudflare Tunnel, WhatsApp ou exposição pública.

Não foi adicionada integração externa na Etapa 7. A API continua sendo o único ponto de acesso da interface; mensagens do operador em atendimento humano são gravadas como simuladas e não acionam Ollama.

## Força de Vendas

A integração consulta `GET /api/integracoes/consulta/clientes`, `produtos` e `estoque`, com paginação `limite`/`offset` de até 1.000 itens e `Authorization: Bearer`. O backend da Central é o único consumidor e usa um token configurado no arquivo local `.env.windows` pela variável `CENTRAL_AV_FORCA_VENDAS_API_TOKEN`; tokens não pertencem ao código, logs, frontend ou Git. A sincronização é manual e administrativa, de leitura na origem e transacional na base local.

Clientes são identificados por `CODCLI`, recebem `CLIENTE` e `TELENT` normalizado em E.164. Registros sem telefone ou com DDD brasileiro não atribuído são ignorados e contabilizados, sem interromper a sincronização nem inventar números. Cadastros legados permanecem visíveis, mas telefones inválidos bloqueiam inclusão em campanhas. Importação nunca concede autorização de mensagens, remove bloqueio ou substitui estado de atendimento; conflitos de telefone também são contados sem exibir dados pessoais na resposta. Produtos usam `CODPROD`, `DESCRICAO` e `DTVENC`. O endpoint da origem não fornece preço de venda ou embalagem: preço de venda permanece cadastrado na Central e embalagem importada fica como “Não informada”. Produtos sem preço de venda não podem ser incluídos em campanhas.

`CUSTOREAL` e `QTDISPONIVEL` são consultados por todas as filiais. A Central mantém linhas por produto/filial com saldo positivo e apresenta custo e quantidade somente na rota autenticada de administrador. O endpoint comum de produtos, usado por vendedores, não retorna esses dados. Custos nunca substituem preço de venda nem snapshots históricos.

Após configurar um token novo localmente, um administrador pode usar **Sincronizar clientes e produtos** em Clientes ou Produtos. O resultado da sincronização grava auditoria com contagens, sem registros pessoais. A migration `0013_integracao_forca_vendas` acrescenta vencimento, preço de venda opcional para itens importados, estoques por filial e auditoria. O script Windows valida a revisão `0013`, gera e verifica backup e aplica a migration `0014_snapshot_preco_opcional` com conta separada da runtime e privilégios de ownership do schema. Se `CENTRAL_AV_MIGRATIONS_DATABASE_URL` não estiver configurada, o script solicita a senha da role em campo oculto e usa a URL somente no processo atual; a senha não é gravada em arquivo ou log. O ambiente Alembic escapa percentuais para preservar credenciais percent-encoded, e erros de subprocesso exibem somente a etapa e uma categoria sanitizada.

