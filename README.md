# File Transfer Through NAT: FTP Active vs Passive and the Limits of NAT

All on ONE Ubuntu machine (22.04/24.04, VM fine) using 4 network namespaces:

    ns-client --- ns-r1 (NAT/PAT) --- ns-r2 (upstream, DNAT) --- ns-server (vsftpd + nginx)
    192.168.1.10  .1 | 203.0.113.2     203.0.113.1 | 10.20.0.1        10.20.0.10

## Setup (once)
    sudo ./scripts/00_install.sh      # packages + FTP conntrack modules
    sudo ./scripts/01_prepare.sh      # ftpuser + 1/10/100 MB files in /srv/ftpdata

## Day-to-day (after every reboot)
    make up                           # topology + services + baseline scenario

## Build / test steps
    sudo ./scripts/evidence.sh | tee results/evidence_routing.txt
    sudo ip netns exec ns-client python3 client/myftp.py --host 10.20.0.10 --mode passive list
    sudo ip netns exec ns-client python3 client/myftp.py --host 10.20.0.10 --mode passive get file_1MB.bin --out /tmp/p.bin
    sudo ip netns exec ns-client python3 client/myftp.py --host 10.20.0.10 --mode active  get file_1MB.bin --out /tmp/a.bin
    sudo ip netns exec ns-client python3 client/ftplib_check.py 10.20.0.10 file_1MB.bin
    sha256sum /srv/ftpdata/file_1MB.bin /tmp/p.bin /tmp/a.bin          # identical

Scenario B (server behind port-forward):
    sudo ./scripts/scenario.sh B-off
    sudo ip netns exec ns-client python3 client/myftp.py --host 203.0.113.1 --mode passive list   # FAILS
    sudo ip netns exec ns-client python3 client/myftp.py --host 203.0.113.1 --mode active  list   # works
    sudo ./scripts/scenario.sh B-on                                                                 # passive works
    sudo ./scripts/services.sh start 203.0.113.1 && sudo ./scripts/scenario.sh B-off               # pasv_address fix
    sudo ./scripts/services.sh start

## Full automated experiment (run the day BEFORE the evaluation, not during it)
    sudo python3 runner/run_matrix.py --sizes 1 --runs 1     # smoke test (~3 min) - fix problems first
    sudo python3 runner/run_matrix.py                        # full: 1,10,100 MB x 3 runs (30-60 min)
    python3 runner/summarize.py --size 100
Optional delay/loss: sudo python3 runner/run_matrix.py --sizes 1 10 --rtt 100 --loss 2 --rate 20 --out results/netem.csv

## Evaluation demo (5 min) - uses the Makefile
BEFORE your slot:
    make prep          # builds everything + creates the demo captures
    make proof         # opens 2 Wireshark windows with PORT filter - leave them open
    (second terminal pane)  make watch      # live NAT/helper events
DURING the demo, in this order:
    make evidence      # 1 topology: routing tables + traceroute
    make fail          # 2 active mode FAILS behind NAT (helper off)
    make passive       # 3 passive mode works behind NAT
    make fix           # 4 helper ON: active mode works (watch the 2nd pane)
    make conntrack     # 5 NAT table
    (switch to Wireshark: PORT 192,168,1,10 before NAT -> 203,0,113,2 after NAT)
    make results       # 6 matrix + throughput chart
AFTER: make down

## Save and show at evaluation
| Item | Where |
|---|---|
| All code + README + Makefile | this folder |
| Routing tables + traceroute | results/evidence_routing.txt |
| Pass/fail matrix | results/matrix.md |
| Raw per-run data | results/results.csv |
| Mean/std/min/max | results/summary.csv |
| Throughput chart | results/throughput_100MB.png |
| NAT table per run | results/conntrack/ |
| KEY: PORT before/after NAT | pcaps/demo_A-on_before_R1_lan.pcap, pcaps/demo_A-on_after_R1_wan.pcap |
| Failure capture | pcaps/demo_A-off_*.pcap |
| Annotated Wireshark screenshots, topology diagram, report | make yourself |

## Troubleshooting
* ping fails after setup -> sudo ./scripts/teardown.sh && sudo ./scripts/setup.sh
* "services NOT listening" -> cat /tmp/nginx_nat_error.log /tmp/vsftpd_nat.log ; sudo ./scripts/services.sh start
* Login fails (530) -> re-run 01_prepare.sh
* Helper does nothing -> lsmod | grep ftp ; sudo ip netns exec ns-r1 nft list ruleset
* A-off active shows "425" instead of hanging: expected (R2 has no route to 192.168.1.0/24). Both mean failure.
* Wireshark won't open under sudo: run `make proof` WITHOUT sudo.
