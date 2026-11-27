#!/bin/sh
set -eu
umask 077
if [ -e .env ]; then echo ".env already exists; refusing overwrite"; exit 1; fi
printf 'Initial local password (8+ alphanumeric characters): ' >&2
stty -echo
trap 'stty echo' EXIT INT TERM
IFS= read -r password
stty echo
printf '\n' >&2
case "$password" in *[!a-zA-Z0-9]*|'') echo "Use alphanumeric password"; exit 1;; esac
[ "${#password}" -ge 8 ] || exit 1
mkdir -p secrets
if [ ! -e secrets/provider.key ]; then
  python3 -c 'import os,base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())' > secrets/provider.key
fi
printf 'POSTGRES_PASSWORD=%s\nDATABASE_URL=postgresql+psycopg://imagine:%s@db/imagine\nREDIS_URL=redis://redis:6379/0\nSTUDIO_PASSWORD=%s\n' "$password" "$password" "$password" > .env
printf 'STUDIO_BIND=0.0.0.0\nSTUDIO_PORT=17000\n' >> .env
echo "Local configuration created. Default HTTP port: 17000. Configure HTTPS before entering credentials over the internet."
