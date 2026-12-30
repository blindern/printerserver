# PyKota

A cut-down version of [PyKota](https://github.com/blindern/pykota) (Print Quotas
for CUPS) and pkpgcounter, (c) 2003-2019 Jerome Alet and contributors. Licensed
under GPLv3 or later, see [COPYING](COPYING).

Foreningen Blindern Studenterhjem rewrote it in 2026 and kept only what we use:

| Here                             | Comes from                                       |
| -------------------------------- | ------------------------------------------------ |
| [cupspykota.py](cupspykota.py)   | PyKota, `bin/cupspykota`                         |
| [database.py](database.py)       | PyKota, `pykota/storages`                        |
| [printer.py](printer.py)         | PyKota, `pykota/accounters/snmp.py`              |
| [schema.sql](schema.sql)         | PyKota, `initscripts/postgresql`                 |
| [pagecount/](pagecount)          | pkpgcounter, `pkpgpdls`                          |

The full originals, with their lists of authors and contributors, are in the Git
history, last in `674135ba`.
