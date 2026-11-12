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

