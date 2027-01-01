#!/usr/bin/env bash
set -euo pipefail

# Publica somente a limpeza administrativa. Execute como adminserver.
# Não chama o endpoint POST da limpeza e não altera sudoers, SSH, Nginx ou PostgreSQL.
source_root=/home/desenvolvedor/central-comercial-av
target_root=/opt/central-comercial-av
env_file=/etc/central-comercial-av/central.env
expected_backup=/var/backups/central-comercial-av/central_comercial_av_20261113T184953Z.dump
lock_file=/tmp/central-comercial-av-publish.lock
stage=$(mktemp -d /tmp/central-comercial-av-publish.XXXXXX)
published=0

declare -A expected=(
  [AGENTS.md]=c8dfb61328349a50a52c0a55c6b413256c30fc50a263cab4b3b26f6364fcc328
  [CHANGELOG.md]=9ffd34d1cb17ed77ff1d9cea8907545e94219fb6f30632733237e9cf5f72df42
  [README.md]=2597c9ab13a1a4c14702bb2a437eb2e79aff5fdf235cc9d6cc7e72618107656d
  [backend/app/api/routes.py]=8c23e4dab355cae5a34e8bf358db98c77df3ff19e2549b4bffefecf3bcb01ba5
  [backend/app/api/security.py]=1190b57c7bb76ee1d68988af5cdb8a5c0b37b5e920da9d42e4b9f2cf41c7521d
  [backend/app/config.py]=bcb2fb17433cd2c66fdf802f15f08fe4335cfa92ffb198153c9a74c4ee740f35
  [backend/tests/test_campaign_details_http.py]=c46f21d5346a7dce3fe3d61b8f4e8f7aec4c5fef3fe00cca600f36f7c610e3aa
  [docs/03_BANCO_DE_DADOS.md]=4a3112191073c607689354d75bffbd09eaad7b8dbf792ed9a6d16b75c02142bc
  [docs/09_OPERACAO_MANUTENCAO.md]=aeb0b0a35cd9cbf418e418620fe5c7b95053c6d1dcd7e8aac29782fedd07124d
  [docs/11_TESTES_VALIDACOES.md]=02db46c2a232934cd8bbd9d0ae1dbb7866c72e7509877fda4a2dc9c6d60e980d
  [frontend/src/features/configuracoes/ConfiguracoesPage.tsx]=2e5c93386dde3cfe93809d3ce7194815219ba751a1b8f729aebe1df7924765b2
  [frontend/src/services/api.ts]=a0e01b7855b6f1cb87044466bf5023008b23977fbbae511ebc3d8afef6fa0cfb
  [frontend/src/types/api.ts]=92acfb6f9725c8bec439bf9674094d8cf2a5228732c2e5c15776ecbe496784ab
)
declare -A source_hash=(
  [AGENTS.md]=c8dfb61328349a50a52c0a55c6b413256c30fc50a263cab4b3b26f6364fcc328
  [CHANGELOG.md]=9ffd34d1cb17ed77ff1d9cea8907545e94219fb6f30632733237e9cf5f72df42
  [README.md]=2597c9ab13a1a4c14702bb2a437eb2e79aff5fdf235cc9d6cc7e72618107656d
  [backend/app/api/routes.py]=8c23e4dab355cae5a34e8bf358db98c77df3ff19e2549b4bffefecf3bcb01ba5
  [backend/app/api/security.py]=1190b57c7bb76ee1d68988af5cdb8a5c0b37b5e920da9d42e4b9f2cf41c7521d
  [backend/app/config.py]=bcb2fb17433cd2c66fdf802f15f08fe4335cfa92ffb198153c9a74c4ee740f35
  [backend/tests/test_campaign_details_http.py]=c46f21d5346a7dce3fe3d61b8f4e8f7aec4c5fef3fe00cca600f36f7c610e3aa
  [docs/03_BANCO_DE_DADOS.md]=4a3112191073c607689354d75bffbd09eaad7b8dbf792ed9a6d16b75c02142bc
  [docs/09_OPERACAO_MANUTENCAO.md]=aeb0b0a35cd9cbf418e418620fe5c7b95053c6d1dcd7e8aac29782fedd07124d
  [docs/11_TESTES_VALIDACOES.md]=02db46c2a232934cd8bbd9d0ae1dbb7866c72e7509877fda4a2dc9c6d60e980d
  [frontend/src/features/configuracoes/ConfiguracoesPage.tsx]=2e5c93386dde3cfe93809d3ce7194815219ba751a1b8f729aebe1df7924765b2
  [frontend/src/services/api.ts]=a0e01b7855b6f1cb87044466bf5023008b23977fbbae511ebc3d8afef6fa0cfb
  [frontend/src/types/api.ts]=92acfb6f9725c8bec439bf9674094d8cf2a5228732c2e5c15776ecbe496784ab
)
new_files=(backend/app/schemas/maintenance.py backend/app/services/maintenance.py backend/tests/test_maintenance_cleanup.py docs/SECURITY.md)
declare -A new_hash=(
  [backend/app/schemas/maintenance.py]=cb9cc1b21486d3e25e525f977a5a3b2029e0a0cb5747f96abb3ca5677b2e4bac
  [backend/app/services/maintenance.py]=ac86b545f90a88dcfc874e1b80e192bfcf6503891f2fae506f4941f922e92d21
  [backend/tests/test_maintenance_cleanup.py]=b72d3c11f5647ac02534077e8cacebf15efa409d7bce7863a0e731f8f77c7604
  [docs/SECURITY.md]=0d051ef44d4ae6811727878c3923be5d5217d705a7dcaad9ea965fd005d51f06
)
declare -A previous_new_hash=(
  [backend/app/schemas/maintenance.py]=bb3d1963b69cb9a3d7b914b085158d00186fbfdcc8ad4767948de46cfe20a2d0
  [backend/app/services/maintenance.py]=50f64d32a3d52763b8404e9429009a310445c647f7c8c8e0dcb2b51115314d40
  [backend/tests/test_maintenance_cleanup.py]=3e9277286b747cf4547be3f4c20aa7a9a49897ad16318033b299d5f15073cb68
  [docs/SECURITY.md]=3102079e174a5ea3d2345c391468f1aea7bd6a8fae4077cc5602368f6a30cf74
)
declare -A previous_expected=(
  [AGENTS.md]=c8dfb61328349a50a52c0a55c6b413256c30fc50a263cab4b3b26f6364fcc328
  [CHANGELOG.md]=9ffd34d1cb17ed77ff1d9cea8907545e94219fb6f30632733237e9cf5f72df42
  [README.md]=2597c9ab13a1a4c14702bb2a437eb2e79aff5fdf235cc9d6cc7e72618107656d
  [backend/app/api/routes.py]=ff67b76fac69ea5a8ff2e13af81286c537de7c909b5694cfcc9982f1474331d1
  [backend/app/api/security.py]=1190b57c7bb76ee1d68988af5cdb8a5c0b37b5e920da9d42e4b9f2cf41c7521d
  [backend/app/config.py]=bcb2fb17433cd2c66fdf802f15f08fe4335cfa92ffb198153c9a74c4ee740f35
  [backend/tests/test_campaign_details_http.py]=c46f21d5346a7dce3fe3d61b8f4e8f7aec4c5fef3fe00cca600f36f7c610e3aa
  [docs/03_BANCO_DE_DADOS.md]=4a3112191073c607689354d75bffbd09eaad7b8dbf792ed9a6d16b75c02142bc
  [docs/09_OPERACAO_MANUTENCAO.md]=aeb0b0a35cd9cbf418e418620fe5c7b95053c6d1dcd7e8aac29782fedd07124d
  [docs/11_TESTES_VALIDACOES.md]=02db46c2a232934cd8bbd9d0ae1dbb7866c72e7509877fda4a2dc9c6d60e980d
  [frontend/src/features/configuracoes/ConfiguracoesPage.tsx]=2e5c93386dde3cfe93809d3ce7194815219ba751a1b8f729aebe1df7924765b2
  [frontend/src/services/api.ts]=a0e01b7855b6f1cb87044466bf5023008b23977fbbae511ebc3d8afef6fa0cfb
  [frontend/src/types/api.ts]=92acfb6f9725c8bec439bf9674094d8cf2a5228732c2e5c15776ecbe496784ab
)

