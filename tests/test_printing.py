import re
import subprocess
import tempfile
import time
import unittest

import pg

SERVER = "printerserver:631"

MIME_TYPES = {
    "pdfwrite": "application/pdf",
    "ps2write": "application/postscript",
    "ljet4": "application/octet-stream",
    "pxlcolor": "application/octet-stream",
}


def make_document(pages, device, printed_pages, pjl=b""):
    path = f"{tempfile.gettempdir()}/{pages}.{device}"
    subprocess.run(
        ["gs", "-q", "-dNOPAUSE", "-dBATCH", f"-sDEVICE={device}", "-sPAPERSIZE=a4", "-o", path]
        + ["-c", f"/Helvetica findfont 40 scalefont setfont {pages} {{50 400 moveto (hei) show showpage}} repeat"],
        check=True,
    )
    if device == "ps2write":
        with open(path, "r+b") as f:
            document = f.read()
            f.seek(0)
            # Windows drivers write the title in Latin-1.
            f.write(document.replace(b"\n", b"\n%%Title: (\xc5rsm\xf8te)\n", 1))
    if device in ("ljet4", "pxlcolor"):
        with open(path, "r+b") as f:
            document = f.read()
            f.seek(0)
            # The simulated printer can't read PCL, so tell it the page count.
            f.write(b"\x1b%%-12345X@PJL COMMENT PAGES %d\r\n" % printed_pages + pjl + document)
    return path


