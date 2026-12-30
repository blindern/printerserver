# PyKota : Print Quotas for CUPS
#
# (c) 2003-2013 Jerome Alet <alet@librelogiciel.com>
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
# Rewritten in 2026 by Foreningen Blindern Studenterhjem.

"""Reads the state of the printer with SNMP (RFC 3805 and RFC 2790)."""

import logging
import subprocess
import time
from typing import NamedTuple

OIDS = [
    "1.3.6.1.2.1.43.10.2.1.4.1.1",  # prtMarkerLifeCount
    "1.3.6.1.2.1.25.3.5.1.1.1",  # hrPrinterStatus
    "1.3.6.1.2.1.25.3.2.1.5.1",  # hrDeviceStatus
    "1.3.6.1.2.1.25.3.5.1.2.1",  # hrPrinterDetectedErrorState
]

# hrPrinterStatus
OTHER, IDLE, PRINTING, WARMUP = 1, 3, 4, 5
# hrDeviceStatus
RUNNING, WARNING = 2, 3

# No paper, door open, jammed, offline, service requested, input tray missing,
# output tray missing, output full and input tray empty.
BLOCKING_ERRORS = 0x4FCC


class State(NamedTuple):
    counter: int
    status: int
    device: int
    errors: int

    @property
    def idle(self):
        # A sleeping printer reports "other".
        ready = self.status == IDLE or (self.status == OTHER and self.device in (RUNNING, WARNING))
        return ready and not self.errors & BLOCKING_ERRORS


class Printer:
    def __init__(self, host):
        self.host = host
        self.logged = None

    def poll(self):
        """Returns the state, or None if the printer doesn't answer."""
        result = subprocess.run(
            ["snmpget", "-v1", "-cpublic", "-Oqvex", self.host, *OIDS],
            capture_output=True,
            text=True,
        )
        try:
            counter, status, device, errors = result.stdout.splitlines()
            errors = bytes.fromhex(errors.strip('" '))[:2].ljust(2, b"\0")
            state = State(int(counter), int(status), int(device), int.from_bytes(errors))
            summary = f"status {status}, device status {device}, errors {errors.hex()}"
        except ValueError:
            state = None
            summary = f"no answer: {(result.stderr or result.stdout).strip()}"
        if summary != self.logged:
            logging.info("Printer: %s", summary)
            self.logged = summary
        return state

    def wait_until_idle(self):
        """Returns the page counter when the printer has been idle for three polls."""
        polls, counter = 0, None
        while True:
            state = self.poll()
            if state and state.idle:
                polls = polls + 1 if state.counter == counter else 1
                counter = state.counter
                if polls == 3:
                    return counter
            else:
                polls = 0
            time.sleep(1)

    def wait_until_printing(self, counter_before):
        """Gives up after a minute, because the printer can drop a job."""
        idle_since = time.monotonic()
        while True:
            state = self.poll()
            if state and (state.status in (PRINTING, WARMUP) or state.counter > counter_before):
                return
            if not (state and state.idle):
                idle_since = time.monotonic()
            elif time.monotonic() - idle_since > 60:
                logging.warning("The printer did not print the job")
                return
            time.sleep(1)
