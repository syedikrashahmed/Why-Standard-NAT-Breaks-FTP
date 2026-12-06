#!/bin/bash
# Builds the 4-namespace topology.  Run after every reboot:  sudo ./scripts/setup.sh
#
#  ns-client --c0|r1-lan-- ns-r1 --r1-wan|r2-wan-- ns-r2 --r2-lan|s0-- ns-server
#  192.168.1.10   .1  NAT  .2   203.0.113.0/30  .1  DNAT .1    10.20.0.0/24    .10
set -e
[ "$EUID" -eq 0 ] || { echo "Run with sudo"; exit 1; }
DIR="$(cd "$(dirname "$0")" && pwd)"
modprobe nf_conntrack_ftp; modprobe nf_nat_ftp
bash "$DIR/teardown.sh" quiet

N() { ip netns exec "ns-$1" "${@:2}"; }

for n in client r1 r2 server; do ip netns add ns-$n; done

ip link add c0     type veth peer name r1-lan
ip link add r1-wan type veth peer name r2-wan
ip link add r2-lan type veth peer name s0
ip link set c0      netns ns-client
ip link set r1-lan  netns ns-r1
ip link set r1-wan  netns ns-r1
ip link set r2-wan  netns ns-r2
ip link set r2-lan  netns ns-r2
ip link set s0      netns ns-server

N client ip addr add 192.168.1.10/24 dev c0
N r1     ip addr add 192.168.1.1/24  dev r1-lan
N r1     ip addr add 203.0.113.2/30  dev r1-wan
N r2     ip addr add 203.0.113.1/30  dev r2-wan
N r2     ip addr add 10.20.0.1/24    dev r2-lan
N server ip addr add 10.20.0.10/24   dev s0

for n in client r1 r2 server; do N $n ip link set lo up; done
N client ip link set c0 up
N r1 ip link set r1-lan up;  N r1 ip link set r1-wan up
N r2 ip link set r2-wan up;  N r2 ip link set r2-lan up
N server ip link set s0 up

N client ip route add default via 192.168.1.1
N r1     ip route add default via 203.0.113.1
N r2     ip route add 192.168.1.0/24 via 203.0.113.2
N server ip route add default via 10.20.0.1

N r1 sysctl -qw net.ipv4.ip_forward=1
N r2 sysctl -qw net.ipv4.ip_forward=1

echo "Topology built. Test:"
N client ping -c 2 -W 2 10.20.0.10 && echo "PING OK"
