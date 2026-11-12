# Interface

Implementada uma interface React/TypeScript modular e responsiva, conectada à API para login, clientes, produtos, campanhas e fila de atendimentos. A faixa `AMBIENTE DE HOMOLOGAÇÃO — ENVIO REAL DESABILITADO` é permanente. O login usa cookie HttpOnly e CSRF; o token não é armazenado no bundle ou em `localStorage`. WhatsApp exibe `Conector não configurado`.

Estrutura: `app/App.tsx` compõe navegação; `components/ui.tsx` contém cabeçalho, cards, badges e tabela; `features/` contém as telas; `services/api.ts` centraliza HTTP; `types/api.ts` define contratos. A tela de atendimentos permite inserir resposta fictícia, classificar, assumir e finalizar. Clientes e produtos podem ser desativados; campanhas selecionam produto, oferta e destinatário autorizado.

Refinamentos: clientes têm consentimento explícito desmarcado por padrão e edição em modal; produtos e ofertas têm listagem completa, valores em BRL e edição controlada; campanhas usam etapas, múltiplos itens/destinatários, prévia separada e modal de confirmação; atendimentos mostram nome, telefone, última mensagem, filtros clicáveis e ações conforme o estado. A validação visual deve ser feita pelo navegador Windows através do túnel SSH documentado.

