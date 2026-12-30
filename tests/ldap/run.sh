#!/bin/sh
set -eu

if [ ! -e /certs/ca.crt ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
    -subj "/CN=ldap.zt.foreningenbs.no" \
    -addext "subjectAltName=DNS:ldap.zt.foreningenbs.no" \
    -keyout /certs/slapd.key -out /certs/slapd.crt 2>/dev/null
  cp /certs/slapd.crt /certs/ca.crt
fi

rm -rf /var/lib/ldap/*
slapadd -f /tests/ldap/slapd.conf -l /tests/ldap/data.ldif
exec slapd -f /tests/ldap/slapd.conf -h "ldap:///" -d 0
