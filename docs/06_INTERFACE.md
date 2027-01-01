# Interface

Implementada uma interface React/TypeScript modular e responsiva, conectada à API para login, clientes, produtos, campanhas e fila de atendimentos. A faixa `AMBIENTE DE HOMOLOGAÇÃO — ENVIO REAL DESABILITADO` é permanente. O login usa cookie HttpOnly e CSRF; o token não é armazenado no bundle ou em `localStorage`. WhatsApp exibe `Conector não configurado`.


O fluxo da fila classifica respostas em interesse detectado, aguardando atendimento humano, finalizado ou não contatar. Vendedores recebem na fila somente conversas com interesse, pedidos humanos e atendimentos ativos sob sua responsabilidade. Conversas encerradas por descadastro aparecem como finalizadas, com aviso de bloqueio; o filtro e a autorização no backend impedem que vendedor acesse conversas fora da fila permitida.
Na resposta manual pelo WhatsApp, o operador pode redigir o texto e marcar a confirmação mesmo enquanto o canal está bloqueado ou sua configuração não carrega. Com texto e confirmação, o botão permite tentar o envio; a API valida autorização, estado e elegibilidade e retorna o requisito pendente quando não puder aceitar. Se o texto mudar após uma falha anterior, a tela consulta o histórico antes de trocar a chave idempotente: tentativas registradas ficam protegidas contra duplicidade e solicitações que não chegaram à API liberam uma nova chave.
Estrutura: `app/App.tsx` compõe navegação; `components/ui.tsx` contém cabeçalho, cards, badges e tabela; `features/` contém as telas; `services/api.ts` centraliza HTTP; `types/api.ts` define contratos. A tela de atendimentos permite inserir resposta fictícia, classificar, assumir e finalizar. Clientes e produtos podem ser desativados; campanhas selecionam produto, oferta e destinatário autorizado.

Refinamentos: clientes têm consentimento explícito desmarcado por padrão e edição em modal; produtos e ofertas têm listagem completa, valores em BRL e edição controlada; campanhas usam etapas, múltiplos itens/destinatários, prévia separada e modal de confirmação. Na etapa de produtos e ofertas da campanha, vendedores e administradores escolhem produtos ativos com estoque, criam oferta com preço e descrição, calculam margem percentual por filial e adicionam o resultado à campanha. Produtos sem preço de referência exigem oferta e a mensagem não inventa preço anterior. Atendimentos mostram nome, telefone, última mensagem, filtros clicáveis e ações conforme o estado. A validação visual deve ser feita pelo navegador Windows através do túnel SSH documentado.

Na seleção de destinatários do envio real, a lista mostra todos os clientes carregados do banco. Clientes sem autorização explícita ou com outro bloqueio aparecem com o motivo e não podem ser selecionados; a API de envio revalida autorização e bloqueios.

Na Etapa 8, a tela de login recebe usuário e senha. Administradores visualizam a seção Usuários; vendedores visualizam somente Atendimentos, com o nome e perfil atuais no cabeçalho. A interface não recebe o token legado nem qualquer hash de senha.

Na Etapa 8.1, login e logout resetam a navegação para Atendimentos e limpam erros. A expiração da sessão remove a área autenticada após HTTP 401; HTTP 403 apenas informa falta de permissão. A fila exibe o vendedor responsável e desabilita ações enquanto uma operação está em processamento.

## Etapa 9 — arquitetura visual atual

O shell autenticado contém `components/layout/Sidebar.tsx` e `components/layout/Header.tsx`. A sidebar usa verde-escuro, mostra somente seções autorizadas pelo perfil e mantém Sair e identidade do operador. O cabeçalho exibe título, contexto, perfil e o indicador de homologação; o banner `AMBIENTE DE HOMOLOGAÇÃO — ENVIO REAL DESABILITADO` permanece fora das páginas para não ser ocultado por troca de seção.

Atendimentos é a tela principal: indicadores clicáveis filtram a fila; a coluna esquerda mostra nome, telefone, última mensagem, horário, estado e responsável; a coluna central apresenta histórico rolável, mensagens simuladas, ações condicionais e composição humana; a coluna direita apresenta somente dados retornados pela API sobre IA, cliente, responsável e contexto comercial. Ausências são mostradas como `Não disponível`.

Os tokens de cor, espaçamento, borda, sombra e estados ficam no `:root` de `frontend/src/styles.css`. Breakpoints reorganizam o painel direito abaixo de 1150px, reduzem o shell abaixo de 900px e empilham fila/chat/contexto abaixo de 720px. Há foco visível e suporte a `prefers-reduced-motion`. A referência gráfica não foi encontrada no ambiente local; a inspeção visual final deve ser realizada pelo administrador no navegador via túnel SSH.

## Etapa 9.1 — fila e experiência do chat

`features/atendimentos/AtendimentosPage.tsx` mantém a integração e o estado da tela, enquanto `features/atendimentos/components/ConversationList.tsx`, `MessageBubble.tsx` e `ConversationDetails.tsx` concentram apresentação. A busca normaliza acentos e, para telefone, compara somente os dígitos das conversas já carregadas. Ela não dispara uma nova consulta ao banco.

Após `assumir`, classificação, registro de mensagem humana ou `finalizar`, `refreshSelected` atualiza a conversa, histórico e classificações. Se o estado novo não pertence ao filtro atual, o filtro é alterado para `Todas`; a conversa continua selecionada. O usuário mantém sua escolha quando apenas troca filtros manualmente.

