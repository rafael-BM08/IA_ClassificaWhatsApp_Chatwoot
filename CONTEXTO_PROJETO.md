# Contexto do projeto — Central Comercial AV

Este arquivo é o ponto de entrada para quem precisa entender, operar ou alterar a Central Comercial AV. Descreve o código e o fluxo local atual. Para regras detalhadas, consulte os documentos indicados ao final. **Não coloque credenciais, tokens ou dados de clientes neste arquivo.**

## 1. O que a Central faz

A Central reúne atendimento comercial, clientes, catálogo, ofertas e campanhas em uma interface web. Nesta etapa, o ambiente é de **homologação**: simulações são identificadas como tal e não equivalem a mensagens entregues. O sistema não fecha pedidos nem altera o ERP de origem.

O fluxo principal é: um administrador configura clientes e produtos, prepara campanhas com itens e destinatários autorizados, consulta uma prévia e simula a campanha. Respostas recebidas podem ser classificadas com apoio de IA local e encaminhadas a um vendedor. O histórico, as revisões humanas, os bloqueios de contato e os eventos relevantes são persistidos.

Há controles específicos para envio real de teste por WhatsApp, desabilitados por padrão. A habilitação depende das condições de homologação e confirmação operacional descritas em [README.md](README.md) e [PLANO_TESTE_REAL_WHATSAPP.md](docs/PLANO_TESTE_REAL_WHATSAPP.md).

## 2. Componentes e ferramentas

| Componente | Tecnologia e função |
| --- | --- |
| Interface | React 19, TypeScript 7 e Vite 8; páginas por funcionalidade em `frontend/src/features/`. |
| API | Python 3.14, FastAPI, Pydantic e Uvicorn; entrada em `backend/app/main.py`. |
| Banco local | PostgreSQL 17, SQLAlchemy e Psycopg; schema `central_av`. |
| Evolução do banco | Alembic; revisões versionadas em `backend/migrations/versions/`. |
| IA local | Ollama com o modelo Qwen configurado por ambiente; classificação e assistência à triagem. |
| Integração de catálogo | HTTPX consulta a API Força de Vendas com Bearer Token, somente para leitura. |
| Mensageria | Adaptadores Python para simulação/WhatsApp; adaptador WhatsApp Web em Node.js quando habilitado. |
| Operação | Scripts PowerShell e `.bat` no Windows; exemplos systemd/Nginx em `infra/` para outros ambientes. |

O frontend chama a API por `frontend/src/services/api.ts`. O Vite encaminha `/api` e `/auth` ao FastAPI. A API aplica autenticação, regras de negócio e acesso ao PostgreSQL; o navegador não acessa o banco, o Ollama ou a API de origem diretamente.

## 3. Estrutura do repositório

```text
backend/app/api/           rotas HTTP, autenticação e canais
backend/app/services/      regras de negócio e orquestração
backend/app/repositories/  acesso persistente especializado
backend/app/models/        entidades SQLAlchemy
backend/app/schemas/       contratos e validações Pydantic
backend/app/integrations/  adaptadores Força de Vendas, IA e mensagens
backend/app/db/            engine e sessões PostgreSQL
backend/migrations/        Alembic e revisões do banco
backend/tests/             testes automatizados e cenários de homologação
frontend/src/app/          composição da aplicação e navegação
frontend/src/features/     telas de atendimento, clientes, produtos, campanhas etc.
frontend/src/services/     cliente HTTP da interface
integrations/whatsapp_web/ adaptador Node.js opcional
scripts/                   inicialização, backup, migrations e operação Windows
infra/                     exemplos de serviço, Nginx e ferramentas administrativas
docs/                      regras, decisões e guias detalhados
```

As convenções de organização e segurança para alterações estão em [AGENTS.md](AGENTS.md). Em especial, rotas não devem concentrar SQL ou regras comerciais; mudanças estruturais do banco exigem migration Alembic.

## 4. Funcionalidades e onde encontrá-las

| Área | O que faz | Código principal |
| --- | --- | --- |
| Acesso | Login individual, perfis `ADMINISTRADOR` e `VENDEDOR`, troca de senha e sessão. | `backend/app/api/security.py`, `backend/app/services/users.py`, `frontend/src/features/auth/` |
| Atendimentos | Fila, conversa, mensagens, classificação, revisão, pendências promocionais e atribuição a vendedor. | `backend/app/services/conversation.py`, `classification_flow.py`, `pendencias_promocionais.py`, `frontend/src/features/atendimentos/` |
| Clientes | Cadastro, atualização, desativação, exclusão controlada e lista de clientes. | `backend/app/api/routes.py`, `frontend/src/features/clientes/` |
| Produtos | Catálogo, preço de venda local, estoque/custo por filial para administrador e ofertas. | `backend/app/models/entities.py`, `backend/app/schemas/catalog.py`, `frontend/src/features/produtos/` |
| Campanhas | Prévia, itens e preços em snapshot, destinatários, simulação, resultados e envio de teste controlado. | `backend/app/services/campaigns.py`, `campaign_dispatch.py`, `frontend/src/features/campanhas/` |
| Configurações e manutenção | Estado das integrações, controles de homologação e limpeza administrativa protegida. | `backend/app/services/maintenance.py`, `frontend/src/features/configuracoes/` |

