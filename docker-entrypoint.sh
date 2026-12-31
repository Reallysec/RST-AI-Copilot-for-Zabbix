#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# Drop the gateway to an unprivileged uid before starting uvicorn.
#
# Not `USER rst` in the Dockerfile: the volumes and ./state/machine-id of existing
# installs belong to root (older images ran as root), and an online upgrade does not run
# deploy.sh. So start as root, hand the files over, then drop. When that is not possible,
# stay root and say so: a running gateway matters more.
set -e

RST_UID=10001
RST_GID=10001

# Only the server is dropped. Other commands keep the user they were started with:
# scripts/backup.sh and restore.sh run `tar` / `sh` in this image on root-owned files.
case " $* " in
    *" uvicorn "*) ;;
    *) exec "$@" ;;
esac
[ "$(id -u)" = "0" ] || exec "$@"          # compose already pinned a uid

as_rst() { setpriv --reuid="$RST_UID" --regid="$RST_GID" --init-groups "$@"; }

# Every file is checked, not only the top directory: going back to an older release leaves
# root-owned files inside a directory that is already ours. The updater's directory exists
# only where the host updater is installed, so it is never created here.
mkdir -p /app/state /app/eval 2>/dev/null || true
for d in /app/state /app/eval /app/release /var/lib/rst-zabbix/updater/spool; do
    [ -d "$d" ] || continue
    find "$d" ! -user "$RST_UID" -exec chown -h "$RST_UID:$RST_GID" {} + 2>/dev/null || true
done

# The license is bound to the machine id, and ./state/machine-id is 0600 root on the host.
# Same files, same order as _linux_machine_id() in backend/ee/rstlic_client.py: if the
# gateway user would read another value than root did, the activation would be lost.
machine_id() {
    # shellcheck disable=SC2016
    "$@" sh -c 'for f in /etc/machine-id /var/lib/dbus/machine-id /sys/class/dmi/id/product_uuid \
        /sys/devices/virtual/dmi/id/product_uuid; do
        v=$(cat "$f" 2>/dev/null | tr -d "[:space:]"); [ -z "$v" ] || { echo "$v"; break; }; done'
}
want=$(machine_id env)
if [ "$(machine_id as_rst)" != "$want" ]; then
    mkdir -p /var/lib/dbus 2>/dev/null || true
    rm -f /var/lib/dbus/machine-id 2>/dev/null || true
    (umask 077; echo "$want" > /var/lib/dbus/machine-id) 2>/dev/null || true
    chown "$RST_UID:$RST_GID" /var/lib/dbus/machine-id 2>/dev/null || true
fi

if ! as_rst test -w /app/state 2>/dev/null; then
    echo "WARNING: /app/state is not writable by uid $RST_UID, the gateway keeps running as root." >&2
elif [ "$(machine_id as_rst)" != "$want" ]; then
    echo "WARNING: uid $RST_UID cannot read the machine id, the gateway keeps running as root." >&2
else
    exec setpriv --reuid="$RST_UID" --regid="$RST_GID" --init-groups "$@"
fi
exec "$@"
