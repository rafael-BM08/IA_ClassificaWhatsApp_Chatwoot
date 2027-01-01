# Histórico de decisões

- PostgreSQL separado por schema e roles para menor privilégio.
- Ollama local para não enviar mensagens a serviços externos.
- Qwen3 1.7B quantizado por limitação de CPU/RAM.
- IA limitada à classificação; negociação e envio automático estão fora do MVP.
- Migrations Alembic como fonte única da evolução estrutural.
- Homologação ativa por padrão, com mensagens simuladas e autorização persistida por cliente.
- Snapshots de produtos/ofertas por campanha para preservar o histórico promocional.
- Token administrativo mínimo nesta fase; autenticação de usuários/vendedores permanece pendente.
- Na Etapa 7, foi preservado o schema `0002`: as melhorias de usabilidade usam campos existentes e não justificaram uma migration estrutural.
- Regras determinísticas complementam o Qwen3 para intenções explícitas; respostas ambíguas continuam exigindo revisão humana.
- A autenticação individual usa Argon2id e sessão em memória por ser suficiente para o MVP local de um único worker; Redis fica fora do escopo.
- A migration de usuários mantém campos nullable para preservar compatibilidade com registros antigos sem credenciais.
- O token legado permanece durante a transição para permitir recuperação segura até o primeiro administrador ser validado.
- Na Etapa 9, foi adotado um shell visual próprio, sem nova biblioteca de UI, para reduzir dependências e preservar os contratos existentes. Como o mockup citado não estava disponível no workspace, as decisões visuais foram baseadas na especificação textual; a fidelidade final depende de homologação manual.

