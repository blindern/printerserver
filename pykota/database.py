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

import logging
import time
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


def connect():
    """Waits for the database, because CUPS gives up a job after a few failures."""
    address = Path("/etc/pykota/database").read_text().strip()
    while True:
        try:
            return psycopg.connect(address, connect_timeout=10)
        except psycopg.OperationalError as error:
            logging.error("Could not connect to the database, trying again: %s", error)
            time.sleep(5)


def is_billed(job_id, job_uuid):
    """Checks both, because the id is reused on a new server and clients can choose the UUID."""
    with connect() as db:
        return db.execute(
            "SELECT 1 FROM jobhistory WHERE action = 'ALLOW' AND jobid = %s AND strpos(options, %s) > 0",
            [job_id, job_uuid],
        ).fetchone()


def prepare_bill(username, queue):
    """Registers the user and the queue the first time someone prints."""
    with connect() as db:
        db.execute("INSERT INTO users (username, limitby) VALUES (%s, 'noquota') ON CONFLICT DO NOTHING", [username])
        bill = db.cursor(row_factory=dict_row).execute(
            """
            SELECT nextval('jobhistory_id_seq') AS id, users.id AS userid, printers.id AS printerid,
                coalesce(priceperpage, 0) AS price_per_page
            FROM users, printers
            WHERE username = %s AND printername = %s
            """,
            [username, queue],
        ).fetchone()
        if bill is None:
            raise LookupError(f"Queue {queue} is not in the printers table")
        db.execute(
            "INSERT INTO userpquota (userid, printerid) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            [bill["userid"], bill["printerid"]],
        )
    return bill


def save_bill(bill):
    """Retries until it is saved, because the pages are already printed.

    The id was reserved up front, so a retry never bills twice.
    """
    job = {column: value for column, value in bill.items() if column not in ("price_per_page", "printed_at")}
    job["jobdate"] = datetime.fromtimestamp(bill["printed_at"], UTC)
    job["jobprice"] = bill["jobsize"] * bill["price_per_page"]
    job["precomputedjobprice"] = bill["precomputedjobsize"] * bill["price_per_page"]
    query = f"""
        WITH job AS (
            INSERT INTO jobhistory ({", ".join(job)})
            VALUES ({", ".join(f"%({column})s" for column in job)})
            ON CONFLICT (id) DO NOTHING
            RETURNING userid, printerid, jobsize, jobprice
        ), quota AS (
            UPDATE userpquota
            SET pagecounter = pagecounter + jobsize, lifepagecounter = lifepagecounter + jobsize
            FROM job
            WHERE userpquota.userid = job.userid AND userpquota.printerid = job.printerid
        )
        UPDATE users SET balance = balance - jobprice FROM job WHERE users.id = job.userid
    """
    while True:
        try:
            with connect() as db:
                db.execute(query, job)
            return
        except psycopg.Error as error:
            logging.error("Could not save the bill, trying again: %s", error)
            time.sleep(5)
