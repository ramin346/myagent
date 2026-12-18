#!/usr/bin/env bash
# Public HTTPS reverse proxy for the owner dashboard; GENESIS stays on loopback.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run as root."; exit 1; }
read -rp 'Public IPv4 address of this VPS: ' ip
python3 - "$ip" <<'PY'
import ipaddress,sys
ip=ipaddress.IPv4Address(sys.argv[1])
if not ip.is_global: raise SystemExit("A public IPv4 address is required")
PY
command -v certbot >/dev/null && certbot --help all | grep -q -- '--ip-address' || { echo 'Certbot 5.3+ with IP support required. Install a current Certbot from certbot.eff.org and retry.'; exit 1; }
systemctl is-active --quiet genesis || { echo 'Start genesis.service first.'; exit 1; }
if ss -ltnH 'sport = :80' | grep -q .; then echo 'Port 80 is busy. Use a dedicated domain/reverse proxy instead; existing services were not changed.'; exit 1; fi
if ss -ltnH 'sport = :9443' | grep -q .; then echo 'Port 9443 is busy; existing services were not changed.'; exit 1; fi
if [[ -e /etc/nginx/conf.d/genesis-public.conf ]]; then echo 'GENESIS proxy configuration already exists; inspect it before changing.'; exit 1; fi
echo 'Port 80 must be reachable for certificate validation, and TCP 9443 for the dashboard.'
certbot certonly --standalone --preferred-profile shortlived --ip-address "$ip" --cert-name "genesis-$ip" --non-interactive --agree-tos --register-unsafely-without-email
apt-get update
apt-get install -y nginx
# Keep port 80 available for standalone renewal: refuse if any unrelated nginx sites are configured.
# Remove only the packaged default site if it is the standard symlink and configuration matches.
if [[ -L /etc/nginx/sites-enabled/default && $(readlink /etc/nginx/sites-enabled/default) == /etc/nginx/sites-available/default ]]; then
    echo 'Removing the default nginx welcome-site symlink to keep port 80 available for renewal.'
    rm /etc/nginx/sites-enabled/default
fi
cat >/etc/nginx/conf.d/genesis-public.conf <<EOF
limit_req_zone \$binary_remote_addr zone=genesis_requests:10m rate=5r/s;
server {
    listen 9443 ssl;
    server_name $ip;
    ssl_certificate /etc/letsencrypt/live/genesis-$ip/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/genesis-$ip/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    client_max_body_size 16k;
    add_header Referrer-Policy no-referrer always;
    add_header X-Content-Type-Options nosniff always;
    location / {
        limit_req zone=genesis_requests burst=15 nodelay;
        proxy_pass http://127.0.0.1:8765;
        proxy_set_header Host \$host;
        proxy_read_timeout 90s;
    }
}
EOF
if ! nginx -t; then rm -f /etc/nginx/conf.d/genesis-public.conf; exit 1; fi
systemctl enable --now nginx
systemctl reload nginx
install -d -m 755 /etc/letsencrypt/renewal-hooks/deploy
printf '#!/bin/sh\nnginx -t && systemctl reload nginx\n' >/etc/letsencrypt/renewal-hooks/deploy/genesis-nginx
chmod 755 /etc/letsencrypt/renewal-hooks/deploy/genesis-nginx
# Dedicated renewal timer: short-lived IP certs require frequent checks.
cat >/etc/systemd/system/genesis-cert-renew.service <<'EOF'
[Unit]
Description=Renew GENESIS HTTPS certificate
[Service]
Type=oneshot
ExecStart=/bin/sh -c 'certbot renew --quiet'
EOF
cat >/etc/systemd/system/genesis-cert-renew.timer <<'EOF'
[Unit]
Description=Check certificate renewal twice daily
[Timer]
OnCalendar=*-*-* 00,12:00:00
Persistent=true
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now genesis-cert-renew.timer
echo "Open https://$ip:9443/status with your existing GENESIS_ADMIN_TOKEN."
echo 'If using a VPS firewall, allow TCP 80 and 9443. Do not expose TCP 8765.'