Mensagens de entrada são exibidas como `Cliente`; mensagens de saída originadas pelo prefixo operacional `hml-op-` são exibidas como `Vendedor`; as demais mensagens de saída são `Central`. O endpoint atual de leitura não expõe `modo` e `status_envio`, portanto a tela reconhece como homologação somente `modo=SIMULADA` quando disponível ou os identificadores controlados `simulacao:`, `hml-ui-` e `hml-op-`. Nesses casos exibe `Simulação`, sem alterar a persistência. Para outros identificadores, exibe o `status_envio` real ou `Status não informado`.

O layout desktop usa `.shell` com altura `100dvh`, `.attendance-page` com grade flexível e `.inbox-layout` com três colunas. `conversation-list`, `chat-history` e `context-sections` rolam separadamente; em larguras menores os painéis se reorganizam. A interação usa formulário contextual e permanece desabilitada durante processamento. Finalização exige o componente `Modal`, com cancelamento, confirmação e estado `Finalizando...`.

Na criação de campanhas, `Revisar campanha` solicita uma prévia ao backend, que inclui produtos, embalagens e preços. O modal de confirmação e o detalhe de `Ver resultado` exibem a mesma mensagem composta que será gravada na conversa. A tela distingue preço normal de promocional e informa `sem oferta` quando o item não possui oferta.

## Etapa 9.2 — Campanhas

`features/campanhas/CampanhasPage.tsx` usa `CampaignPreview`, `SelectedProducts` e `CampaignHistory`. No desktop, a configuração ocupa a coluna esquerda e a prévia comercial permanece à direita; abaixo de 900px as áreas ficam verticais. Produtos ativos são exibidos com código, descrição, embalagem e preço de referência; ofertas relacionadas mostram preço promocional, texto e validade. Destinatários são filtrados localmente por nome/telefone e só aparecem quando autorizados para homologação.

A prévia usa `POST /api/campanhas/preview` com debounce de 350ms. O formulário exige revisão antes de criar o rascunho. Após a criação sequencial de campanha, itens e destinatários, `POST /api/campanhas/{id}/compor` grava a mensagem final; falhas são informadas sem declarar sucesso. O histórico usa contagens retornadas por `GET /api/campanhas`, e `Ver resultado` mostra mensagem, snapshots, validade e status individual dos destinatários.

O painel `Contexto comercial` de Atendimentos usa `GET /api/conversas/{id}/contexto-comercial`. Quando o vínculo não existe, mostra estado neutro; quando existe, mostra campanha e produtos com os preços dos snapshots. O vendedor apenas consulta esse endpoint.

### Largura estável por filtro

`.content`, `.attendance-page`, indicadores, filtros e `.inbox-layout` possuem largura explícita de `100%`. A grade usa frações com `minmax(0, ...)`, mantendo as proporções das três colunas vinculadas ao contêiner e não ao conteúdo filtrado. `scrollbar-gutter: stable` reserva o espaço das barras de rolagem da fila, histórico, detalhes e área principal; por isso filtros com poucos ou zero resultados não centralizam nem estreitam o layout.

### Homologação 9.2.1

O modal `Resultado: ...` exibe a mensagem efetivamente persistida e a seção `Produtos e snapshots`, incluindo validade completa quando registrada. A seção `Destinatários e resultado da simulação` apresenta o status e o horário individual.

Na página Atendimentos, o painel de contexto comercial pode ser consultado por um vendedor autenticado. O painel é informativo: não permite editar campanhas nem preços.

O botão `Ver resultado` consome `GET /api/campanhas/{id}/detalhes`. A resposta possui os objetos JSON `campanha`, `itens` e `destinatarios`; a mensagem final vem de `campanha.mensagem` e os preços vêm dos campos `*_snapshot`.

Administradores visualizam a fila `Revisões pendentes` em Atendimentos. O modal mostra a mensagem, a classificação original, a nova categoria, justificativa e a opção de encaminhar ao vendedor. Vendedores não visualizam nem podem acessar essa fila.
Nas respostas de atendimento humano, a bolha exibe o nome do operador associado à mensagem pelo backend. Mensagens antigas sem autoria comprovada mantêm o rótulo genérico. A área Responsável identifica quem atende a conversa atualmente.


A conexao WhatsApp Web e compartilhada e gerenciada por administrador em Configuracoes; vendedores nao precisam acessar configuracoes ou campanhas para responder. A autorizacao de envio e vinculada ao vendedor responsavel pela conversa, mas um administrador pode enviar como operador identificado na auditoria. Se o conector retornar 409 por sessao desconectada, a interface informa que nenhuma mensagem foi enviada, atualiza o estado e permite uma nova tentativa apos a reconexao. Cada tentativa consulta a autorizacao vigente: a mesma combinacao de vendedor, destinatario e texto reutiliza a autorizacao; dados diferentes revogam a anterior e geram uma nova, com auditoria.


Na composicao da campanha, a previsualizacao alterna entre simulacao para contatos sem consentimento promocional e rascunho real limitado aos contatos autorizados. Simulacao nunca envia mensagens externas. Em Atendimentos, somente o administrador pode confirmar individualmente o envio real de uma oferta simulada ao número autorizado; cada oferta é idempotente e uma nova campanha exige resposta e revisão da anterior. O envio em lote continua bloqueado.

No preparo de campanhas, o modo inicial lista contatos explicitamente autorizados para homologacao. Lista vazia orienta cadastrar ou editar o contato e marcar a autorizacao; consentimento nunca e ativado automaticamente. O preparo cria uma oferta simulada vinculada a conversa para a acao individual em Atendimentos; campanhas em lote permanecem bloqueadas.