`backend/app/api/routes.py` expõe as rotas de `/api`; `backend/app/main.py` também registra `/auth`, canais de WhatsApp e `/health`. A tela de **Clientes** usa `/api/clientes`; a de **Produtos** usa `/api/produtos/admin` para administradores. Ambas podem iniciar a sincronização comum, mas exibem suas próprias listas.

## 5. Dados e migrations

O PostgreSQL usa o schema `central_av`. As tabelas centrais incluem `usuarios`, `clientes`, `produtos`, `produto_estoques`, `ofertas`, `campanhas`, `campanha_itens`, `campanha_destinatarios`, `conversas`, `mensagens`, `atendimentos`, `classificacoes_ia`, `historico_eventos` e `integracao_sincronizacoes`. Veja [03_BANCO_DE_DADOS.md](docs/03_BANCO_DE_DADOS.md) para relações e regras de preservação.

`campanha_itens` guarda snapshots de descrição, embalagem e preços para que mudanças posteriores no catálogo não reescrevam campanhas antigas. Produtos importados podem ficar sem preço de venda até o cadastro local; sem esse preço, não entram em campanhas. Clientes importados não recebem autorização de mensagens automaticamente.

No banco local verificado durante a integração, a revisão Alembic aplicada é `0013_integracao_forca_vendas`. Consulte `central_av.alembic_version` para confirmar a revisão de **outro** ambiente. A aplicação usa uma role runtime sem DDL; migrations usam conta separada, após backup e conferência da revisão. `scripts/migrar_banco_windows.ps1` foi atualizado para avançar somente de `0013` para `0014`, após backup validado e conferência de `alembic current`.

## 6. Integração Força de Vendas

O fluxo é unidirecional: `ForcaVendasClient` consulta por GET e paginação os endpoints `clientes`, `produtos` e `estoque` na origem; `services/forca_vendas_sync.py` valida os dados, atualiza a base **local** em uma transação e grava auditoria. A Central não escreve na origem. O administrador inicia a operação pelo botão **Sincronizar clientes e produtos** ou por `POST /api/integracoes/forca-vendas/sincronizar` com sessão administrativa.

- Clientes usam `CODCLI`, `CLIENTE` e `TELENT`. Telefones são normalizados; registros sem telefone válido são contabilizados e ignorados. Cadastros antigos com telefone inválido continuam visíveis, mas não são elegíveis para campanhas até correção.
- Produtos usam `CODPROD`, `DESCRICAO` e `DTVENC`. O preço de venda é mantido na Central, pois a origem não o fornece.
- Estoque usa `CODFILIAL`, `CODPROD`, `CUSTOREAL` e `QTDISPONIVEL`. Custo e saldo por filial aparecem apenas na visualização administrativa.

A configuração fica em variáveis `CENTRAL_AV_FORCA_VENDAS_API_URL`, `CENTRAL_AV_FORCA_VENDAS_API_TOKEN` e `CENTRAL_AV_FORCA_VENDAS_PAGE_SIZE`. O token permanece somente no ambiente do backend. Detalhes e limites estão em [07_INTEGRACOES.md](docs/07_INTEGRACOES.md).

## 7. IA, WhatsApp e Chatwoot

O adaptador `backend/app/integrations/ai/ollama.py` consulta o Ollama local para apoiar a classificação das respostas. `backend/app/services/classification_flow.py` coordena classificação, persistência e regras determinísticas; pedidos claros de descadastramento têm prioridade sobre a IA. Revisões humanas ficam registradas. O modelo e o endereço do Ollama vêm de `CENTRAL_AV_OLLAMA_MODEL` e `CENTRAL_AV_OLLAMA_ENDPOINT`.

A mensageria pode operar em modo simulado. Quando o WhatsApp Web é habilitado, `integrations/whatsapp_web/` cuida da conexão Node.js e `backend/app/api/whatsapp.py` recebe os eventos; `backend/app/services/whatsapp_worker.py` processa o canal. O envio real exige as flags e autorizações de homologação. Há também adaptação para Meta configurável por ambiente; veja [GUIA_CONEXAO_WHATSAPP_WEB.md](docs/GUIA_CONEXAO_WHATSAPP_WEB.md) e [GUIA_CONFIGURACAO_META_WHATSAPP.md](docs/GUIA_CONFIGURACAO_META_WHATSAPP.md).

