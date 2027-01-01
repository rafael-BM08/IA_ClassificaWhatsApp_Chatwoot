#!/usr/bin/env bash
set -Eeuo pipefail

readonly SHARE='//<IP_DO_SERVIDOR_BACKUP>/base'
readonly DB='central_comercial_av'
readonly BACKUP_ROOT='/var/backups/central-comercial-av'
readonly MOUNT_DIR="$(mktemp -d /run/ccav-smb.XXXXXX)"
readonly WORK_DIR="$(mktemp -d /tmp/ccav-backup.XXXXXX)"
readonly PG_WORK_DIR="$WORK_DIR/postgres"
readonly UTC_NOW="$(date -u +%Y-%m-%d_%H%M%S)"
readonly REMOTE_NAME="Central_Comercial_AV/backups/$UTC_NOW"
mounted=0

cleanup() {
    local rc=$?
    set +e
    if (( mounted )); then umount "$MOUNT_DIR"; fi
    rm -rf -- "$MOUNT_DIR" "$WORK_DIR"
    exit "$rc"
}
trap cleanup EXIT INT TERM

[[ $(id -u) == 0 ]] || { echo 'execute com sudo /bin/bash' >&2; exit 1; }
for tool in mount.cifs sha256sum tar runuser pg_dump pg_restore pg_dumpall df; do
    command -v "$tool" >/dev/null || { echo "comando ausente: $tool" >&2; exit 1; }
done

umask 077

mount_error_311="$WORK_DIR/mount-3.1.1.err"
mount_error_30="$WORK_DIR/mount-3.0.err"
if ! mount -t cifs "$SHARE" "$MOUNT_DIR" -o 'guest,vers=3.1.1,seal,noserverino' 2>"$mount_error_311"; then
    if ! mount -t cifs "$SHARE" "$MOUNT_DIR" -o 'guest,vers=3.0,seal,noserverino' 2>"$mount_error_30"; then
        echo 'montagem SMB guest recusada ou indisponível; erro do mount.cifs:' >&2
        cat "$mount_error_311" >&2
        cat "$mount_error_30" >&2
        exit 1
    fi
fi
mounted=1
remote_root="$MOUNT_DIR/$REMOTE_NAME"
[[ -r "$MOUNT_DIR" && -x "$MOUNT_DIR" ]] || { echo 'compartilhamento não permite leitura' >&2; exit 1; }
write_probe="$MOUNT_DIR/.ccav-write-probe-$$"
printf 'Central Comercial AV SMB probe\n' > "$write_probe" || { echo 'compartilhamento não permite gravação' >&2; exit 1; }
rm -f -- "$write_probe"
df -Pk "$MOUNT_DIR"
for d in 01_Projeto_Desenvolvimento 02_Projeto_Operacional 03_PostgreSQL 04_Configuracoes_Servidor 05_Ollama_IA 06_Backups_Existentes 07_Inventario_Verificacao 08_Recuperacao; do
    mkdir -p "$remote_root/$d"
done
install -d -o postgres -g postgres -m 0700 "$PG_WORK_DIR"

archive_dir() {
    local output=$1
    shift
    tar --xattrs --acls --numeric-owner --sparse -C / -cpf "$output.partial" "$@"
    mv -f "$output.partial" "$output"
}

dump_file="$PG_WORK_DIR/$DB.dump"
runuser -u postgres -- pg_dump --format=custom --file="$dump_file" "$DB"
runuser -u postgres -- pg_restore --list "$dump_file" >/dev/null
runuser -u postgres -- pg_dumpall --globals-only > "$WORK_DIR/roles.sql"
cp "$dump_file" "$remote_root/03_PostgreSQL/$DB.dump.partial"
mv "$remote_root/03_PostgreSQL/$DB.dump.partial" "$remote_root/03_PostgreSQL/$DB.dump"
cp "$WORK_DIR/roles.sql" "$remote_root/03_PostgreSQL/roles.sql.partial"
mv "$remote_root/03_PostgreSQL/roles.sql.partial" "$remote_root/03_PostgreSQL/roles.sql"
cp "$remote_root/03_PostgreSQL/$DB.dump" "$PG_WORK_DIR/remote.dump"
chown postgres:postgres "$PG_WORK_DIR/remote.dump"
chmod 0600 "$PG_WORK_DIR/remote.dump"
runuser -u postgres -- pg_restore --list "$PG_WORK_DIR/remote.dump" >/dev/null

