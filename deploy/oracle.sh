#!/bin/sh
# Dedicated Linux staging VM only. No production profile or cloud credentials.
set -eu
cd "$(dirname "$0")/.."
action=${1:-}
case "$action" in
  install|upgrade|verify|recover|rollback) ;;
  *) echo 'Usage: sh deploy/oracle.sh install|upgrade|verify|recover|rollback' >&2; exit 2 ;;
esac
mountpoint -q /mnt/docgems || { echo 'Mount the staging block volume first.' >&2; exit 1; }
data=/mnt/docgems/staging
[ ! -L "$data" ] || exit 1
if [ "$action" = install ] && [ ! -e "$data" ]; then
  install -d -m 700 -o 10001 -g 10001 "$data"
fi
[ "$(stat -c %u:%a "$data")" = 10001:700 ] || { echo 'Check staging directory owner and mode.' >&2; exit 1; }
export DOCGEMS_ORACLE_STAGING=yes
service() { sh deploy/service.sh staging "$@"; }
case "$action" in
  install|upgrade|rollback) service "$action" ;;
  verify) service check ;;
  recover)
    service check
    before=$(service container)
    [ -n "$before" ]
    nonce=$(cat /proc/sys/kernel/random/uuid)
    service probe write "$nonce"
    service recreate
    after=$(service container)
    [ -n "$after" ] && [ "$before" != "$after" ] || exit 1
    service probe read "$nonce"
    ;;
esac
service probe verify
echo 'Host checks passed. Run the external two-account staging test separately.'