A ponte opcional com Chatwoot está em `backend/app/services/chatwoot_bridge.py`. Os documentos [PLANO_CAMPANHAS_CHATWOOT.md](docs/PLANO_CAMPANHAS_CHATWOOT.md) e [GUIA_CHATWOOT_CLASSIFICATION_SYNC.md](docs/GUIA_CHATWOOT_CLASSIFICATION_SYNC.md) explicam o escopo e os fluxos. A existência desses adaptadores no código não significa que envio externo ou a ponte estejam ativos no ambiente atual; confirme as flags no backend antes de operar.

## 8. Autenticação e segurança

Senhas individuais usam Argon2id. O login cria uma sessão no processo da API; o navegador recebe cookie HttpOnly e usa CSRF nas alterações. Reiniciar o backend encerra essas sessões e exige novo login. Rotas administrativas verificam o perfil no backend; vendedores têm acesso restrito a campanhas e atendimentos permitidos.

O token administrativo legado existe durante a transição, mas não deve ser incluído no build do frontend. Arquivos reais `.env.windows`, dumps, logs e sessões de WhatsApp não pertencem ao Git. Use `.env.windows.example` somente como referência de nomes, sem copiar valores de produção para documentação ou código.

O modo de homologação mantém envio externo desligado por padrão. Autorizações de contato são explícitas; simulações não são marcadas como entregues. A limpeza total pelo painel exige administrador, reautenticação, inventário, frase de confirmação e transação protegida. Consulte [SECURITY.md](docs/SECURITY.md).

## 9. Execução no Windows atual

Pré-requisitos: Python 3.14 com `.venv`, Node.js/npm com `frontend/node_modules`, PostgreSQL 17 e `.env.windows` local. O instalador de dependências é `INSTALAR_DEPENDENCIAS_WINDOWS.bat`. A configuração local verificada usa PostgreSQL em `127.0.0.1:55432`, API em `127.0.0.1:8000` e interface na porta `8512`.

- `INICIAR_CENTRAL_AV_8512.bat`: inicia interface apenas neste computador.
- `INICIAR_CENTRAL_AV_REDE_LOCAL.bat`: inicia a interface no IPv4 privado selecionado; requer interface, sub-rede e firewall confirmados. API, PostgreSQL e Ollama continuam em loopback.
- `scripts/iniciar_central_av.ps1`: iniciador subjacente; carrega `.env.windows`, verifica banco e portas, sobe backend/frontend e aguarda `/health`.

Execute **um** iniciador por vez. A janela do `.bat` deve permanecer aberta enquanto a Central estiver em uso. Para a instalação atual, a interface LAN foi iniciada em `http://<IP_DA_MAQUINA_LOCAL>:8512/`; esse endereço é específico desta máquina e pode mudar. O firewall não é alterado pelos iniciadores.

Logs locais úteis: `backend-dev.log`, `backend-dev-error.log`, `frontend-dev.log`, `frontend-dev-error.log`. O endpoint `http://127.0.0.1:8000/health` responde pelo estado básico da API; uma resposta 200 ali não substitui a verificação de login, banco e páginas. A documentação Linux em `infra/` e no README é um caminho de implantação separado, com systemd/Nginx.

Backups e restauração têm procedimentos próprios em [GUIA_RESTAURACAO_WINDOWS.md](docs/GUIA_RESTAURACAO_WINDOWS.md) e [INVENTARIO_ETAPA_10_3.md](docs/INVENTARIO_ETAPA_10_3.md). Não use uma migration nem uma limpeza de homologação como substituto de backup.

## 10. Como entender ou alterar um fluxo

1. Encontre a tela em `frontend/src/features/` e a chamada correspondente em `frontend/src/services/api.ts`.
2. Encontre a rota em `backend/app/api/` e verifique qual perfil a dependência exige.
3. Siga a regra em `backend/app/services/`, o adaptador em `integrations/` e a persistência em `models/` ou `repositories/`.
4. Se precisar mudar tabelas/colunas, crie uma revisão em `backend/migrations/versions/` e planeje backup e aplicação pela conta de migrations.
5. Atualize documentação e `CHANGELOG.md`; siga os critérios de testes e commits de `AGENTS.md`.

Para começar pelos detalhes: [visão geral](docs/01_VISAO_GERAL.md), [arquitetura](docs/02_ARQUITETURA.md), [banco](docs/03_BANCO_DE_DADOS.md), [integrações](docs/07_INTEGRACOES.md), [instalação](docs/08_INSTALACAO.md), [operação](docs/09_OPERACAO_MANUTENCAO.md) e [histórico de decisões](docs/10_HISTORICO_DECISOES.md).
