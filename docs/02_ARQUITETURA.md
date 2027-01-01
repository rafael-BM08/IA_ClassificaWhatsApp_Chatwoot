# Arquitetura

Fluxo de homologação: interface → API protegida → SQLAlchemy/PostgreSQL; classificação → adaptador Ollama local → persistência de classificação e evento. O adaptador `integrations/ai/ollama.py` é substituível e comunica apenas com `127.0.0.1:11434`. A integração Força de Vendas consulta sua API por HTTP e persiste uma cópia local; a Central não escreve na origem nem acessa diretamente o banco do ERP.

O frontend usa uma camada única em `frontend/src/services/api.ts` e credenciais não ficam no bundle. O backend expõe `/auth/login` e mantém sessão administrativa em memória; `/api` exige cookie HttpOnly e CSRF para operações mutáveis. Rotas não devem concentrar regras comerciais. A IA não acessa o banco nem altera preços/pedidos diretamente.

O frontend é organizado em `app/`, `components/`, `features/`, `services/` e `types/`. Nginx serve `frontend/dist` e encaminha `/api` e `/auth` para FastAPI. Os dois serviços escutam somente localhost; o acesso externo autorizado ocorre exclusivamente por túnel SSH.

Na Etapa 7, a API passou a expor atualização de clientes (`PATCH /api/clientes/{id}`), produtos (`PATCH /api/produtos/{id}`), ofertas (`PATCH /api/ofertas/{id}`), lista enriquecida de conversas e detalhes de campanha. A camada visual usa modal reutilizável, filtros e formulários por feature. Nenhuma migration nova foi necessária.

Na Etapa 8, o login individual consulta `usuarios`, cria sessão em memória com `user_id` e perfil, e mantém CSRF no cookie separado. O token legado usa a mesma sessão com contexto administrativo temporário. A atribuição de conversa usa `SELECT ... FOR UPDATE`, grava `conversas.vendedor_id`, `atendimentos.vendedor_id` e `historico_eventos.responsavel_id` na mesma transação.

Na Etapa 8.1, o frontend trata 401 como sessão inválida, reinicia a seção em `Atendimentos` ao login/logout e impede que uma seção administrativa antiga seja renderizada para vendedor. O backend também verifica a responsabilidade do vendedor ao registrar mensagens humanas e finalizar.

Na Etapa 9, `app/App.tsx` compõe `Sidebar` e `Header` em `components/layout`, mantendo autenticação e navegação por perfil. `features/atendimentos/AtendimentosPage.tsx` compõe a fila, o chat, as bolhas de mensagem e o painel contextual usando os contratos existentes. `styles.css` concentra tokens, estados e breakpoints; nenhum endpoint, modelo ou regra comercial foi alterado.

O serviço `services/campaigns.py` concentra a composição de mensagens promocionais. A API gera prévia com dados atuais e, depois da persistência dos itens, recompõe a mensagem usando snapshots. A simulação reutiliza `campanhas.mensagem`, garantindo que prévia, campanha e histórico tenham o mesmo conteúdo.

Na Etapa 9.2, `GET /api/campanhas` retorna contagens agregadas de itens, destinatários e destinatários simulados sem consultas adicionais por campanha no Python. `GET /api/conversas/{id}/contexto-comercial` localiza a mensagem de campanha mais recente da conversa e retorna campanha e snapshots relacionados em uma leitura autenticada. O frontend mantém a composição comercial exclusivamente no backend.

### Validação 9.2.1

O endpoint `GET /api/campanhas/{id}/detalhes` retorna a mensagem persistida em `campanhas.mensagem`, os itens de `campanha_itens` e os resultados individuais dos destinatários. Os preços e textos exibidos no resultado são snapshots, não valores atuais do catálogo.

O endpoint `GET /api/conversas/{id}/contexto-comercial` está sob a dependência de sessão do router. Assim, ADMINISTRADOR e VENDEDOR autenticados podem consultar o contexto de leitura de uma conversa; operações de escrita e endpoints administrativos continuam protegidos por `require_role("ADMINISTRADOR")` ou `operator_only` conforme o caso.

O endpoint de detalhes de campanhas usa `CampanhaDetalhesRead`, `CampanhaRead`, `CampanhaItemRead` e `CampanhaDestinatarioRead` com `from_attributes=True`. A rota converte explicitamente as entidades SQLAlchemy antes da resposta, preservando UUID, `Decimal`, datas e valores nulos.