rollback() {
  local rc=$?
  if (( rc != 0 && published == 1 )); then
    echo "falha; restaurando snapshot da publicação" >&2
    for path in "${!expected[@]}"; do
      sudo -n install -D -o desenvolvedor -g desenvolvedor -m 0644 "$stage/old/$path" "$target_root/$path" || true
    done
    for path in "${new_files[@]}"; do
      if [[ -e "$stage/old/$path" ]]; then
        sudo -n install -D -o desenvolvedor -g desenvolvedor -m 0644 "$stage/old/$path" "$target_root/$path" || true
      else
        sudo -n rm -f -- "$target_root/$path" || true
      fi
    done
    sudo -n install -D -o root -g root -m 0640 "$stage/old-central.env" "$env_file" || true
    sudo -n /usr/local/sbin/ccav-restart || true
  fi
  rm -rf -- "$stage"
  exit "$rc"
}
trap rollback EXIT

exec 9>"$lock_file"
flock -n 9 || { echo "já existe uma publicação em andamento" >&2; exit 1; }
[[ -d "$source_root" && -d "$target_root" ]] || { echo "origem ou destino ausente" >&2; exit 1; }
sudo -n test -f "$env_file"
sudo -n grep -qx 'CENTRAL_AV_ENVIRONMENT=homologacao' "$env_file" || { echo "ambiente não é homologacao; publicação abortada" >&2; exit 1; }
sudo -n install -d -o central_comercial_av_app -g central_comercial_av_app -m 0700 /var/lib/central-comercial-av/backups
sudo -n -u postgres /usr/bin/pg_restore --list "$expected_backup" >/dev/null