archive_dir "$remote_root/01_Projeto_Desenvolvimento/projeto-desenvolvimento.tar" home/desenvolvedor/central-comercial-av
archive_dir "$remote_root/02_Projeto_Operacional/projeto-operacional.tar" opt/central-comercial-av

config_list="$WORK_DIR/config-list"
for path in etc/central-comercial-av etc/systemd/system/central-comercial-av.service etc/nginx/sites-available etc/nginx/sites-enabled etc/postgresql etc/sudoers.d/central-comercial-av-dev usr/local/sbin/ccav-backup usr/local/sbin/ccav-db-alembic usr/local/sbin/ccav-db-counts usr/local/sbin/ccav-diagnostics usr/local/sbin/ccav-preview-homologacao usr/local/sbin/ccav-restart; do
    [[ -e "/$path" || -L "/$path" ]] && printf '%s\n' "$path" >> "$config_list"
done
archive_dir "$remote_root/04_Configuracoes_Servidor/configuracoes-servidor.tar" $(<"$config_list")
{
    uname -a
    python3 --version 2>&1 || true
    node --version 2>&1 || true
    psql --version 2>&1 || true
    ollama --version 2>&1 || true
    getent passwd central_comercial_av_app central_comercial_av_migrations desenvolvedor adminserver 2>/dev/null || true
    getent group central_comercial_av_app central_comercial_av_migrations 2>/dev/null || true
} > "$remote_root/04_Configuracoes_Servidor/VERSOES_AMBIENTE.txt"

for path in var/lib/ollama usr/share/ollama root/.ollama home/ollama/.ollama; do
    if [[ -e "/$path" || -L "/$path" ]]; then
        label=${path//\//_}
        archive_dir "$remote_root/05_Ollama_IA/ollama-$label.tar" "$path"
    fi
done
{ ollama list 2>&1 || true; find /var/lib/ollama /usr/share/ollama /root/.ollama /home/ollama/.ollama -type f -print 2>/dev/null || true; } > "$remote_root/05_Ollama_IA/inventario-ollama.txt"
if [[ -d "$BACKUP_ROOT" ]]; then archive_dir "$remote_root/06_Backups_Existentes/backups-postgresql.tar" var/backups/central-comercial-av; fi

cat > "$remote_root/08_Recuperacao/README_RESTAURACAO.md" <<'EOF'
# Restauração

Os projetos, configurações, dump PostgreSQL e roles são armazenados sem senha. Restrinja o acesso ao compartilhamento e valide SHA256 antes de restaurar.

Descriptografe em armazenamento protegido, restaure roles.sql e o dump customizado com pg_restore, extraia os projetos preservando ACLs/xattrs, reinstale o modelo Ollama, revise segredos e valide /health, login, Nginx e testes.

Proteja o compartilhamento e não publique tokens ou arquivos .env.
EOF
printf 'Banco: %s\nSchema: central_av\nDump validado previamente com pg_restore --list.\n' "$DB" > "$remote_root/08_Recuperacao/BANCO_POSTGRESQL.md"
printf 'Configurações sem senha em 04_Configuracoes_Servidor; restringir o acesso ao compartilhamento.\n' > "$remote_root/08_Recuperacao/SERVICOS_E_CONFIGURACOES.md"
printf 'Execução UTC: %s\nDestino: %s/%s\n' "$UTC_NOW" "$SHARE" "$REMOTE_NAME" > "$remote_root/08_Recuperacao/RELATORIO_BACKUP.md"
cp "$remote_root/08_Recuperacao/README_RESTAURACAO.md" "$remote_root/08_Recuperacao/INVENTARIO_COMPONENTES.md"

find "$remote_root" -type f -printf '%P\t%s\n' | sort > "$remote_root/07_Inventario_Verificacao/ARQUIVOS_E_TAMANHOS.tsv"
(cd "$remote_root" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum) > "$remote_root/07_Inventario_Verificacao/SHA256SUMS"
while read -r hash path; do
    [[ "$(sha256sum "$remote_root/$path" | awk '{print $1}')" == "$hash" ]] || { echo "SHA256 falhou: $path" >&2; exit 1; }
done < "$remote_root/07_Inventario_Verificacao/SHA256SUMS"
printf 'BACKUP_INTEGRAL_VALIDADO\n' > "$remote_root/07_Inventario_Verificacao/STATUS"
sync
echo "Backup integral validado em: $SHARE/$REMOTE_NAME"
