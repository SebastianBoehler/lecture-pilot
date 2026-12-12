#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

if [ ! -f .env.local ]; then
  echo 'Copy .env.local.example to .env.local and set your model and provider key.' >&2
  exit 1
fi

export LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)"
compose() {
  docker compose --project-directory . --env-file .env.local -f deploy/compose.yml "$@"
}

workspace="$(compose config --environment | sed -n 's/^LECTUREPILOT_WORKSPACE_ROOT=//p')"
mkdir -p -- "${workspace:-.lecturepilot}"
compose up --build --wait
echo 'LecturePilot is running at http://127.0.0.1:5173'
