"""Simulated printer: receives jobs on port 9100 and answers SNMP on port 161.

The page counter rises by the number of pages printed, like on the real one.
What it prints is saved in /prints.
"""

import re
import socket
import subprocess
import threading
import time
from pathlib import Path

IDLE, PRINTING = 3, 4
PRINTS = Path("/prints")

counter = 185409
status = IDLE


def count_pages(data):
    if marker := re.search(rb"@PJL COMMENT PAGES (\d+)", data):
        return int(marker[1])
    copies = re.search(rb"NonPPDFeature: \*NumCopies (\d+)", data)
    # Can't count the pages from Windows drivers that send PCL.
    pages = len(re.findall(rb"^%%Page: ", data, re.M)) or 1
    return pages * (int(copies[1]) if copies else 1)


def save(data):
    """Saves PostScript as PDF, and other formats as they are."""
    name = PRINTS / time.strftime("%Y-%m-%d_%H-%M-%S")
    start = data.find(b"%!")
    if start != -1:
        postscript = data[start:].split(b"\x1b%-12345X")[0]
        command = ["gs", "-q", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pdfwrite", f"-sOutputFile={name}.pdf", "-"]
        if subprocess.run(command, input=postscript).returncode == 0:
            return
    name.with_suffix(".prn").write_bytes(data)


def receive_jobs():
    global counter, status
    server = socket.create_server(("", 9100))
    while True:
        connection, _ = server.accept()
        data = b""
        while chunk := connection.recv(65536):
            data += chunk
        connection.close()

        pages = count_pages(data)
        status = PRINTING
        save(data)
        for _ in range(pages):
            time.sleep(0.3)
            counter += 1
        time.sleep(1)
        status = IDLE
        print(f"Printed {pages} pages from {len(data)} bytes, counter is {counter}", flush=True)


def tlv(tag, value):
    size = len(value)
    length = bytes([size]) if size < 128 else bytes([0x82, size >> 8, size & 0xFF])
    return bytes([tag]) + length + value


def read_tlv(data, position):
    tag, length = data[position], data[position + 1]
    position += 2
    if length & 0x80:
        size = length & 0x7F
        length = int.from_bytes(data[position : position + size], "big")
        position += size
    return tag, data[position : position + length], position + length


def read_all(data):
    position, items = 0, []
    while position < len(data):
        _, value, position = read_tlv(data, position)
        items.append(value)
    return items


def decode_oid(value):
    parts, number = [value[0] // 40, value[0] % 40], 0
    for byte in value[1:]:
        number = number * 128 + (byte & 0x7F)
        if not byte & 0x80:
            parts.append(number)
            number = 0
    return ".".join(map(str, parts))


def snmp_value(oid):
    match oid:
        case "1.3.6.1.2.1.43.10.2.1.4.1.1":  # prtMarkerLifeCount
            return tlv(0x41, counter.to_bytes(4, "big"))
        case "1.3.6.1.2.1.25.3.5.1.1.1":  # hrPrinterStatus
            return tlv(0x02, bytes([status]))
        case "1.3.6.1.2.1.25.3.2.1.5.1":  # hrDeviceStatus: running
            return tlv(0x02, b"\x02")
        case "1.3.6.1.2.1.25.3.5.1.2.1":  # hrPrinterDetectedErrorState: none
            return tlv(0x04, b"\x00\x00")
        case _:
            return tlv(0x05, b"")


def answer_snmp():
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("", 161))
    while True:
        message, client = server.recvfrom(4096)
        version, community, pdu = read_all(read_tlv(message, 0)[1])
        request_id, _, _, bindings = read_all(pdu)
        answers = b""
        for binding in read_all(bindings):
            oid = read_all(binding)[0]
            answers += tlv(0x30, tlv(0x06, oid) + snmp_value(decode_oid(oid)))
        response = tlv(0x02, request_id) + tlv(0x02, b"\0") + tlv(0x02, b"\0") + tlv(0x30, answers)
        server.sendto(tlv(0x30, tlv(0x02, version) + tlv(0x04, community) + tlv(0xA2, response)), client)


PRINTS.mkdir(exist_ok=True)
threading.Thread(target=receive_jobs, daemon=True).start()
answer_snmp()
