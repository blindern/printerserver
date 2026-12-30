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

import io
import os
import subprocess


def recognizes(start):
    return (
        start.startswith((b"%!", b"\x04%!"))
        or b"%!PS-Adobe" in start
        or (b"\x1b%-12345X" in start[:128] and b"LANGUAGE=POSTSCRIPT" in start.upper().replace(b" ", b""))
    )


def count_pages(document):
    text = io.TextIOWrapper(document, encoding="latin1")
    try:
        pages, copies, reliable = count_from_comments(text)
    finally:
        text.detach()
    if reliable and pages:
        return pages
    # document.seek() can leave the file descriptor where it was.
    os.lseek(document.fileno(), 0, os.SEEK_SET)
    return max(pages, count_with_ghostscript(document) * copies)


def count_from_comments(lines):
    """Returns the pages with copies, the highest number of copies and whether to trust it."""
    pages = 0
    copies = {0: 1}
    pages_comment = 0
    previous_page = None
    previous_line = ""
    from_acrobat = False
    reliable = True

    def set_copies(value):
        if value.isdigit():
            copies[pages] = max(copies[pages], int(value))

    for line in lines:
        line = line.strip()
        match line.split():
            case ["%ADOPrintSettings:", *_]:
                from_acrobat = True
            case ["%%Pages:", number, *_] if number.isdigit():
                pages_comment = max(pages_comment, int(number))
            case (
                ["%%BeginNonPPDFeature:", "NumCopies", number, *_]
                | ["/#copies" | "%RBINumCopies:", number, *_]
                | ["1", "dict", "dup", "/NumCopies", number, *_]
                | ["{", "pop", "1", "dict", "dup", "/NumCopies", number, *_]
                | [number, "@copies", *_]
            ):
                set_copies(number)
            case ["%%Requirements:", "numcopies(", *_]:
                set_copies(line.split("(")[1].split(")")[0])
            case ["%%Page:" | "(%%[Page:", *_]:
                # Either "%%Page: x x" or "%%Page: (x-y) z".
                number = line.split("]")[0].split()[-1]
                # Copies from Microsoft Office repeat the page numbers.
                if number.isdigit() and (previous_page is None or int(number) > previous_page):
                    previous_page = int(number)
                    pages += 1
                    copies[pages] = copies[pages - 1]
            case ["%%BeginResource:", "procset", "pdf", *_] if not from_acrobat:
                reliable = False
            case _ if line.startswith("/languagelevel where{pop languagelevel}{1}ifelse 2 ge{1 dict dup/NumCopies"):
                set_copies(previous_line[2:])
        previous_line = line

    pages = pages or pages_comment
    total = sum(copies.get(page, copies.get(1, copies[0])) for page in range(1, pages + 1))
    return total, max(copies.values()), reliable


def count_with_ghostscript(document):
    result = subprocess.run(
        ["gs", "-q", "-dSAFER", "-dNOPAUSE", "-dBATCH", "-sDEVICE=bbox", "-"],
        stdin=document,
        capture_output=True,
        timeout=60,
    )
    return result.stderr.count(b"%%HiResBoundingBox:")