class PrintingTest(unittest.TestCase):
    def setUp(self):
        self.db = pg.DB("pykota", host="db", user="pykotaadmin", passwd="test")
        self.addCleanup(self.db.close)
        self.db.query("DELETE FROM jobhistory")
        self.db.query("DELETE FROM userpquota")
        self.db.query("DELETE FROM users")

    def submit(self, queue="beboer", login="beboer1:test", pages=1, copies=1, title="Test", requested_user=None, device="pdfwrite", printed_pages=None, pjl=b""):
        """Returns whether the print server accepted the job."""
        document = make_document(pages, device, printed_pages or pages, pjl)
        mime_type = MIME_TYPES[device]
        credentials = f"{login}@" if login else ""
        result = subprocess.run(
            ["ipptool", "-tv", "-f", document, "-d", f"format={mime_type}", "-d", f"title={title}", "-d", f"copies={copies}"]
            + ["-d", f"requested-user={requested_user or login.split(':')[0] or 'anonymous'}"]
            + [f"ipp://{credentials}{SERVER}/printers/{queue}", "print-job.test"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.output = result.stdout + result.stderr
        return result.returncode == 0

    def manage(self, login, queue, test_file, status="successful-ok", **variables):
        arguments = [argument for name, value in variables.items() for argument in ("-d", f"{name}={value}")]
        uri = f"ipp://{login}:test@{SERVER}/printers/{queue}"
        result = subprocess.run(["ipptool", "-tv", *arguments, uri, test_file], capture_output=True, text=True)
        # ipptool also succeeds when it sends nothing.
        self.assertIn(f"status-code = {status} ", result.stdout, result.stderr)
        return result.stdout

    def manage_last_job(self, operation, queue="beboer", purge="false", status="successful-ok"):
        job_id = re.findall(r"job-id \(integer\) = (\d+)", self.output)[-1]
        return self.manage("beboer1", queue, "manage-job.test", status, operation=operation, job=job_id, purge=purge)

    def wait_until_registered(self):
        """A job registers its user on the queue right before it is printed."""
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if self.db.query("SELECT 1 FROM userpquota").getresult():
                return
            time.sleep(0.2)
        self.fail("no job was started")

    def jobs(self):
        return self.db.query("""
            SELECT username, printername, jobsize, precomputedjobsize, copies, action
            FROM jobhistory
            JOIN users ON users.id = userid
            JOIN printers ON printers.id = printerid
            WHERE jobsize IS NOT NULL
            ORDER BY jobhistory.id
        """).getresult()

    def wait_for_jobs(self, count):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if len(self.jobs()) >= count:
                break
            time.sleep(0.5)
        return self.jobs()

    def assert_billed(self, *expected):
        self.assertEqual(self.wait_for_jobs(len(expected)), list(expected))

    def assert_printed_once(self, sizes):
        """Checks that the printer counted no other pages between the jobs."""
        jobs = self.db.query("SELECT jobsize, pagecounter FROM jobhistory ORDER BY id").getresult()
        self.assertEqual([size for size, _ in jobs], sizes)
        self.assertEqual(jobs[-1][1] - jobs[0][1], sum(sizes[1:]))

    def manage_queue(self, operation):
        self.manage("oppmann", "beboer", "manage-queue.test", operation=operation)

    def test_bills_the_logged_in_user(self):
        self.assertTrue(self.submit(), "job rejected")
        self.assert_billed(("beboer1", "beboer", 1, 1, 1, "ALLOW"))

    def test_bills_what_the_printer_counted_and_not_the_estimate(self):
        self.assertTrue(self.submit(pages=3, printed_pages=2, device="ljet4"), "job rejected")
        self.assert_billed(("beboer1", "beboer", 2, 3, 1, "ALLOW"))

    def test_registers_a_new_user_without_quota(self):
        self.assertTrue(self.submit(), "job rejected")
        self.wait_for_jobs(1)
        self.assertEqual(
            self.db.query("SELECT username, limitby FROM users").getresult(),
            [("beboer1", "noquota")],
        )

    def test_counts_pages_and_copies(self):
        self.assertTrue(self.submit(pages=3, copies=2), "job rejected")
        self.assert_billed(("beboer1", "beboer", 6, 6, 2, "ALLOW"))

    def test_counts_pages_in_postscript_from_windows_drivers(self):
        self.assertTrue(self.submit(pages=3, copies=2, device="ps2write"), "job rejected")
        self.assert_billed(("beboer1", "beboer", 6, 6, 2, "ALLOW"))

    def test_counts_pages_in_pcl_from_windows_drivers(self):
        for device in ("ljet4", "pxlcolor"):
            self.assertTrue(self.submit(pages=3, device=device), "job rejected")
        self.assert_billed(*[("beboer1", "beboer", 3, 3, 1, "ALLOW")] * 2)

    def test_bills_a_document_that_claims_absurdly_many_copies(self):
        self.assertTrue(self.submit(device="ljet4", pjl=b"@PJL SET COPIES=99999999999\r\n"), "job rejected")
        self.wait_for_jobs(1)
        self.assertEqual(self.db.query("SELECT jobsize FROM jobhistory").getresult(), [(1,)])

    def test_bills_biblionette_queue_to_the_main_queue(self):
        self.assertTrue(self.submit(queue="beboer-biblionette"), "job rejected")
        self.assert_billed(("beboer1", "beboer", 1, 1, 1, "ALLOW"))

    def test_bills_every_job_when_several_are_sent_at_once(self):
        for pages in (1, 2, 3):
            self.assertTrue(self.submit(pages=pages), "job rejected")
        self.assert_billed(*[("beboer1", "beboer", pages, pages, 1, "ALLOW") for pages in (1, 2, 3)])

    def test_updates_the_counters_and_the_balance(self):
        self.db.query("UPDATE printers SET priceperpage = 1 WHERE printername = 'beboer'")
        for pages in (1, 2):
            self.assertTrue(self.submit(pages=pages), "job rejected")
        self.wait_for_jobs(2)
        self.assertEqual(self.db.query("SELECT balance FROM users").getresult(), [(-3.0,)])
        self.assertEqual(
            self.db.query("SELECT pagecounter, lifepagecounter FROM userpquota").getresult(),
            [(3, 3)],
        )
        self.assertEqual(self.db.query("SELECT sum(jobprice) FROM jobhistory").getresult(), [(3.0,)])

    def test_bills_once_when_the_database_fails_after_printing(self):
        admin = pg.DB("pykota", host="db", user="postgres", passwd="test")
        self.addCleanup(admin.close)
        self.addCleanup(admin.query, "GRANT INSERT ON jobhistory TO pykotaadmin")
        self.assertTrue(self.submit(), "job rejected")
        self.wait_for_jobs(1)

        admin.query("REVOKE INSERT ON jobhistory FROM pykotaadmin")
        self.assertTrue(self.submit(), "job rejected")
        time.sleep(10)
        self.assertEqual(len(self.jobs()), 1)
        admin.query("GRANT INSERT ON jobhistory TO pykotaadmin")
        self.assertTrue(self.submit(), "job rejected")
        self.wait_for_jobs(3)
        self.assert_printed_once([1, 1, 1])

    def test_prints_and_bills_once_when_the_queue_is_paused_while_it_prints(self):
        self.assertTrue(self.submit(), "job rejected")
        self.wait_for_jobs(1)
        self.assertTrue(self.submit(pages=10), "job rejected")
        time.sleep(4)
        self.addCleanup(self.manage_queue, "Resume-Printer")
        self.manage_queue("Pause-Printer")
        self.wait_for_jobs(2)
        self.manage_queue("Resume-Printer")
        self.assertTrue(self.submit(), "job rejected")
        self.wait_for_jobs(3)
        self.assert_printed_once([1, 10, 1])

    def test_bills_a_job_that_is_cancelled_while_it_prints(self):
        self.assertTrue(self.submit(pages=20), "job rejected")
        self.wait_until_registered()
        time.sleep(5)
        self.manage_last_job("Cancel-Job")
        self.assert_billed(("beboer1", "beboer", 20, 20, 1, "ALLOW"))

    def test_bills_a_job_that_is_deleted_while_it_prints(self):
        self.assertTrue(self.submit(), "job rejected")
        self.wait_for_jobs(1)
        self.assertTrue(self.submit(pages=10), "job rejected")
        time.sleep(5)
        self.manage_last_job("Cancel-Job", purge="true")
        self.assertEqual(len(self.jobs()), 1, "billed before it was deleted")
        # A job that is only cancelled is still stopping.
        self.assertIn("= job-canceled-by-user\n", self.manage_last_job("Get-Job-Attributes"))
        self.assertTrue(self.submit(), "job rejected")
        self.wait_for_jobs(3)
        self.assert_printed_once([1, 10, 1])

    def test_refuses_to_print_a_job_again(self):
        self.assertTrue(self.submit(), "job rejected")
        self.wait_for_jobs(1)
        self.manage_last_job("Restart-Job", status="client-error-forbidden")

    def test_does_not_print_a_job_that_is_cancelled_while_it_waits(self):
        self.assertTrue(self.submit(pages=10), "job rejected")
        self.wait_until_registered()
        self.assertTrue(self.submit(queue="beboer-biblionette"), "job rejected")
        time.sleep(1)
        self.manage_last_job("Cancel-Job", "beboer-biblionette")
        self.assertTrue(self.submit(pages=2), "job rejected")
        self.assert_billed(("beboer1", "beboer", 10, 10, 1, "ALLOW"), ("beboer1", "beboer", 2, 2, 1, "ALLOW"))

    def test_records_norwegian_letters_in_the_title(self):
        self.assertTrue(self.submit(title="Årsmøte på Blindern"), "job rejected")
        self.assert_billed(("beboer1", "beboer", 1, 1, 1, "ALLOW"))
        self.assertEqual(self.db.query("SELECT title FROM jobhistory").getresult(), [("Årsmøte på Blindern",)])

    def test_records_where_the_job_came_from(self):
        self.assertTrue(self.submit(), "job rejected")
        self.assert_billed(("beboer1", "beboer", 1, 1, 1, "ALLOW"))
        self.assertNotIn(self.db.query("SELECT hostname FROM jobhistory").getresult(), [[(None,)], [("",)]])

    def test_bills_the_login_and_not_the_name_the_client_claims(self):
        self.assertTrue(self.submit(requested_user="oppmann"), "job rejected")
        self.assert_billed(("beboer1", "beboer", 1, 1, 1, "ALLOW"))

    def test_lpadmin_can_print_to_a_queue_with_no_other_groups(self):
        self.assertTrue(self.submit(queue="printeroppmann", login="oppmann:test"), "job rejected")
        self.assert_billed(("oppmann", "printeroppmann", 1, 1, 1, "ALLOW"))

    def test_rejects_wrong_password(self):
        self.assertFalse(self.submit(login="beboer1:wrong"), "job accepted")
        self.assertIn("client-error-not-authenticated", self.output)

    def test_rejects_missing_login(self):
        self.assertFalse(self.submit(login=""), "job accepted")
        self.assertIn("client-error-not-authenticated", self.output)

    def test_rejects_user_outside_the_groups_of_the_queue(self):
        self.assertFalse(self.submit(login="utflyttet1:test"), "job accepted")
        self.assertIn("client-error-not-authorized", self.output)
        self.assertFalse(self.submit(queue="uka"), "job accepted")
        self.assertIn("client-error-not-authorized", self.output)


if __name__ == "__main__":
    unittest.main()
