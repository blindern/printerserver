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

"""PCL 5.

Algorithm from pclcount
(c) 2003, by Eduardo Gielamo Oliveira & Rodolfo Broco Manin
published under the terms of the GNU General Public Licence v2.
"""

import re

from .pjl import total_pages

NUL, FORMFEED, ESCAPE, UPPER_HALF = 0x00, 0x0C, 0x1B, 0x80
INTERESTING = re.compile(rb"[\n\f\x1b\x80]")

# Sequences followed by binary data, with the letter that ends the data's length.
WITH_DATA = {b"&p": "X", b"*b": "VW"} | dict.fromkeys(
    [b"&b", b"&n", b"(s", b"(f", b")s", b"*c", b"*g", b"*i", b"*l", b"*m", b"*v", b"$b"], "W"
)
WITHOUT_DATA = [b"&l", b"&a", b"&u", b"*r", b"*o", b"*p", b"*t"]


def recognizes(start):
    return start.lstrip(b"\0").startswith(b"\x1b") or b"\x1b%-12345X" in start


def count_pages(document):
    return Parser(document.read()).count_pages()


class Parser:
    def __init__(self, data):
        self.data = data
        self.pos = 0
        self.pages = 0
        self.resets = 0
        self.backsides = 0
        self.orientations = 0
        self.media_sizes = 0
        self.default_sources = 0
        self.other_sources = 0
        self.uses_graphics = False
        self.in_hpgl = False
        self.lines_per_page = None
        self.lines = {}
        self.copies = {}
        self.pjl = {}
        self.seen = set()

    def count_pages(self):
        try:
            while match := INTERESTING.search(self.data, self.pos):
                self.pos = match.end()
                match match[0]:
                    case b"\n":
                        self.new_line()
                    case b"\f":
                        self.pages += not self.in_hpgl
                    case b"\x1b":
                        self.escape()
                    case b"\x80":
                        self.pos += 1
        except IndexError:
            pass  # The end, in the middle of a sequence.

        pages = self.adjusted_pages()
        for page in range(pages):
            if page not in self.seen:
                source = page - 1 if page - 1 in self.seen else 0
                self.copies[page] = self.copies.get(source, 1)
        return total_pages(pages, self.copies, self.pjl)

    def adjusted_pages(self):
        pages = self.pages
        if self.lines_per_page is not None:
            pages += 1  # The last page is not full.
        elif not self.uses_graphics:
            if self.resets % 2:
                if not pages and self.orientations < self.backsides:
                    pages = self.backsides
                elif self.orientations == pages + 1:
                    pages += 1
                elif pages > 1 and self.orientations == pages - 1:
                    pages -= 1
        elif pages > 1 and self.resets == 2 and not self.default_sources and self.other_sources == 1:
            pages -= 1
        return pages or self.default_sources or self.media_sizes or self.orientations or self.resets

    def new_line(self):
        if self.in_hpgl:
            return
        self.seen.add(self.pages)
        self.lines[self.pages] = self.lines.get(self.pages, 1) + 1
        if self.lines_per_page is not None and self.lines[self.pages] > self.lines_per_page:
            self.pages += 1

    def escape(self):
        kind = self.data[self.pos : self.pos + 1]
        self.pos += 1
        if kind == b"E":
            self.resets += 1
        elif kind == b"%":
            self.percent()
        elif kind in (b"&", b"*", b"(", b")", b"$"):
            sequence = kind + self.data[self.pos : self.pos + 1]
            self.pos += 1
            if sequence in WITH_DATA:
                self.skip_data(sequence)
            elif sequence in WITHOUT_DATA:
                self.parameters(sequence)

    def skip_data(self, sequence):
        while True:
            value, end = self.integer()
            if end is None or (value is None and sequence != b"*b"):
                return
            if end.upper() in WITH_DATA[sequence] and (end.isupper() or sequence == b"*b"):
                self.pos += max(value or 0, 0)

    def parameters(self, sequence):
        while True:
            value, end = self.integer()
            if value is None:
                if sequence == b"*r" and end in ("B", "C"):
                    self.uses_graphics = True
                return
            match sequence, end:
                case b"&l", "h" | "H":
                    self.seen.add(self.pages)
                    if value in (0, 7):  # Default and automatic
                        self.default_sources += 1
                    else:
                        self.other_sources += 1
                case b"&l", "a" | "A":
                    self.seen.add(self.pages)
                    self.media_sizes += 1
                case b"&l", "o" | "O":
                    self.seen.add(self.pages)
                    self.orientations += 1
                case b"&l", "m" | "M":
                    self.seen.add(self.pages)
                case b"&l", "X":
                    self.seen.add(self.pages)
                    self.copies[self.pages] = value
                case b"&l", "F":
                    self.lines_per_page = value
                case b"&a", "G":
                    self.seen.add(self.pages)
                    self.backsides += 1
                case b"*r", "A" if 0 <= value <= 3:
                    self.uses_graphics = True

    def percent(self):
        if self.data.startswith(b"-12345X", self.pos):
            self.pos += 7
            start, quotes = self.pos, 0
            while True:
                byte = self.data[self.pos]
                if byte in (FORMFEED, ESCAPE, NUL) or (byte >= UPPER_HALF and quotes % 2 == 0):
                    break
                quotes += byte == ord('"')
                self.pos += 1
            self.seen.add(self.pages)
            self.pjl[self.pages] = self.data[start : self.pos]
            return
        while True:
            _, end = self.integer()
            if end == "B":
                self.in_hpgl = True
                self.pos = self.data.find(b"\x1b", self.pos)
                if self.pos == -1:
                    raise IndexError
                return
            if end == "A":
                self.in_hpgl = False
                return
            if end is None:
                return

    def integer(self):
        """Returns a number, if there is one, and the letter after it."""
        sign, value = 1, None
        while True:
            byte = self.data[self.pos]
            if byte in (NUL, ESCAPE, FORMFEED, UPPER_HALF):
                return None, None
            self.pos += 1
            if byte == ord("-"):
                sign = -1
            elif ord("0") <= byte <= ord("9"):
                value = (value or 0) * 10 + byte - ord("0")
            else:
                return (None if value is None else sign * value), chr(byte)
