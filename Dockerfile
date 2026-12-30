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
      python3-psycopg \
      snmp \
      sssd-ldap \
    ; \
    rm -rf /var/lib/apt/lists/*; \
    # Same gid as the lpadmin group in LDAP, so that its members are admins.
    groupmod -g 20006 lpadmin

COPY pykota /usr/lib/python3/dist-packages/pykota
# CUPS only runs a backend as root if nobody else can access it.
COPY --chmod=700 pykota/cupspykota.py /usr/lib/cups/backend/cupspykota

COPY config/cupsd.conf config/cups-files.conf config/queues.txt config/printer.ppd /etc/cups/
COPY --chmod=600 config/sssd.conf /etc/sssd/sssd.conf
COPY make-queues.py /usr/local/bin/make-queues
COPY entrypoint.sh /entrypoint.sh

EXPOSE 631

CMD ["/entrypoint.sh"]
