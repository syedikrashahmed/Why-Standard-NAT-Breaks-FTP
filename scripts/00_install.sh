#!/bin/bash
# Installs everything. Run ONCE:  sudo ./scripts/00_install.sh
set -e
[ "$EUID" -eq 0 ] || { echo "Run with sudo"; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt update
apt install -y vsftpd nginx nftables conntrack iproute2 iperf3 tcpdump tshark wireshark \
               python3 python3-matplotlib curl traceroute tmux
systemctl disable --now vsftpd nginx 2>/dev/null || true
modprobe nf_conntrack
modprobe nf_conntrack_ftp
modprobe nf_nat_ftp
echo
echo "FTP conntrack modules loaded:"
lsmod | grep -E 'ftp' || { echo "!! FTP helper modules missing - kernel does not support them"; exit 1; }
echo "Install OK."
