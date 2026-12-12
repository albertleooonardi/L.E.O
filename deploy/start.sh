#!/usr/bin/env bash
# One-container start for hosts like Railway: the worker and the API share the SQLite database on the
# mounted data volume. If either process exits, the container stops so the host restarts both.
set -euo pipefail
# X-Forwarded-For and X-Forwarded-Proto are taken only from these addresses: the host's own proxy reaches the container
# from a private or carrier-grade NAT range, while a client on the internet never does. With '*', any client could pick
# its own address (and get past the sign-in limits) by sending the header itself. Set LEO_FORWARDED_ALLOW_IPS to your
# proxy's exact range when you know it.
FORWARDED_ALLOW_IPS="${LEO_FORWARDED_ALLOW_IPS:-127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10,fc00::/7}"
python -m backend.worker &
uvicorn backend.api:create_app --factory --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips "$FORWARDED_ALLOW_IPS" &
wait -n
exit 1
