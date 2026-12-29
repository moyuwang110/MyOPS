#!/bin/bash
set -eu
umask 077
ip=${1:?请传入接收服务器内网IPv4地址}
python3 -c 'import ipaddress,sys;ipaddress.IPv4Address(sys.argv[1])' "$ip"
install -d -m700 /etc/myops-ch
cd /etc/myops-ch
install -d -o 1001 -g 1001 -m700 state tls
for file in admin app; do
    test -s "$file" || openssl rand -hex 32 >"$file"
done
chown 1001:1001 app
if ! test -s tls/server.crt; then
    openssl req -x509 -newkey rsa:3072 -nodes -days 730 -subj /CN=MyOPS-OTLP \
      -addext "subjectAltName=IP:$ip,IP:127.0.0.1" -keyout tls/server.key -out tls/server.crt
fi
chown 1001:1001 tls/server.*
chmod 600 tls/server.key
chmod 644 tls/server.crt
openssl x509 -in tls/server.crt -noout -fingerprint -sha256
