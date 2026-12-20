#!/usr/bin/env bash
# Validate the packaged systemd units under their real hardening: systemd runs
# as PID 1 in a disposable container, the .deb is installed, and the scan
# service must succeed with ProtectSystem=strict while writes outside the
# allowed paths are refused. This is the runtime proof that static unit
# analysis (systemd-analyze verify) cannot give: ReadWritePaths entries for
# directories that do not exist abort the service before it even starts.
#
# Usage: bash packaging/smoke_systemd.sh PATH/TO/uptriage_*_all.deb
#
# The container is privileged because systemd as PID 1 needs cgroup delegation
# that only privileged containers reliably receive across Docker versions; the
# container is disposable, has no network, and is removed afterwards.
set -euo pipefail

if [[ $# != 1 || ! -f $1 ]]; then
    echo "Usage: bash packaging/smoke_systemd.sh PATH/TO/uptriage_*_all.deb" >&2
    exit 2
fi

package=$(cd -- "$(dirname -- "$1")" && pwd)/$(basename -- "$1")
script_directory=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
image=uptriage-systemd-smoke
container=uptriage-systemd-smoke

docker build --quiet --file "$script_directory/systemd-smoke.Dockerfile" --tag "$image" "$script_directory" >/dev/null
docker rm -f "$container" >/dev/null 2>&1 || true
cleanup() {
    docker rm -f "$container" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker run -d --name "$container" \
    --privileged --network none \
    --tmpfs /run --tmpfs /run/lock \
    "$image" >/dev/null

echo "waiting for systemd inside the container..."
for _ in $(seq 1 30); do
    state=$(docker exec "$container" systemctl is-system-running 2>/dev/null || true)
    case $state in
        running|degraded) break ;;
        *) sleep 1 ;;
    esac
done
if [[ ${state:-} != running && ${state:-} != degraded ]]; then
    echo "systemd did not reach a running state (last: ${state:-none})" >&2
    exit 1
fi

docker cp "$package" "$container:/tmp/uptriage.deb"
docker exec "$container" /bin/bash -euc '
    dpkg -i /tmp/uptriage.deb >/dev/null
    systemctl daemon-reload

    systemctl start uptriage-scan.service
    test -s /var/lib/uptriage/state.json || test -s /var/lib/uptriage/motd.txt

    # Negative control: the same hardening must refuse writes elsewhere.
    cat > /etc/systemd/system/strictprobe.service <<UNIT
[Service]
Type=oneshot
ExecStart=/bin/sh -c "touch /etc/evil-write-test"
ProtectSystem=strict
StateDirectory=uptriage
ReadWritePaths=/var/lib/apt/lists /var/cache/apt
UNIT
    systemctl daemon-reload
    if systemctl start strictprobe.service 2>/dev/null; then
        echo "strictprobe unexpectedly succeeded" >&2
        exit 1
    fi
    test ! -e /etc/evil-write-test

    # Positive control: the APT paths and the state directory stay writable.
    cat > /etc/systemd/system/writeprobe.service <<UNIT
[Service]
Type=oneshot
ExecStart=/bin/sh -c "touch /var/lib/apt/lists/write-test /var/lib/uptriage/write-test"
ProtectSystem=strict
StateDirectory=uptriage
ReadWritePaths=/var/lib/apt/lists /var/cache/apt
UNIT
    systemctl daemon-reload
    systemctl start writeprobe.service
    rm -f /var/lib/apt/lists/write-test /var/lib/uptriage/write-test
'

echo "PASS: uptriage-scan.service runs under ProtectSystem=strict and the sandbox is enforced"
