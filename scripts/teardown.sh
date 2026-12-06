#!/bin/bash
# Removes the whole virtual network. Safe to run any time:  sudo ./scripts/teardown.sh
[ "$EUID" -eq 0 ] || { echo "Run with sudo"; exit 1; }
pkill -x vsftpd 2>/dev/null
[ -f /tmp/nginx_nat.pid ] && kill "$(cat /tmp/nginx_nat.pid)" 2>/dev/null
sleep 0.3
for n in client r1 r2 server; do ip netns del ns-$n 2>/dev/null; done
[ "$1" = "quiet" ] || echo "Topology removed."
exit 0
