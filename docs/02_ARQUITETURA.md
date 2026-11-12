# Arquitetura

Fluxo de homologação: interface → API protegida → SQLAlchemy/PostgreSQL; classificação → adaptador Ollama local → persistência de classificação e evento. O adaptador `integrations/ai/ollama.py` é substituível e comunica apenas com `127.0.0.1:11434`. Mensageria e Oracle permanecem interfaces futuras.

O frontend usa uma camada única em `frontend/src/services/api.ts` e credenciais não ficam no bundle. O backend expõe `/auth/login` e mantém sessão administrativa em memória; `/api` exige cookie HttpOnly e CSRF para operações mutáveis. Rotas não devem concentrar regras comerciais. A IA não acessa o banco nem altera preços/pedidos diretamente.

O frontend é organizado em `app/`, `components/`, `features/`, `services/` e `types/`. Nginx serve `frontend/dist` e encaminha `/api` e `/auth` para FastAPI. Os dois serviços escutam somente localhost; o acesso externo autorizado ocorre exclusivamente por túnel SSH.

Na Etapa 7, a API passou a expor atualização de clientes (`PATCH /api/clientes/{id}`), produtos (`PATCH /api/produtos/{id}`), ofertas (`PATCH /api/ofertas/{id}`), lista enriquecida de conversas e detalhes de campanha. A camada visual usa modal reutilizável, filtros e formulários por feature. Nenhuma migration nova foi necessária.

