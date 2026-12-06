#!/bin/bash
# Starts/stops vsftpd + nginx inside ns-server.
#   sudo ./scripts/services.sh start               normal
#   sudo ./scripts/services.sh start 203.0.113.1   same, but vsftpd announces that address in PASV (pasv_address)
#   sudo ./scripts/services.sh stop | status
[ "$EUID" -eq 0 ] || { echo "Run with sudo"; exit 1; }
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
stop_all() {
  pkill -x vsftpd 2>/dev/null
  [ -f /tmp/nginx_nat.pid ] && kill "$(cat /tmp/nginx_nat.pid)" 2>/dev/null
  sleep 0.5
}
status() { ip netns exec ns-server ss -ltn | grep -E ':(21|80) ' || echo "services NOT listening"; }
case "${1:-status}" in
  start)
    stop_all
    mkdir -p /var/run/vsftpd/empty
    cp "$ROOT/config/vsftpd.conf" /tmp/vsftpd_run.conf
    [ -n "$2" ] && echo "pasv_address=$2" >> /tmp/vsftpd_run.conf
    ip netns exec ns-server vsftpd /tmp/vsftpd_run.conf
    ip netns exec ns-server nginx -c "$ROOT/config/nginx.conf"
    sleep 1; status ;;
  stop) stop_all; echo stopped ;;
  status) status ;;
esac
