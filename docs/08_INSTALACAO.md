# Instalação

Componentes: Ubuntu 26.04.1, PostgreSQL 18, Python 3.14, ambiente `.venv` e Ollama. Backend: `python -m venv .venv` e `pip install -e 'backend[dev]'`. Testes: `.venv/bin/pytest -q backend/tests`. Configure `CENTRAL_AV_ADMIN_TOKEN` e execute `CENTRAL_AV_ADMIN_TOKEN='segredo-local' .venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`. Migrações: `sudo -u central_comercial_av_migrations .venv/bin/alembic -c backend/alembic.ini upgrade head`.

Não versionar `.env`, modelos, logs ou backups. PostgreSQL e Ollama devem permanecer locais. Frontend: `cd frontend && npm install && npm run build`. O serviço `infra/systemd/central-comercial-av.service` exige `/etc/central-comercial-av/central.env` protegido, contendo ao menos `CENTRAL_AV_ADMIN_TOKEN`. Nginx está habilitado somente em loopback para o túnel SSH; não há porta pública nem alteração de firewall.

O arquivo operacional foi criado fora do repositório com permissão `640 root:central_comercial_av_app`; o segredo foi gerado no servidor e não é registrado no projeto. Para iniciar/parar: `sudo systemctl enable --now central-comercial-av nginx` e `sudo systemctl disable --now central-comercial-av nginx`. Nesta etapa ambos escutam apenas loopback e Nginx serve `frontend/dist` em `127.0.0.1:8080`.

Após atualizações de código, reinicie somente a API com `sudo systemctl restart central-comercial-av` quando autorizado; valide `/health`, o proxy e depois execute `pytest`, Ruff e `npm run build`. Não execute migrations nesta etapa: o schema continua na revisão `0002_homologacao_comercial`.

