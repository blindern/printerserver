#!/bin/bash
set -eu

make-queues

# Left behind if the container was killed.
rm -f /run/sssd.pid /run/cups/cupsd.pid

trap 'kill $(jobs -p); wait; exit 0' TERM INT

sssd -i --logger=stderr &
cupsd -f &

# Stop the container if either of them stops.
wait -n || true
echo "sssd or cupsd stopped unexpectedly" >&2
exit 1
