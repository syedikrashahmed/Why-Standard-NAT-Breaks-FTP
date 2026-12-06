#!/bin/bash
# Produces the KEY evidence: the PORT command before and after R1.
#   sudo ./scripts/demo_capture.sh A-on     (helper ON  -> PORT rewritten, transfer works)
#   sudo ./scripts/demo_capture.sh A-off    (helper OFF -> PORT unchanged, transfer fails)
[ "$EUID" -eq 0 ] || { echo "Run with sudo"; exit 1; }
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCEN="${1:-A-on}"
mkdir -p "$ROOT/pcaps"
"$ROOT/scripts/scenario.sh" "$SCEN"
B="$ROOT/pcaps/demo_${SCEN}_before_R1_lan.pcap"
A="$ROOT/pcaps/demo_${SCEN}_after_R1_wan.pcap"
ip netns exec ns-r1 tcpdump -i r1-lan -s 0 -U -Z root -w "$B" >/dev/null 2>&1 &
P1=$!
ip netns exec ns-r1 tcpdump -i r1-wan -s 0 -U -Z root -w "$A" >/dev/null 2>&1 &
P2=$!
sleep 1
ip netns exec ns-client python3 "$ROOT/client/myftp.py" --host 10.20.0.10 --mode active \
    --timeout 8 get file_1MB.bin --out /tmp/demo_dl.bin
echo "(exit code $?)"
sleep 1; kill $P1 $P2 2>/dev/null; wait 2>/dev/null
chmod 644 "$B" "$A"
echo; echo "===== PORT command BEFORE R1 (client side, r1-lan) ====="
tshark -r "$B" -Y 'ftp.request.command == "PORT"' -T fields -e frame.number -e ip.src -e ip.dst -e ftp.request.arg 2>/dev/null
echo; echo "===== PORT command AFTER R1 (internet side, r1-wan) ====="
tshark -r "$A" -Y 'ftp.request.command == "PORT"' -T fields -e frame.number -e ip.src -e ip.dst -e ftp.request.arg 2>/dev/null
echo; echo "Open in Wireshark:  wireshark $B &   and   wireshark $A &"
echo "Filter: ftp.request.command == \"PORT\""
