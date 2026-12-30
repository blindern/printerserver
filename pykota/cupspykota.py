#!/usr/bin/env python3
#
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

"""CUPS backend that passes jobs on to the real backend and bills the pages.

The device URI of a queue is cupspykota:<real device URI>. The printer's own
page counter, read before and after each job, decides what is billed.
"""

import fcntl
import hashlib
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from pykota import database
from pykota.pagecount import count_pages
from pykota.printer import Printer

UNFINISHED_BILL = Path("/var/spool/cups/unfinished-bill.json")


class LogFormatter(logging.Formatter):
    """CUPS reads the level from every line, and hides INFO and lines without a level."""

    def format(self, record):
        level = "NOTICE" if record.levelno == logging.INFO else record.levelname
        return "\n".join(f"{level}: {line}" for line in super().format(record).splitlines())


def estimate_pages(document):
    """Only for comparison with what the printer counted, so it may fail."""
    try:
        return count_pages(document)
    except Exception:
        logging.exception("Could not estimate the number of pages")
        return 0


def print_document(document, uri):
    backend = f"{os.environ['CUPS_SERVERBIN']}/backend/{urlsplit(uri).scheme}"
    # document.seek() can leave the file descriptor where it was.
    os.lseek(document.fileno(), 0, os.SEEK_SET)
    return subprocess.run(
        [uri, *sys.argv[1:]],
        executable=backend,
        stdin=document,
        env={**os.environ, "DEVICE_URI": uri},
        # CUPS talks to backends on file descriptors 3 and 4.
        close_fds=False,
    ).returncode


def start_bill(bill):
    """Saves the bill to disk, so that it survives if this process is killed."""
    temporary = UNFINISHED_BILL.with_suffix(".tmp")
    with temporary.open("w") as f:
        json.dump(bill, f)
        f.flush()
        os.fsync(f.fileno())
    temporary.replace(UNFINISHED_BILL)
    # Without this a power cut can undo the rename.
    directory = os.open(UNFINISHED_BILL.parent, os.O_RDONLY)
    os.fsync(directory)
    os.close(directory)


def finish_bill(printer, status=None):
    """Bills the pages since start_bill(). status is None if the job was killed."""
    bill = json.loads(UNFINISHED_BILL.read_text())
    counter_before = bill.pop("counter_before")
    estimate = bill["precomputedjobsize"]

    if not status:
        printer.wait_until_printing(counter_before)
    counter_after = printer.wait_until_idle()

    pages = counter_after - counter_before
    if pages < 0:
        logging.warning("The printer's page counter was reset, billing one page")
        pages = 1
    if status is None:
        # Others can have used the printer since the job was killed.
        pages = min(pages, estimate or pages)
        status = 0 if pages else 1
    if status != 0:
        logging.error("The job was not printed, not billing")
        pages = 0

    database.save_bill(
        bill | {"pagecounter": counter_after, "action": "ALLOW" if status == 0 else "PROBLEM", "jobsize": pages}
    )
    UNFINISHED_BILL.unlink()
    logging.info("Billed %s pages for job %s", pages, bill["jobid"])


def main():
    # CUPS runs backends without arguments to search for printers.
    if len(sys.argv) == 1:
        return 0

    # The title can hold bytes that are not UTF-8, which the database rejects.
    job_id, user, title, copies, options = (os.fsencode(arg).decode(errors="replace") for arg in sys.argv[1:6])
    filename = sys.argv[6] if len(sys.argv) > 6 else None
    copies = max(int(copies), 1)
    username = user.split("@")[0]
    queue = os.environ["PRINTER"].removesuffix("-biblionette")
    uri = os.environ["DEVICE_URI"].removeprefix("cupspykota:")
    printer = Printer(urlsplit(uri).hostname)

    if filename:
        document = open(filename, "rb")
    else:
        document = tempfile.TemporaryFile()
        shutil.copyfileobj(sys.stdin.buffer, document)
    size = document.seek(0, os.SEEK_END)
    if not size:
        logging.error("Nothing to print, a filter probably failed")
        return 0

    # The real backend makes the copies when it gets a file. Otherwise they are
    # already in the document.
    estimate = estimate_pages(document) * (copies if filename else 1)
    # A broken document can claim more pages than the database can store.
    estimate = min(estimate, 1_000_000)
    document.seek(0)
    md5sum = hashlib.file_digest(document, "md5").hexdigest()
    job_uuid = re.search(r"job-uuid=(\S+)", options)[1]
    hostname = re.search(r"job-originating-host-name=(\S+)", options)

    # All queues share one printer, and its counter must only cover this job.
    with open("/run/cups/queue.lock", "w") as queue_lock, open("/run/cups/printing.lock", "w") as printing_lock:
        fcntl.flock(queue_lock, fcntl.LOCK_EX)

        if UNFINISHED_BILL.exists():
            logging.warning("The previous job was killed, billing it first")
            finish_bill(printer)

        # CUPS starts a job again if its queue was paused or CUPS was stopped before
        # it noticed that the job was done.
        if database.is_billed(job_id, job_uuid):
            logging.info("Already printed and billed")
            return 0

        bill = database.prepare_bill(username, queue)
        counter_before = printer.wait_until_idle()

        # From here the job must be billed, also when it is cancelled. The container
        # waits for this lock before it stops.
        fcntl.flock(printing_lock, fcntl.LOCK_EX)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)

        start_bill(
            bill
            | {
                "counter_before": counter_before,
                "printed_at": time.time(),
                "jobid": job_id,
                "precomputedjobsize": estimate,
                "filename": filename,
                "title": title,
                "copies": copies,
                "options": options,
                "hostname": hostname and hostname[1],
                "jobsizebytes": size,
                "md5sum": md5sum,
            }
        )
        status = print_document(document, uri)
        finish_bill(printer, status)

    return status


if __name__ == "__main__":
    handler = logging.StreamHandler()
    handler.setFormatter(LogFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    try:
        sys.exit(main())
    except Exception:
        logging.exception("Printing failed, CUPS will try again")
        sys.exit(1)
