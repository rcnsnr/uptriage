#!/bin/sh
set -eu
case "$0" in
    */*) tools_dir=${0%/*} ;;
    *) tools_dir=. ;;
esac
exec /usr/bin/python3 -B "$tools_dir/fixture_capture.py" "$@"
