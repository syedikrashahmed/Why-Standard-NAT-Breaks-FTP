#!/bin/bash
# Optional delay / loss / bandwidth limit.
#   sudo ./scripts/netem.sh set RTT_MS LOSS_PCT [RATE_MBIT]     e.g.  set 100 2 20
#   sudo ./scripts/netem.sh clear
[ "$EUID" -eq 0 ] || { echo "Run with sudo"; exit 1; }
clear_all() {
  ip netns exec ns-r1 tc qdisc del dev r1-wan root 2>/dev/null
  ip netns exec ns-r2 tc qdisc del dev r2-wan root 2>/dev/null
}
case "$1" in
  clear) clear_all ;;
  set)
    RTT=${2:-0}; LOSS=${3:-0}; RATE=${4:-0}
    HALF=$(awk "BEGIN{print $RTT/2}")
    OPTS="delay ${HALF}ms loss ${LOSS}%"
    [ "$RATE" != "0" ] && OPTS="$OPTS rate ${RATE}mbit"
    ip netns exec ns-r1 tc qdisc replace dev r1-wan root netem $OPTS
    ip netns exec ns-r2 tc qdisc replace dev r2-wan root netem $OPTS
    echo "netem: RTT ${RTT}ms, loss ${LOSS}%/direction, rate ${RATE}mbit" ;;
  *) echo "usage: netem.sh set RTT LOSS [RATE] | clear" ;;
esac
