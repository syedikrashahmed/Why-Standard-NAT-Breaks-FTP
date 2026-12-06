#!/bin/bash
# Switches the NAT scenario.   sudo ./scripts/scenario.sh <name>
#   baseline : no NAT, plain routing
#   A-off    : client behind R1 masquerade, FTP helper OFF
#   A-on     : client behind R1 masquerade, FTP helper ON (on R1)
#   B-off    : server behind R2 port-forwarding (DNAT), helper OFF
#   B-on     : server behind R2 port-forwarding (DNAT), helper ON (on R2)
#   status   : show current rules/routes
[ "$EUID" -eq 0 ] || { echo "Run with sudo"; exit 1; }
S="${1:?usage: scenario.sh baseline|A-off|A-on|B-off|B-on|status}"
die() { echo "ERROR: $*" >&2; exit 1; }
R1="ip netns exec ns-r1"
R2="ip netns exec ns-r2"

if [ "$S" = "status" ]; then
  echo "=== R1 nft ==="; $R1 nft list ruleset
  echo "=== R2 nft ==="; $R2 nft list ruleset
  echo "=== R2 routes ==="; $R2 ip route
  exit 0
fi

modprobe nf_conntrack_ftp; modprobe nf_nat_ftp

# ---- reset to a clean state ----
$R1 nft flush ruleset
$R2 nft flush ruleset
$R1 conntrack -F >/dev/null 2>&1
$R2 conntrack -F >/dev/null 2>&1
$R2 ip route replace 192.168.1.0/24 via 203.0.113.2   # default: Internet side CAN route to LAN (baseline / B)

helper_rules() {
cat <<'EOF'
table ip ftphelper {
  ct helper ftp-std { type "ftp" protocol tcp; l3proto ip; }
  chain pre {
    type filter hook prerouting priority 0; policy accept;
    tcp dport 21 ct helper set "ftp-std"
  }
}
EOF
}

case "$S" in
  baseline) ;;

  A-off|A-on)
    # The "Internet" has no route to private 192.168.1.0/24 (realistic) -> active mode really fails
    $R2 ip route del 192.168.1.0/24 via 203.0.113.2
    $R1 nft -f - <<'EOF' || die "could not load NAT rules on R1"
table ip nat {
  chain post {
    type nat hook postrouting priority 100; policy accept;
    oifname "r1-wan" masquerade
  }
}
EOF
    if [ "$S" = "A-on" ]; then helper_rules | $R1 nft -f - || die "could not load FTP helper on R1"; fi
    ;;

  B-off|B-on)
    # No NAT on R1. R2 forwards 21/80/50000-50010 on its public IP to the server.
    $R2 nft -f - <<'EOF' || die "could not load DNAT rules on R2"
table ip nat {
  chain pre {
    type nat hook prerouting priority -100; policy accept;
    ip daddr 203.0.113.1 tcp dport { 21, 80 } dnat to 10.20.0.10
    ip daddr 203.0.113.1 tcp dport 50000-50010 dnat to 10.20.0.10
  }
}
table ip fw {
  chain fw_forward {
    type filter hook forward priority 0; policy accept;
    ct status dnat accept
    ct state established,related accept   # replies to server-initiated flows (FTP active data channel)
    iifname "r2-wan" ip daddr 10.20.0.0/24 drop   # private server address is not reachable from outside
  }
}
EOF
    if [ "$S" = "B-on" ]; then helper_rules | $R2 nft -f - || die "could not load FTP helper on R2"; fi
    ;;

  *) echo "unknown scenario $S"; exit 1 ;;
esac
echo "Scenario $S active."
