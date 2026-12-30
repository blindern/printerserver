#!/usr/bin/env python3
"""Generate the CUPS queues from queues.txt.

Each queue also exists as <name>-biblionette, because clients have been set up
with those names. PyKota bills both to <name>.
"""

import os
import shutil

printer_uri = os.environ["PRINTER_URI"]

QUEUE = """\
<Printer {name}>
Info {info}
Location {location}
DeviceURI cupspykota:{printer_uri}
State Idle
Accepting Yes
Shared Yes
JobSheets none none
{allow}
OpPolicy default
ErrorPolicy retry-job
</Printer>
"""

queues = []
with open("/etc/cups/queues.txt", encoding="utf-8") as f:
    for line in f:
        if line.startswith("#") or not line.strip():
            continue
        name, info, groups = (part.strip() for part in line.split("|"))
        allow = "\n".join(f"AllowUser @{group}" for group in ["lpadmin", *groups.split()])
        for suffix, location in [("", "Kopirom hovedbygg"), ("-biblionette", "Biblionette")]:
            queues.append(
                QUEUE.format(name=name + suffix, info=info, location=location, printer_uri=printer_uri, allow=allow)
            )
            shutil.copy("/etc/cups/printer.ppd", f"/etc/cups/ppd/{name}{suffix}.ppd")

with open("/etc/cups/printers.conf", "w", encoding="utf-8") as f:
    f.writelines(queues)
