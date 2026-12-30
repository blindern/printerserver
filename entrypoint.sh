#!/bin/bash
set -eu

make-queues

# Left behind if the container was killed.
rm -f /run/sssd.pid /run/cups/cupsd.pid

stop() {
  # A job that is being printed holds this lock until it is billed. CUPS kills
  # the backends when it stops, and starts the jobs that were waiting again later.
  flock /run/cups/printing.lock kill $(jobs -p)
  wait
  exit 0
}
trap stop TERM INT

sssd -i --logger=stderr &
cupsd -f &

# Stop the container if either of them stops.
wait -n || true
echo "sssd or cupsd stopped unexpectedly" >&2
exit 1
