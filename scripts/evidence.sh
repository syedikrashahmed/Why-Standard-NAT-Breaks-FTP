#!/bin/bash
# Prints addresses, routing tables and a traceroute.
#   sudo ./scripts/evidence.sh | tee results/evidence_routing.txt
for n in client r1 r2 server; do
  echo "=================== ns-$n ==================="
  ip netns exec ns-$n ip -br addr | grep -v '^lo'
  echo "--- ip route ---"
  ip netns exec ns-$n ip route
done
echo "=================== traceroute ns-client -> server ==================="
ip netns exec ns-client traceroute -n -w 2 10.20.0.10
