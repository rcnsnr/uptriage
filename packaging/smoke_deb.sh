#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 || ! $2 =~ ^(amd64|arm64)$ ]]; then
    echo "Usage: bash packaging/smoke_deb.sh PACKAGE_DIRECTORY amd64|arm64" >&2
    exit 2
fi

script_directory=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
artifact_directory=$(cd -- "$1" && pwd)
(cd -- "$artifact_directory" && sha256sum --check --strict SHA256SUMS)

docker build --file "$script_directory/smoke.Dockerfile" --tag uptriage-deb-smoke "$script_directory"
docker run --rm --network none --env UPTRIAGE_TEST_SANDBOX=1 \
    --mount "type=bind,src=$artifact_directory,dst=/artifacts,readonly" \
    --mount "type=bind,src=$script_directory/smoke_deb.py,dst=/smoke_deb.py,readonly" \
    uptriage-deb-smoke /bin/bash -euc '
        test -f /.dockerenv && test "$UPTRIAGE_TEST_SANDBOX" = 1
        test "$(dpkg --print-architecture)" = "$1"
        shopt -s nullglob
        packages=(/artifacts/uptriage_*_all.deb)
        test "${#packages[@]}" = 1
        dpkg -i "${packages[0]}"
        version=$(dpkg-query -W -f="\${Version}" uptriage)
        runuser -u nobody -- /usr/bin/python3 -I /smoke_deb.py "$version"
    ' uptriage-smoke "$2"
