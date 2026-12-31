# printerserver

The print server at Blindern Studenterhjem: CUPS with PyKota, in one Docker image.

- CUPS receives the jobs. Users log in with their FBS account, and each queue is
  open to certain LDAP groups ([config/queues.txt](config/queues.txt)).
- PyKota counts the pages and writes each job to the `pykota` database.
  [intern](https://github.com/blindern/intern) reads that database to show usage
  and make invoices, so table and queue names can't change here alone.

## How billing works

The backend [cupspykota.py](pykota/cupspykota.py) sits between CUPS and the printer:

1. It estimates the number of pages in the document.
2. It waits until the printer is idle and reads its page counter with SNMP.
3. It sends the job, waits until the printer is idle again and reads the counter
   once more. The difference is what the user pays for. The estimate is only
   stored next to it, for comparison.

Jobs from all queues go through one at a time. If the database is down, new jobs
wait, and a job that was just printed is billed when the database is back.

Only one print server can use the printer at a time. Two would each bill the
pages of the other.

The bill is saved to disk before the job is sent to the printer. If the job is
killed, for example by a power loss, the next job to run finishes the bill. What
was printed is billed, and the rest must be sent again.

## Test

```bash
docker compose build
docker compose run --rm test
```

This starts the image with its real configuration next to a test database, a test
LDAP server and a simulated printer, prints to it and checks what was billed.

To look around, open https://localhost:4631 after `docker compose up`. The users
are in [tests/ldap/data.ldif](tests/ldap/data.ldif), all with password `test`.
`docker compose cp printer:/prints .` gets what was printed.

`docker compose down -v` removes everything.

## Running it

| What                             | Purpose                                                         |
| -------------------------------- | --------------------------------------------------------------- |
| `PRINTER_URI`                    | Printer address, such as `socket://192.0.2.1`. SNMP must also be reachable there. |
| `/etc/pykota/database`           | Database address and login, see [the test version](tests/db/database) |
| `/etc/fbs/ca.crt`                | CA certificate of the LDAP server                               |
| `/etc/cups/ssl/<hostname>.{crt,key}` | Certificate for clients. Without it, CUPS makes a self-signed one. |
| `/var/spool/cups`                | Volume for jobs that are not printed yet                        |

Give the container a long stop timeout, such as 10 minutes. It waits for the
current job to be printed and billed before it stops.

## License

Everything in [pykota/](pykota) comes from PyKota and is licensed under GPLv3 or
later, see [its README](pykota/README.md). Keep code from PyKota, and Python code
that imports it, in that directory.

[config/printer.ppd](config/printer.ppd) is from HP, under the MIT license in the
file. The rest is our own.
