FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
      ca-certificates \
      cups \
      cups-client \
      cups-filters \
      ghostscript \
      libnss-sss \
      libpam-sss \
      python3 \
      python3-pil \
      python3-pygresql \
      python3-pysnmp4 \
      python3-setuptools \
      sssd-ldap \
    ; \
    rm -rf /var/lib/apt/lists/*; \
    # Same gid as the lpadmin group in LDAP, so that its members are admins.
    groupmod -g 20006 lpadmin; \
    adduser --system --group --home /etc/pykota --gecos PyKota pykota

COPY pkipplib /build/pkipplib
COPY pkpgcounter /build/pkpgcounter
COPY pykota /build/pykota
RUN set -eux; \
    for dir in pkipplib pkpgcounter pykota; do \
      (cd /build/$dir && python3 setup.py install); \
    done; \
    # CUPS only runs a backend as root if nobody else can access it.
    install -m 700 /build/pykota/bin/cupspykota /usr/lib/cups/backend/cupspykota; \
    rm -rf /build

COPY config/cupsd.conf config/cups-files.conf config/queues.txt config/printer.ppd /etc/cups/
COPY config/pykota.conf /etc/pykota/
COPY --chmod=600 config/sssd.conf /etc/sssd/sssd.conf
COPY make-queues.py /usr/local/bin/make-queues
COPY entrypoint.sh /entrypoint.sh

EXPOSE 631

CMD ["/entrypoint.sh"]
