#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
umask 077
if [[ ! -f .env ]]; then
  printf 'GENESIS_ADMIN_TOKEN=%s\n' "$(python3 -c 'import secrets; print(secrets.token_hex(24))')" > .env
  printf 'DEEPSEEK_API_KEY=\n' >> .env
  chmod 600 .env
fi
# Parse without executing arbitrary shell content.
export GENESIS_ADMIN_TOKEN="$(sed -n 's/^GENESIS_ADMIN_TOKEN=//p' .env | head -n 1)"
export DEEPSEEK_API_KEY="$(sed -n 's/^DEEPSEEK_API_KEY=//p' .env | head -n 1)"
exec python3 genesis.py "$@"
