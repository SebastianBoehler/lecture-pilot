#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

if [ ! -f .env.local ]; then
  echo 'Copy .env.local.example to .env.local and set your provider key.' >&2
  exit 1
fi

stamp=node_modules/.lecturepilot-installed
if [ ! -x node_modules/.bin/vite ] || [ ! -f "$stamp" ] ||
   [ package-lock.json -nt "$stamp" ] || [ package.json -nt "$stamp" ] ||
   [ apps/web/package.json -nt "$stamp" ]; then
  npm ci
  touch "$stamp"
fi

index=apps/web/dist/index.html
if [ ! -f "$index" ] || [ "$stamp" -nt "$index" ] ||
   [ -n "$(find apps/web -name node_modules -prune -o -name dist -prune -o -type f -newer "$index" -print -quit)" ]; then
  npm run build
fi
exec uv run --project apps/api --locked lecturepilot serve "$@"
