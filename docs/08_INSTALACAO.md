# Instalação

## Envio real individual pelo iniciador principal

Execute `INICIAR_CENTRAL_AV_8512.bat` e escolha a opção de envio individual após confirmar que o backup está preservado e recuperável. O modo exige homologação, WhatsApp Web configurado, PostgreSQL local com role runtime e exatamente um telefone na allowlist. A faixa superior e o botao da conversa usam a mesma autorizacao efetiva do envio individual. Na interface, selecione a oferta previamente simulada da campanha e confirme o envio real pelo WhatsApp. Campanhas em lote e respostas automáticas permanecem bloqueadas. Se optar por iniciar sem envio individual, o recurso continua bloqueado.

Componentes: Ubuntu 26.04.1, PostgreSQL 18, Python 3.14, ambiente `.venv` e Ollama. Backend: `python -m venv .venv` e `pip install -e 'backend[dev]'`. Testes: `.venv/bin/pytest -q backend/tests`. Configure `CENTRAL_AV_ADMIN_TOKEN` e execute `CENTRAL_AV_ADMIN_TOKEN='segredo-local' .venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`. Migrações: `sudo -u central_comercial_av_migrations .venv/bin/alembic -c backend/alembic.ini upgrade head`.

Não versionar `.env`, modelos, logs ou backups. PostgreSQL e Ollama devem permanecer locais. Frontend: `cd frontend && npm install && npm run build`. O serviço `infra/systemd/central-comercial-av.service` exige `/etc/central-comercial-av/central.env` protegido, contendo ao menos `CENTRAL_AV_ADMIN_TOKEN`. Nginx está habilitado somente em loopback para o túnel SSH; não há porta pública nem alteração de firewall.

O arquivo operacional foi criado fora do repositório com permissão `640 root:central_comercial_av_app`; o segredo foi gerado no servidor e não é registrado no projeto. Para iniciar/parar: `sudo systemctl enable --now central-comercial-av nginx` e `sudo systemctl disable --now central-comercial-av nginx`. Nesta etapa ambos escutam apenas loopback e Nginx serve `frontend/dist` em `127.0.0.1:8080`.

Foi preparada, mas não instalada, a variante `infra/nginx/central-comercial-av.lan.conf.example`. Ela adiciona `<IP_SERVIDOR>:8080`, permite somente `127.0.0.1` e `<SUB_REDE_LAN>/24`, e preserva o proxy existente. A instalação exige backup, confirmação do firewall, `sudo nginx -t` e reload; o túnel SSH continua usando `127.0.0.1:8080`.

Após atualizações de código, reinicie somente a API com `sudo systemctl restart central-comercial-av` quando autorizado; valide `/health`, o proxy e depois execute `pytest`, Ruff e `npm run build`. O schema atual está na revisão `0003_autenticacao_usuarios`.

Para a Etapa 8, `0003_autenticacao_usuarios` foi aplicada após validação do backup e da revisão Alembic. O primeiro administrador foi criado pelo script interativo documentado no README. O token legado permanece ativo durante a transição e só deve ser removido após homologação completa.

## Autonomia administrativa controlada

O instalador assistido `infra/admin/install-controlled-sudo.sh` prepara a autonomia operacional do usuário `desenvolvedor`. Execute-o uma única vez como esse usuário e confirme digitando `INSTALAR_AUTONOMIA_CCAV`. Ele pede autenticação sudo para a instalação, preserva cópias dos arquivos já existentes e só conclui após `visudo -cf`, `visudo -c` e testes `sudo -n` autorizados e não autorizados. Os caminhos administrativos são compatíveis com este Ubuntu, incluindo `/usr/sbin/runuser`.

São instalados, como `root:root`, os wrappers `ccav-backup`, `ccav-diagnostics`, `ccav-preview-homologacao`, `ccav-db-counts`, `ccav-db-alembic` e `ccav-restart`. O `sudoers` concede `NOPASSWD` somente a esses caminhos, sem shell, Python, SQL arbitrário, acesso geral como `postgres`, reinício de outros serviços ou operações destrutivas. O backup é gravado em `/var/backups/central-comercial-av` em formato custom e validado com `pg_restore --list`.

O mecanismo de leitura cria a role PostgreSQL `central_comercial_av_readonly` como `NOLOGIN`, com `CONNECT`, `USAGE` e `SELECT` no schema `central_av`; os wrappers expõem apenas contagens e a revisão Alembic. A prévia de homologação permanece somente leitura. Para revogar, remova `/etc/sudoers.d/central-comercial-av-dev` e os seis wrappers em `/usr/local/sbin`, mantendo ou removendo as cópias `.before-<UTC>` conforme a política local; valide novamente com `visudo -c`. O instalador não modifica SSH, firewall, binds de rede ou autenticação da aplicação.

# Teste individual de envio WhatsApp
