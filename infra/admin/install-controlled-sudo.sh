#!/bin/bash
set -euo pipefail

readonly project_dir=/opt/central-comercial-av
readonly source_dir="$project_dir/infra/admin"
readonly sudoers_file=/etc/sudoers.d/central-comercial-av-dev
readonly backup_dir=/var/backups/central-comercial-av
readonly target_user=desenvolvedor
readonly readonly_role=central_comercial_av_readonly
readonly confirmation=INSTALAR_AUTONOMIA_CCAV

die() {
    echo "erro: $*" >&2
    exit 1
}

[[ $(id -un) == "$target_user" ]] || die "execute como $target_user"
[[ -d "$project_dir" ]] || die "projeto ausente: $project_dir"
[[ -x "$project_dir/.venv/bin/python" ]] || die "Python do projeto ausente: $project_dir/.venv/bin/python"
[[ -x "$source_dir/ccav-backup" ]] || die "wrappers administrativos ausentes em $source_dir"
command -v sudo >/dev/null || die "sudo não encontrado"

cat <<'PLAN'
Esta instalação concederá ao usuário desenvolvedor somente:
  /usr/local/sbin/ccav-backup
  /usr/local/sbin/ccav-diagnostics
  /usr/local/sbin/ccav-preview-homologacao
  /usr/local/sbin/ccav-db-counts
  /usr/local/sbin/ccav-db-alembic
  /usr/local/sbin/ccav-restart

Os wrappers serão root:root, não aceitarão argumentos e usarão caminhos fixos.
Será criada a role PostgreSQL central_comercial_av_readonly (NOLOGIN), com
SELECT apenas no schema central_av. Nenhum arquivo SSH, firewall ou porta será
alterado. Operações destrutivas continuarão fora do sudoers.

Arquivos sudoers e wrappers existentes serão preservados como cópias .before-<UTC>.
PLAN
read -r -p "Digite ${confirmation} para continuar: " answer
[[ $answer == "$confirmation" ]] || die "instalação cancelada"

sudo -v
sudo /usr/bin/env \
    CCAV_SOURCE_DIR="$source_dir" \
    CCAV_SUDOERS_FILE="$sudoers_file" \
    CCAV_BACKUP_DIR="$backup_dir" \
    CCAV_TARGET_USER="$target_user" \
    CCAV_READONLY_ROLE="$readonly_role" \
    /bin/bash -s <<'ROOT_INSTALL'
set -euo pipefail

backup_existing() {
    local path=$1
    if [[ -e "$path" ]]; then
        local backup="${path}.before-$(date -u +%Y%m%dT%H%M%SZ)"
        /usr/bin/cp -a -- "$path" "$backup"
        /usr/bin/chown root:root "$backup"
        /usr/bin/chmod 0600 "$backup"
        echo "backup preservado: $backup"
    fi
}

install -d -o root -g postgres -m 0750 "$CCAV_BACKUP_DIR"
for wrapper in ccav-backup ccav-diagnostics ccav-preview-homologacao ccav-db-counts ccav-db-alembic; do
    test -f "$CCAV_SOURCE_DIR/$wrapper"
    backup_existing "/usr/local/sbin/$wrapper"
    install -o root -g root -m 0755 "$CCAV_SOURCE_DIR/$wrapper" "/usr/local/sbin/$wrapper"
done

restart_wrapper=$(mktemp /tmp/ccav-restart.XXXXXX)
trap 'rm -f -- "$restart_wrapper"' EXIT
cat > "$restart_wrapper" <<'RESTART'
#!/bin/bash
set -euo pipefail
if (( $# != 0 )); then
    echo "uso: ccav-restart" >&2
    exit 64
fi
exec /usr/bin/systemctl restart central-comercial-av
RESTART
backup_existing /usr/local/sbin/ccav-restart
install -o root -g root -m 0755 "$restart_wrapper" /usr/local/sbin/ccav-restart
rm -f -- "$restart_wrapper"
trap - EXIT

/usr/sbin/runuser -u postgres -- /usr/bin/psql --dbname=central_comercial_av --variable=ON_ERROR_STOP=1 <<SQL
DO \$\$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$CCAV_READONLY_ROLE') THEN
        CREATE ROLE $CCAV_READONLY_ROLE NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
END
\$\$;
ALTER ROLE $CCAV_READONLY_ROLE NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
REVOKE ALL ON DATABASE central_comercial_av FROM $CCAV_READONLY_ROLE;
REVOKE ALL ON SCHEMA central_av FROM $CCAV_READONLY_ROLE;
GRANT CONNECT ON DATABASE central_comercial_av TO $CCAV_READONLY_ROLE;
GRANT USAGE ON SCHEMA central_av TO $CCAV_READONLY_ROLE;
GRANT SELECT ON ALL TABLES IN SCHEMA central_av TO $CCAV_READONLY_ROLE;
DO \$\$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'central_comercial_av_migrations') THEN
        EXECUTE 'ALTER DEFAULT PRIVILEGES FOR ROLE central_comercial_av_migrations IN SCHEMA central_av GRANT SELECT ON TABLES TO $CCAV_READONLY_ROLE';
    END IF;
END
\$\$;
SQL

backup_existing "$CCAV_SUDOERS_FILE"
cat > "$CCAV_SUDOERS_FILE" <<SUDOERS
# Central Comercial AV: permissões operacionais mínimas para $CCAV_TARGET_USER.
# Wrappers root-owned rejeitam argumentos e encapsulam todos os parâmetros.
Cmnd_Alias CCAV_CONTROLLED = \
    /usr/local/sbin/ccav-backup "", \
    /usr/local/sbin/ccav-diagnostics "", \
    /usr/local/sbin/ccav-preview-homologacao "", \
    /usr/local/sbin/ccav-db-counts "", \
    /usr/local/sbin/ccav-db-alembic "", \
    /usr/local/sbin/ccav-restart ""
$CCAV_TARGET_USER ALL=(root) NOPASSWD: CCAV_CONTROLLED
SUDOERS
chown root:root "$CCAV_SUDOERS_FILE"
chmod 0440 "$CCAV_SUDOERS_FILE"
/usr/sbin/visudo -cf "$CCAV_SUDOERS_FILE"
/usr/sbin/visudo -c

echo 'instalação privilegiada concluída'
ROOT_INSTALL

echo '== validação sudo -n: comandos autorizados =='
sudo -n /usr/local/sbin/ccav-db-alembic
sudo -n /usr/local/sbin/ccav-db-counts
sudo -n /usr/local/sbin/ccav-diagnostics >/dev/null
sudo -n /usr/local/sbin/ccav-preview-homologacao >/dev/null

echo '== validação sudo -n: comandos não autorizados =='
if sudo -n /bin/bash -c true >/dev/null 2>&1; then
    die 'falha: shell arbitrário foi autorizado'
fi
if sudo -n -u postgres /usr/bin/psql --dbname=central_comercial_av >/dev/null 2>&1; then
    die 'falha: acesso direto como postgres foi autorizado'
fi
if sudo -n /usr/bin/systemctl restart postgresql >/dev/null 2>&1; then
    die 'falha: reinício de PostgreSQL foi autorizado'
fi
if sudo -n /usr/local/sbin/ccav-restart extra >/dev/null 2>&1; then
    die 'falha: wrapper aceitou argumentos'
fi
echo 'testes negativos passaram'
echo 'Revogação: remova /etc/sudoers.d/central-comercial-av-dev e os seis wrappers de /usr/local/sbin; depois execute visudo -c.'
