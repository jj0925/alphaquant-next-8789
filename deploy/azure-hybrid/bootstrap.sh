#!/usr/bin/env bash
set -euo pipefail
umask 077
work="$(cd "$(dirname "$0")" && pwd)"
host="$1"
[[ "$host" =~ ^[a-z0-9][a-z0-9.-]+\.cloudapp\.azure\.com$ ]]
for f in proxy.key reading.key; do
  grep -Eq '^[A-Za-z0-9_-]{43,128}$' "$work/$f"
done
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq caddy python3
for account in aq-tunnel aq-sync; do
  if ! id "$account" >/dev/null 2>&1; then
    useradd --create-home --shell /bin/sh "$account"
  fi
  install -d -o "$account" -g "$account" -m 700 "/home/$account/.ssh"
done
install -d -m 755 /opt/alphaquant /opt/alphaquant/web
install -d -m 750 /etc/alphaquant
install -d -o aq-sync -g aq-sync -m 700 /var/lib/alphaquant
install -m 644 "$work/cloud_edge.py" /opt/alphaquant/cloud_edge.py
bash "$work/install-frontend.sh"
install -g aq-sync -m 640 "$work/reading.key" /etc/alphaquant/reading.key
chmod 751 /etc/alphaquant
printf 'AQ_PROXY_KEY=%s\n' "$(tr -d '\r\n' < "$work/proxy.key")" > /etc/alphaquant/caddy.env
chmod 600 /etc/alphaquant/caddy.env

printf 'restrict,port-forwarding,permitlisten="127.0.0.1:18769",command="/bin/false" %s\n' \
  "$(tr -d '\r\n' < "$work/tunnel.pub")" > /home/aq-tunnel/.ssh/authorized_keys
printf 'restrict,command="/usr/bin/python3 -B /opt/alphaquant/cloud_edge.py ingest --snapshot /var/lib/alphaquant/snapshot.json" %s\n' \
  "$(tr -d '\r\n' < "$work/sync.pub")" > /home/aq-sync/.ssh/authorized_keys
chown aq-tunnel:aq-tunnel /home/aq-tunnel/.ssh/authorized_keys
chown aq-sync:aq-sync /home/aq-sync/.ssh/authorized_keys
chmod 600 /home/{aq-tunnel,aq-sync}/.ssh/authorized_keys
cat > /etc/ssh/sshd_config.d/80-alphaquant.conf <<'EOF'
Match User aq-tunnel
    AuthenticationMethods publickey
    AllowTcpForwarding remote
    PermitListen 127.0.0.1:18769
    GatewayPorts no
    PermitTTY no
    X11Forwarding no
    AllowAgentForwarding no
    ForceCommand /bin/false
Match User aq-sync
    AuthenticationMethods publickey
    AllowTcpForwarding no
    PermitTTY no
    X11Forwarding no
    AllowAgentForwarding no
Match all
EOF
/usr/sbin/sshd -t
systemctl reload ssh

cat > /etc/systemd/system/alphaquant-snapshot.service <<EOF
[Unit]
Description=AlphaQuant offline research snapshot
After=network.target

[Service]
User=aq-sync
Group=aq-sync
ExecStart=/usr/bin/python3 -B /opt/alphaquant/cloud_edge.py serve --port 18770 --origin https://$host --snapshot /var/lib/alphaquant/snapshot.json --key /etc/alphaquant/reading.key
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF
install -d /etc/systemd/system/caddy.service.d
cat > /etc/systemd/system/caddy.service.d/alphaquant.conf <<'EOF'
[Service]
EnvironmentFile=/etc/alphaquant/caddy.env
ExecStart=
ExecStart=/usr/bin/caddy run --config /etc/caddy/Caddyfile
EOF
sed "s/__HOST__/$host/g" "$work/Caddyfile.template" > "$work/Caddyfile"
caddy validate --config "$work/Caddyfile" --adapter caddyfile >/dev/null
if [[ -f /etc/caddy/Caddyfile ]]; then
  cp -p /etc/caddy/Caddyfile /etc/caddy/Caddyfile.previous
fi
install -m 644 "$work/Caddyfile" /etc/caddy/Caddyfile
systemctl daemon-reload
systemctl enable --now alphaquant-snapshot.service
systemctl restart alphaquant-snapshot.service caddy
systemctl is-active alphaquant-snapshot.service caddy
