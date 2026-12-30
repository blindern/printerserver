# The simulated printer, the LDAP server and the test client.
FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
      cups-ipp-utils \
      ghostscript \
      ldap-utils \
      openssl \
      python3 \
      python3-pygresql \
      slapd \
    ; \
    rm -rf /var/lib/apt/lists/*

COPY . /tests
WORKDIR /tests
