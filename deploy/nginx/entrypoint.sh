#!/bin/sh
# Génère un certificat auto-signé (développement) s'il n'existe pas, puis démarre Nginx.
set -e
if [ ! -f /certs/idf.crt ]; then
  apk add --no-cache openssl >/dev/null
  openssl req -x509 -newkey rsa:2048 -sha256 -days 365 -nodes \
    -keyout /certs/idf.key -out /certs/idf.crt -subj "/CN=idf.localhost/O=IDF Transit (dev)" \
    -addext "subjectAltName=DNS:idf.localhost,DNS:*.idf.localhost"
  echo "certificat auto-signé généré"
fi
exec nginx -g 'daemon off;'
