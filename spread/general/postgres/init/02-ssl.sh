#!/usr/bin/env bash
# Executed by the postgres image entrypoint during initial database setup.
# Enables TLS and requires SSL for all remote container connections.
set -euo pipefail

cp /tls/server.crt "$PGDATA/server.crt"
cp /tls/server.key "$PGDATA/server.key"
chmod 600 "$PGDATA/server.key"

cat >> "$PGDATA/postgresql.conf" <<'EOF'
ssl = on
ssl_cert_file = 'server.crt'
ssl_key_file = 'server.key'
EOF

sed -i 's/^host all all all /hostssl all all all /' "$PGDATA/pg_hba.conf"
