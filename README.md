# Central Comercial AV

Central de atendimento comercial com backend Python/FastAPI, PostgreSQL e futura integração com IA local.

## Escopo atual

O MVP trabalha com campanhas e mensagens simuladas, classificação assistida por IA local e encaminhamento para atendimento humano. Não envia mensagens externas, não negocia, não fecha pedidos e não integra Oracle/WinThor.

## Estrutura

- `backend/app`: código da aplicação;
- `backend/tests`: testes automatizados;
- `backend/migrations`: migrações Alembic;
- `frontend`: aplicação web;
- `infra`: arquivos de infraestrutura e operação;
- `docs`: documentação do projeto.

Consulte `AGENTS.md` para as regras de organização, segurança, testes e versionamento.

## Desenvolvimento local

O backend utiliza Python 3.14 e um ambiente virtual em `.venv/`.

As configurações locais devem ser fornecidas por variáveis de ambiente. Não armazene senhas, tokens ou arquivos `.env` no Git.

Após a criação do banco local, a variável `DATABASE_URL` pode apontar para o socket Unix do PostgreSQL, por exemplo:

```text
postgresql+psycopg://central_comercial_av_app@/central_comercial_av?host=/var/run/postgresql
```

Esse formato pressupõe autenticação local `peer` e execução do serviço com a identidade de sistema correspondente. A API exige `CENTRAL_AV_ADMIN_TOKEN` para operações administrativas; o token deve ser fornecido somente no ambiente de execução.

Para executar a API localmente:

```bash
CENTRAL_AV_ADMIN_TOKEN='defina-fora-do-Git' .venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

O frontend React/TypeScript está em `frontend/`. Node.js 22 LTS e npm estão instalados; execute `npm install && npm run build` nessa pasta para gerar o bundle.
O backend usa sessão administrativa com cookie HttpOnly e proteção CSRF. O serviço systemd mantém a API em `127.0.0.1:8000`; Nginx serve a interface e faz proxy em `127.0.0.1:8080`. Ambos permanecem inacessíveis diretamente pela rede.

## Acesso pelo Windows via SSH

Com o alias `iaserver` configurado no Windows, execute:

```powershell
ssh -N -L 8080:127.0.0.1:8080 iaserver
```

Mantenha essa janela aberta e acesse `http://localhost:8080`. O túnel não abre portas no servidor e PostgreSQL/Ollama continuam inacessíveis pela rede.

Diagnóstico:

```bash
sudo systemctl status central-comercial-av nginx postgresql ollama
sudo journalctl -u central-comercial-av -f
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8080/
```

## Refinamentos da Etapa 7

Clientes aceitam formatos usuais de telefone brasileiro e são normalizados para E.164; a autorização de homologação começa desmarcada. Produtos e ofertas possuem validação decimal e edição controlada. Campanhas aceitam múltiplos itens e destinatários, preservam snapshots e recusam simulação sem dados obrigatórios ou após simulação concluída.

A fila de atendimentos mostra nomes, telefone, última mensagem e estado legível. Após a transferência para atendimento humano, a interface não classifica novas mensagens e o backend mantém a proteção de estado. Os testes não alteram nem removem registros manuais.

