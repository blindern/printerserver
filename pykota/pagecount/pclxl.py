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

"""PCL XL, also known as PCL 6."""

import re

from .pjl import total_pages

HEADER = re.compile(rb"([()]) HP-PCL XL;")

# The size of values and arrays by their tag.
VALUES = {
    0xC0: 1, 0xC1: 2, 0xC2: 4, 0xC3: 2, 0xC4: 4, 0xC5: 4,
    0xD0: 2, 0xD1: 4, 0xD2: 8, 0xD3: 4, 0xD4: 8, 0xD5: 8,
    0xE0: 4, 0xE1: 8, 0xE2: 16, 0xE3: 8, 0xE4: 16, 0xE5: 16,
    0xF8: 1, 0xF9: 2,
}  # fmt: skip
ARRAYS = {0xC8: 1, 0xC9: 2, 0xCA: 4, 0xCB: 2, 0xCC: 4, 0xCD: 4}

# Undocumented attributes before the tag 0x46 in class 3.0, and how far back
# from them their value is.
X46_ATTRIBUTES = {0x91: 5, 0x92: 5, 0x93: 3, 0x94: 3, 0x95: 5, 0x96: 2, 0x97: 2, 0x98: 2}


def recognizes(start):
    return b"\x1b%-12345X" in start[:128] and HEADER.search(start) is not None


def count_pages(document):
    return Parser(document.read()).count_pages()


class Parser:
    def __init__(self, data):
        self.data = data
        self.pages = 0
        self.copies = {}
        self.pjl = {}
        self.set_byte_order(HEADER.search(data)[1])

    def set_byte_order(self, marker):
        self.byte_order = "big" if marker == b"(" else "little"

    def number(self, pos, size):
        if pos + size > len(self.data):
            raise IndexError
        return int.from_bytes(self.data[pos : pos + size], self.byte_order)

    def count_pages(self):
        pos = 0
        try:
            while True:
                tag = self.data[pos]
                pos += 1
                pos += VALUES[tag] if tag in VALUES else self.skip(tag, pos)
        except IndexError:
            pass  # The end
        return total_pages(self.pages, self.copies, self.pjl)

    def skip(self, tag, pos):
        """Handles a tag and returns the number of bytes that belong to it."""
        if tag in ARRAYS:
            size = VALUES.get(self.data[pos])
            if size not in (1, 2, 4):
                raise ValueError(f"Invalid array size at {pos:x}")
            return 1 + size + ARRAYS[tag] * self.number(pos + 1, size)
        match tag:
            case 0x1B:
                return self.escape(pos)
            case 0x28 | 0x29:
                self.set_byte_order(bytes([tag]))
                if self.data.startswith(b" HP-PCL XL;", pos):
                    return self.data.index(b"\n", pos) + 1 - pos
            case 0x31 if self.data[pos] == 0x90:
                return 5 + self.number(pos + 1, 4)
            case 0x43:  # BeginPage
                self.pages += 1
            case 0x44:  # EndPage, after the attribute PageCopies
                if self.data[pos - 3 : pos - 1] == b"\xf8\x31":
                    self.copies[self.pages - 1] = self.number(pos - 5, 2)
            case 0x46:
                return self.skip_x46(pos)
            case 0xFA:
                return 4 + self.number(pos, 4)
            case 0xFB:
                return 1 + self.data[pos]
        return 0

    def skip_x46(self, pos):
        pos -= 3
        while self.data[pos] == 0xF8 and (attribute := self.data[pos + 1]) in X46_ATTRIBUTES:
            pos -= X46_ATTRIBUTES[attribute]
            if attribute == 0x92:
                return self.number(pos + 1, VALUES[self.data[pos]])
        return 0

    def escape(self, pos):
        if not self.data.startswith(b"%-12345X", pos):
            return 0
        start = end = pos + 8
        quotes = 0
        while self.data[end] not in b"\x0c\x00\x1b" and (self.data[end] < 0x80 or quotes % 2):
            quotes += self.data[end] == ord('"')
            end += 1
        # Commands before the first page belong to it.
        self.pjl[self.pages] = self.pjl.get(self.pages, b"") + self.data[start:end]
        return end - pos
