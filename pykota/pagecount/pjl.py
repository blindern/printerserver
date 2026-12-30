# pkpgcounter : a generic Page Description Language parser
#
# (c) 2003-2019 Jerome Alet <alet@librelogiciel.com>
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

import re

COPIES = re.compile(rb"^@PJL\s+(SET|DEFAULT)\s+(COPIES|QTY)\s*=\s*(\d+)", re.IGNORECASE | re.MULTILINE)


def find_copies(pjl, current):
    """Returns the number of copies from here on. current is None at the start."""
    found = {(kind.upper(), name.upper()): int(value) for kind, name, value in COPIES.findall(pjl)}
    # COPIES repeats each page, QTY the whole job.
    for name in (b"COPIES", b"QTY"):
        if (b"SET", name) in found:
            return found[b"SET", name]
    if current is None:
        for name in (b"QTY", b"COPIES"):
            if (b"DEFAULT", name) in found:
                return found[b"DEFAULT", name]
    return current


def total_pages(pages, copies, pjl):
    """Adds up the copies of each page. pjl holds the commands seen before a page."""
    total, current = 0, None
    for page in range(pages):
        current = find_copies(pjl.get(page, b""), current)
        total += max(1 if current is None else current, copies.get(page, 1))
    return total
