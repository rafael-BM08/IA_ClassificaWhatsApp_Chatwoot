# Changelog

## Unreleased

- Consolidado o núcleo modular do MVP comercial.
- Adicionado schema `central_av` e migrations iniciais aprovadas.
- Adicionada integração local com Ollama para classificação assistida.
- Adicionados testes de estados, idempotência e classificação.
- Aplicada a migration `0002_homologacao_comercial` para cadastros, snapshots e mensagens simuladas.
- Adicionados endpoints protegidos para cadastros, simulação, classificação, transferência humana e finalização.
- Criada interface React/TypeScript inicial com indicação permanente de homologação.
- Instalados Node.js 22.22.1/npm 9.2.0 e dependências frontend fixadas com `package-lock.json`.
- Integrado o frontend com clientes, produtos, campanhas e atendimentos por sessão HttpOnly/CSRF.
- Removido `DELETE` da role da aplicação PostgreSQL.
- Preparados serviço systemd da API e configuração Nginx local, ambos sem exposição de rede habilitada.
- Configurado segredo administrativo protegido em `/etc/central-comercial-av/central.env`.
- Ativados FastAPI e Nginx somente em `127.0.0.1`, com proxy em `127.0.0.1:8080`.
- Refatorado o frontend em módulos de autenticação, atendimentos, clientes, produtos, ofertas, campanhas e configurações.
- Validado o fluxo integrado completo via proxy com dados fictícios; registros temporários foram removidos.
- Refinada a interface de clientes, produtos, ofertas, campanhas e atendimentos, sem alteração estrutural do banco.
- Adicionadas edição controlada, normalização de telefones brasileiros, seleção múltipla em campanhas, prévia/modal de confirmação e detalhes de campanha.
- Adicionados nomes de clientes, última mensagem, filtros por estado e bloqueio visual de ações incompatíveis na fila de atendimento.
- Reforçadas regras determinísticas de classificação; benchmark de 50 mensagens passou de 42% para 86% de acurácia, ainda com revisão humana para casos ambíguos.
- Validação manual da Etapa 7 concluída pelo administrador: 20/20 verificações aprovadas.