for path in "${!expected[@]}"; do
  [[ ! -L "$source_root/$path" && -f "$source_root/$path" ]] || { echo "origem inválida: $path" >&2; exit 1; }
  [[ ! -L "$target_root/$path" ]] || { echo "destino é symlink: $path; publicação abortada" >&2; exit 1; }
  [[ "$(sha256sum "$source_root/$path" | awk '{print $1}')" == "${source_hash[$path]}" ]] || { echo "hash da origem divergiu: $path" >&2; exit 1; }
  destination_hash=$(sha256sum "$target_root/$path" | awk '{print $1}')
  [[ "$destination_hash" == "${expected[$path]}" || "$destination_hash" == "${previous_expected[$path]:-}" ]] || { echo "destino mudou: $path; publicação abortada" >&2; exit 1; }
done
for path in "${new_files[@]}"; do
  [[ ! -L "$source_root/$path" && -f "$source_root/$path" ]] || { echo "novo arquivo inválido: $path" >&2; exit 1; }
  [[ "$(sha256sum "$source_root/$path" | awk '{print $1}')" == "${new_hash[$path]}" ]] || { echo "hash do novo arquivo divergiu: $path" >&2; exit 1; }
  if [[ -e "$target_root/$path" ]]; then
    destination_hash=$(sha256sum "$target_root/$path" | awk '{print $1}')
    [[ ! -L "$target_root/$path" && ( "$destination_hash" == "${previous_new_hash[$path]}" || "$destination_hash" == "${new_hash[$path]}" ) ]] || { echo "novo destino já possui conteúdo diferente: $path" >&2; exit 1; }
  fi
done

install -d -m 0700 "$stage/old"
sudo -n cp -a -- "$env_file" "$stage/old-central.env"
for path in "${!expected[@]}"; do
  mkdir -p "$stage/old/$(dirname "$path")"
  sudo -n cp -a -- "$target_root/$path" "$stage/old/$path"
done
for path in "${new_files[@]}"; do
  if [[ -e "$target_root/$path" ]]; then
    mkdir -p "$stage/old/$(dirname "$path")"
    sudo -n cp -a -- "$target_root/$path" "$stage/old/$path"
  fi
done

published=1
for path in "${!expected[@]}"; do
  if [[ "$(sha256sum "$source_root/$path" | awk '{print $1}')" != "$(sha256sum "$target_root/$path" | awk '{print $1}')" ]]; then
    sudo -n install -D -o desenvolvedor -g desenvolvedor -m 0644 "$source_root/$path" "$target_root/$path"
  fi
done
for path in "${new_files[@]}"; do
  if [[ ! -e "$target_root/$path" || "$(sha256sum "$source_root/$path" | awk '{print $1}')" != "$(sha256sum "$target_root/$path" | awk '{print $1}')" ]]; then
    sudo -n install -D -o desenvolvedor -g desenvolvedor -m 0644 "$source_root/$path" "$target_root/$path"
  fi
done

cd "$target_root"
PYTHONPATH=backend .venv/bin/ruff check backend/app backend/tests
PYTHONPATH=backend .venv/bin/python -m compileall -q backend/app backend/scripts
PYTHONPATH=backend .venv/bin/pytest -q backend/tests
cd frontend
npm run build
cd ..

sudo -n /bin/sh -c '
  env_file=/etc/central-comercial-av/central.env
  if grep -q "^CENTRAL_AV_HOMOLOGATION_CLEANUP_ENABLED=" "$env_file"; then
    sed -i "s/^CENTRAL_AV_HOMOLOGATION_CLEANUP_ENABLED=.*/CENTRAL_AV_HOMOLOGATION_CLEANUP_ENABLED=true/" "$env_file"
  else
    printf "%s\\n" "CENTRAL_AV_HOMOLOGATION_CLEANUP_ENABLED=true" >> "$env_file"
  fi
  if ! grep -q "^CENTRAL_AV_HOMOLOGATION_BACKUP_DIRECTORY=" "$env_file"; then
    printf "%s\\n" "CENTRAL_AV_HOMOLOGATION_BACKUP_DIRECTORY=/var/lib/central-comercial-av/backups" >> "$env_file"
  fi
'

sudo -n /usr/local/sbin/ccav-restart
health_ready=0
for attempt in $(seq 1 30); do
  if curl -fsS --max-time 2 http://127.0.0.1:8000/health >/dev/null; then
    health_ready=1
    break
  fi
  sleep 1
done
[[ "$health_ready" == 1 ]] || { echo "backend não respondeu ao /health após 30 tentativas" >&2; exit 1; }
if curl -fsS http://127.0.0.1:8000/api/admin/maintenance/homologation >/dev/null 2>&1; then
  echo "falha: endpoint respondeu sem sessão" >&2
  exit 1
fi
echo "publicação concluída; limpeza real não executada"
