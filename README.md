# printerserver

The print server at Blindern Studenterhjem: CUPS with PyKota, in one Docker image.

- CUPS receives the jobs. Users log in with their FBS account, and each queue is
  open to certain LDAP groups ([config/queues.txt](config/queues.txt)).
- PyKota counts the pages and writes each job to the `pykota` database.
  [intern](https://github.com/blindern/intern) reads that database to show usage
  and make invoices, so table and queue names can't change here alone.

`pykota/`, `pkipplib/` and `pkpgcounter/` were imported with full history from
their own repos, which were forks of Jerome Alet's originals. All three are GPL,
see `COPYING` in each.

## Test

```bash
docker compose build
docker compose run --rm test
```

This starts the image with its real configuration next to a test database, a test
LDAP server and a simulated printer, prints to it and checks what was billed.

To look around, open https://localhost:4631 after `docker compose up`. The users
are in [tests/ldap/data.ldif](tests/ldap/data.ldif), all with password `test`.

`docker compose down -v` removes everything.

## Running it

| What                             | Purpose                                                         |
| -------------------------------- | --------------------------------------------------------------- |
| `PRINTER_URI`                    | Printer address, such as `socket://192.0.2.1`. SNMP must also be reachable there. |
| `/etc/pykota/pykotadmin.conf`    | Database login, see [the test version](tests/db/pykotadmin.conf) |
| `/etc/fbs/ca.crt`                | CA certificate of the LDAP server                               |
| `/etc/cups/ssl/<hostname>.{crt,key}` | Certificate for clients. Without it, CUPS makes a self-signed one. |
| `/var/spool/cups`                | Volume for jobs that are not printed yet                        |
