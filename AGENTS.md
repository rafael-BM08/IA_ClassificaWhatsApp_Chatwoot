# Diretrizes do projeto

## Organização

- `api/` contém apenas rotas e dependências HTTP.
- `services/` contém regras de negócio e orquestração.
- `repositories/` contém acesso persistente.
- `models/` contém entidades SQLAlchemy; `schemas/` contém contratos Pydantic.
- `integrations/` contém adaptadores substituíveis para IA, mensagens e Oracle.
- Alterações estruturais do banco devem ser migrations Alembic versionadas.

## Convenções

- Python 3.14, tipagem explícita e nomes em `snake_case`.
- Rotas não devem conter regras comerciais ou SQL diretamente.
- Erros de domínio devem ser explícitos e convertidos em respostas HTTP apropriadas.
- Credenciais, tokens e dados reais nunca entram no código ou Git.
- Logs não devem registrar senhas, prompts com dados pessoais ou conteúdo sensível sem necessidade.

## Segurança e operação

- A conta de produção não executa migrations.
- Alterações administrativas exigem aprovação e devem ser documentadas.
- PostgreSQL, FastAPI e Ollama permanecem locais por padrão.
- Toda mensagem externa deve possuir identificador de origem idempotente.
- Ações relevantes devem gerar eventos de auditoria.
- O ambiente de homologação é obrigatório nesta etapa; mensagens simuladas devem ser marcadas e nunca tratadas como entregues.
- O token administrativo é fornecido por variável de ambiente e nunca deve ser registrado em logs ou commits.
- O frontend nunca recebe o token administrativo como configuração de build; autenticação deve usar sessão HttpOnly e CSRF.
- O frontend deve ser organizado por feature; `App.tsx` deve apenas compor layout, autenticação e navegação.
- O Nginx deve permanecer em loopback nesta etapa. Nunca habilitar firewall, porta pública ou túnel externo sem aprovação explícita.

## Testes e commits

- Toda funcionalidade deve ter teste automatizado correspondente.
- Testes não podem enviar mensagens externas nem usar dados reais.
- Antes de commits: executar `pytest`, `ruff check`, `python -m compileall` e `git diff --check`.
- Atualizar documentação e `CHANGELOG.md` com cada alteração relevante.

## Regras de homologação refinadas

- Telefones podem ser apresentados em formato brasileiro comum, mas devem ser normalizados e persistidos como E.164.
- Consentimento de teste nunca é presumido em novos cadastros.
- Snapshots de campanhas são imutáveis por atualização posterior de produtos ou ofertas.
- Simulação deve ser idempotente e rejeitar campanhas sem item promocional ou destinatário autorizado.
- A interface pode ocultar ações incompatíveis, mas a API deve continuar impondo estados e bloqueios.

## Autenticação individual

- Usuários individuais usam Argon2id; senhas nunca são persistidas ou registradas em texto puro.
- O token administrativo legado permanece disponível durante a transição e não deve ser removido sem validação do primeiro administrador.
- Rotas administrativas devem verificar o perfil no backend; vendedores ficam restritos a atendimentos autorizados.
- A atribuição de atendimento deve bloquear a conversa no PostgreSQL antes de verificar e gravar o vendedor.
- Migrations exigem backup confirmado e `alembic current` validado antes da execução.
- Ao trocar sessão no frontend, resetar navegação, notificações e componentes administrativos; nunca confiar apenas no menu oculto.
- Vendedor só pode registrar ou finalizar atendimento que esteja atribuído ao seu próprio `user_id`.

## Interface e acessibilidade

- O shell visual fica em `frontend/src/app`, `components/layout` e `styles.css`; páginas de negócio permanecem em `features/`.
- Chamadas HTTP devem continuar centralizadas em `services/api.ts`; componentes visuais não devem duplicar regras de negócio ou autorização.
- A interface deve manter o aviso permanente de homologação e nunca sugerir que mensagens simuladas foram entregues.
- Novos controles precisam possuir foco visível, labels associados, estados de carregamento/erro e navegação utilizável por teclado.
- Alterações visuais devem preservar a navegação por perfil, os estados da conversa e os controles de segurança do backend.
- A imagem de referência só pode ser considerada reproduzida quando estiver disponível para inspeção; na ausência dela, registrar a limitação e validar pela especificação documentada.
- A busca da fila é local sobre as conversas carregadas; não deve ser apresentada como consulta completa ao banco.
- Mudanças de estado da conversa ativa devem sincronizar seleção, filtro e lista sem limpar o histórico desnecessariamente.
- Mensagens simuladas devem ser identificadas visualmente como `Simulação`; isso não altera `modo` ou `status_envio` persistidos.
- A composição de campanhas deve permanecer no backend; o frontend apresenta a prévia retornada e não duplica formatação de preços.
- Contexto comercial para vendedores é somente leitura e deve usar `mensagens.campanha_id` e snapshots de `campanha_itens`, nunca preços atuais para reescrever histórico.
- Listagens administrativas que exibem contagens devem obtê-las do backend, não de estado transitório do React.
- O resultado de uma campanha deve exibir `campanhas.mensagem`, snapshots de `campanha_itens` e status individuais dos destinatários, sem substituir valores históricos por dados atuais.
- O contexto comercial é leitura autenticada para operadores; escritas administrativas devem continuar protegidas por autorização de perfil no backend.
- Classificação curta positiva só pode ser promovida a interesse quando houver contexto comercial; não criar regras universais baseadas em uma única palavra.
- Revisões humanas devem preservar a classificação original, registrar responsável, data, decisão, justificativa e eventual encaminhamento.
- Pedidos inequívocos de descadastramento devem ter prioridade determinística sobre a IA e bloquear novos contatos promocionais.
- Limpeza total de homologação só pode ser iniciada pelo painel por um `ADMINISTRADOR`, após reautenticação, frase literal, inventário dinâmico e confirmação transacional. O frontend nunca escolhe tabelas e vendedores não recebem a rota.
- A limpeza bloqueia tabelas não mapeadas, preserva somente `usuarios` e `alembic_version`, mantém constraints ativas e usa lock advisory/locks de tabela; falhas devem produzir rollback integral.
- Acesso LAN só pode ser liberado após confirmar interface, sub-rede e firewall; PostgreSQL, FastAPI e Ollama devem permanecer em loopback.

