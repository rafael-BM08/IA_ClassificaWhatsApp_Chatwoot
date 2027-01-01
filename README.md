# Central Comercial AV

Central de atendimento comercial via WhatsApp com classificação assistida por IA local. O sistema recebe mensagens de clientes, classifica a intenção (interessado, sem interesse, pedir para não contatar, etc.) usando um modelo de linguagem rodando localmente (Ollama/Qwen), e encaminha para atendimento humano quando necessário — tudo com auditoria e controles de autorização.

> Projeto desenvolvido para uso interno de uma empresa. Este repositório contém apenas o código-fonte da aplicação; dados, backups de banco, credenciais e documentação operacional interna não fazem parte deste repositório (veja `.gitignore`).

## O que o sistema faz

- **Campanhas promocionais via WhatsApp**: o vendedor monta uma campanha (produto, oferta, destinatários autorizados) e o sistema envia as mensagens, com suporte a imagens em lote.
- **Classificação automática de respostas**: cada resposta do cliente é classificada por um LLM local (sem enviar dados a serviços de terceiros) em categorias como `INTERESSADO`, `SEM_INTERESSE` ou `NAO_CONTATAR`, com prioridade determinística para pedidos de descadastro.
- **Fila de atendimento humano**: quando a IA não resolve, a conversa é encaminhada para um vendedor, com bloqueio por atendimento, histórico e contexto comercial (produto/campanha de origem).
- **Autenticação por perfil**: `ADMINISTRADOR` e `VENDEDOR`, com sessão HttpOnly + CSRF e senhas com Argon2id.
- **Integração somente leitura com o ERP/força de vendas** para consultar clientes, produtos e estoque.
- **Ponte opcional com Chatwoot** para usar a interface de campanhas dentro da ferramenta de atendimento já existente.
- **Trilha de auditoria** para ações administrativas e envios, e uma rotina controlada de limpeza de dados de homologação.

## Arquitetura e stack

| Camada | Tecnologia |
|---|---|
| Backend | Python 3.14, FastAPI, SQLAlchemy, Alembic |
| Banco de dados | PostgreSQL |
| IA de classificação | Ollama rodando um modelo Qwen localmente (sem API externa) |
| Frontend | React + TypeScript (Vite) |
| Integração WhatsApp | WhatsApp Web (Node.js) e/ou API oficial da Meta |
| Atendimento (opcional) | Ponte com Chatwoot |
| Infraestrutura | systemd + Nginx (proxy local) |

Estrutura do backend, por responsabilidade:
- `api/` — rotas HTTP e dependências de autenticação/sessão.
- `services/` — regras de negócio (campanhas, classificação, limpeza, sincronização).
- `repositories/` — acesso a dados.
- `models/` / `schemas/` — entidades SQLAlchemy e contratos Pydantic.
- `integrations/` — adaptadores para IA local, WhatsApp e o ERP externo.

Estrutura do frontend, por feature: `atendimentos`, `campanhas`, `clientes`, `produtos`, `usuarios`, `configuracoes`, `auth`.

Veja `docs/01_VISAO_GERAL.md` até `docs/11_TESTES_VALIDACOES.md` para a documentação técnica completa de arquitetura, banco de dados, regras de negócio e testes. Consulte `AGENTS.md` para as convenções do projeto.

## Integração com o Chatwoot

O [Chatwoot](https://www.chatwoot.com/) é uma ferramenta open-source de caixa de entrada/atendimento ao cliente (tipo um helpdesk omnichannel). Ele é opcional neste projeto e serve como **interface de atendimento para os vendedores**, enquanto a Central continua sendo o cérebro que classifica mensagens e decide o que fazer com cada uma.

Como funciona, na prática:

1. **Ingestão**: as mensagens recebidas no WhatsApp chegam primeiro na Central (via WhatsApp Web ou API oficial da Meta), onde são classificadas pelo LLM local.
2. **Espelhamento**: a Central replica a conversa para uma caixa de entrada do Chatwoot usando a API pública dele (`chatwoot_bridge.py` em `backend/app/services/`), para que o vendedor acompanhe tudo na interface do Chatwoot em vez de uma tela própria.
3. **Contexto automático**: depois de classificar a resposta, a Central aplica etiquetas no Chatwoot (`interessado`, `sem_interesse`, `solicitou_humano`, `nao_contatar`, `indefinido`) e adiciona uma nota privada na conversa com a oferta/campanha relacionada — visível só para os agentes, nunca enviada de volta ao cliente.
4. **Roteamento**: a partir da etiqueta, o Chatwoot atribui a conversa a uma equipe/vendedor, tanto por automações nativas do próprio Chatwoot quanto por chamada direta da Central à API de atribuição.
5. **Resposta manual**: o vendedor responde pela interface do Chatwoot normalmente; a Central não envia mensagens automáticas de volta nessa etapa, só cuida de classificação, roteamento e contexto.

Essa ponte é opcional — o sistema funciona com a fila de atendimento própria (`frontend/src/features/atendimentos`) mesmo sem o Chatwoot configurado. A instalação/configuração do Chatwoot em si (incluindo um patch que adiciona uma aba de Campanhas à barra lateral dele) não faz parte deste repositório, por não ser código deste projeto.

## Rodando localmente

1. Crie um banco PostgreSQL e configure as variáveis de ambiente (veja `backend/.env.example` e `.env.windows.example`/`.env.whatsapp.example`). **Nenhum segredo real deve ir para o `.env` versionado** — use apenas os arquivos `.example` como modelo e crie seu próprio `.env` local, que já está no `.gitignore`.
2. Aplique as migrations com Alembic.
3. Backend:
   ```bash
   CENTRAL_AV_ADMIN_TOKEN='defina-localmente' .venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
   ```
4. Frontend:
   ```bash
   cd frontend && npm install && npm run build
   ```
5. Para classificação por IA, é necessário ter o Ollama rodando localmente com o modelo configurado (veja `infra/scripts/qwen3-1.7b-q4_k_m.Modelfile`).

O projeto também é executável no Windows via `INICIAR_CENTRAL_AV_8512.bat`, que sobe backend e frontend juntos a partir das variáveis definidas em um `.env.windows` local (não versionado).

## Segurança

- Credenciais, tokens e dados reais de clientes nunca entram no repositório.
- O token administrativo e as demais chaves são fornecidos só por variável de ambiente.
- Testes automatizados não enviam mensagens reais nem usam dados de clientes.
- Ambiente de homologação é isolado do envio real por padrão; o envio real exige habilitação explícita.

Veja `docs/SECURITY.md` e `AGENTS.md` para as diretrizes completas de segurança e operação.
