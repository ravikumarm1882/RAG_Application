#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
profile=${1:?development, staging or production}
action=${2:?install, upgrade, check, status, stop or rollback}
case "$profile" in
  development) DOCGEMS_ENV_FILE=deploy/development.env ;;
  staging|production) DOCGEMS_ENV_FILE="/etc/docgems/$profile/server.env" ;;
  *) exit 2 ;;
esac
export DOCGEMS_PROFILE="$profile" DOCGEMS_ENV_FILE
export DOCGEMS_IMAGE_TAG="$profile-current"
export DOCGEMS_SECRET_DIR="/etc/docgems/$profile/secrets"
export COMPOSE_PROJECT_NAME="docgems-$profile"
export COMPOSE_FILE=compose.yaml
if [ "$profile" != development ]; then
  if [ "${DOCGEMS_USE_VAULT:-no}" = yes ]; then
    export DOCGEMS_EXTRAS=api,local,vault
  else
    export COMPOSE_FILE=compose.yaml:compose.secrets.yaml
  fi
fi
if [ "${DOCGEMS_QDRANT_FILE:-no}" = yes ]; then
  export COMPOSE_FILE="$COMPOSE_FILE:compose.qdrant.yaml"
fi
dc() { docker compose --env-file /dev/null "$@"; }
current="docgems:$DOCGEMS_IMAGE_TAG"
previous="docgems:$profile-previous"
rollback() {
  docker image inspect "$previous" >/dev/null
  docker tag "$previous" "$current"
  dc up --no-build --force-recreate --wait --wait-timeout 150
}
dc config --quiet
case "$action" in
  install|upgrade)
    if [ "$action" = upgrade ]; then docker tag "$current" "$previous"; fi
    dc build --pull api
    if ! dc run --rm --no-deps api --check || ! dc up --no-build --wait --wait-timeout 150; then
      if [ "$action" = upgrade ]; then rollback; fi
      exit 1
    fi ;;
  rollback) rollback ;;
  vectors) shift 2; dc run --rm --no-deps --entrypoint python api -m rag_training.vector_migrate "$@" ;;
  check) dc run --rm --no-deps api --check ;;
  status) dc ps ;;
  stop) dc stop ;;
  *) exit 2 ;;
esac
