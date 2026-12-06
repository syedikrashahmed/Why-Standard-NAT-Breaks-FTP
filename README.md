<div align="center">

# File Transfer Through NAT: FTP Active vs. Passive & the Limits of NAT

**Evaluating Layer 3/4 Address Translation Failures, Linux Kernel ALGs (`nf_nat_ftp`), and Application-Level Workarounds in Isolated Network Namespaces**

![Ubuntu](https://img.shields.io/badge/Ubuntu-22.04%20%7C%2024.04-E95420?style=flat-square&logo=ubuntu&logoColor=white)
![Linux Namespaces](https://img.shields.io/badge/Linux-Network%20Namespaces-FCC624?style=flat-square&logo=linux&logoColor=black)
![nftables](https://img.shields.io/badge/Firewall-nftables%20%2B%20conntrack-264653?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Wireshark](https://img.shields.io/badge/Packet%20Analysis-Wireshark%20%2F%20tshark-1679A7?style=flat-square&logo=wireshark&logoColor=white)

</div>

---

## Overview

Standard Network Address Translation (NAT) rewrites IP addresses and TCP/UDP ports in **Layer 3 and Layer 4 packet headers**, leaving **Layer 7 application payloads** untouched. Because legacy **FTP** embeds private IPv4 addresses and ephemeral port numbers directly inside plain-text control commands (`PORT` and `227 Entering Passive Mode`), standard NAT breaks data channel establishment:

* **Client-Side NAT (`Scenario A`) breaks Active FTP:** The client advertises its unreachable private LAN IP (`192.168.1.10`) inside the `PORT` payload.
* **Server-Side DNAT (`Scenario B`) breaks Passive FTP:** The server advertises its unreachable private LAN IP (`10.20.0.10`) inside the `227` response.

This project reproduces both failures on a **single Ubuntu host** using **4 isolated Linux Network Namespaces**, benchmarks FTP against **HTTP** (single-connection TCP baseline), and evaluates two fixes:
1. **Kernel-Level ALG (`nf_conntrack_ftp` + `nf_nat_ftp`):** Deep packet inspection on TCP Port 21 that rewrites embedded private IPs on the fly and opens `RELATED` firewall pinholes.
2. **Application-Level Configuration (`pasv_address` in `vsftpd`):** Explicitly instructing the FTP server to advertise the router's public WAN IP without router-side ALG inspection.

---

## Network Architecture

All four nodes and three subnets run natively on one Ubuntu machine via `ip netns`:

<div align="center">
  <img width="1125" height="228" alt="Network Namespace Topology" src="https://github.com/user-attachments/assets/4cf06e96-dc9b-46db-83d4-ff7b996ba2da" />
</div>

<table>
  <thead>
    <tr>
      <th>Namespace</th>
      <th>Role</th>
      <th>Interfaces &amp; Subnets</th>
      <th>Services / Function</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><code>ns-client</code></td>
      <td>Client Host</td>
      <td><code>192.168.1.10/24</code> (LAN 1)</td>
      <td>Custom Python FTP client (<code>myftp.py</code>), <code>ftplib</code>, <code>curl</code></td>
    </tr>
    <tr>
      <td><code>ns-r1</code></td>
      <td>Client Gateway</td>
      <td><code>192.168.1.1</code> &harr; <code>203.0.113.2</code></td>
      <td><code>nftables</code> SNAT / PAT + optional <code>nf_nat_ftp</code> ALG</td>
    </tr>
    <tr>
      <td><code>ns-r2</code></td>
      <td>Server Gateway</td>
      <td><code>203.0.113.1</code> &harr; <code>10.20.0.1</code></td>
      <td><code>nftables</code> DNAT / Port Forwarding + optional <code>nf_nat_ftp</code> ALG</td>
    </tr>
    <tr>
      <td><code>ns-server</code></td>
      <td>Server Host</td>
      <td><code>10.20.0.10/24</code> (LAN 2)</td>
      <td><code>vsftpd</code> (FTP server) + <code>nginx</code> (HTTP benchmark)</td>
    </tr>
  </tbody>
</table>

---

## Prerequisites & Installations (Ubuntu 22.04 / 24.04)

### 1. System Requirements
* **OS:** Ubuntu 22.04 LTS or 24.04 LTS (bare-metal or VM with root/`sudo` access; WSL2 without a custom kernel is **not** supported due to missing `nf_nat_ftp` netfilter modules).
* **Display (Optional):** Desktop GUI environment if launching Wireshark windows via `make proof`.

### 2. Install Required Ubuntu Packages 
Run the following commands to install all networking utilities, daemons, packet capture tools (Wireshark & `tshark`), and Python build tools:

```bash
sudo apt update
sudo apt install -y \
  iproute2 \
  nftables \
  conntrack \
  vsftpd \
  nginx \
  curl \
  tcpdump \
  tshark \
  wireshark \
  traceroute \
  iputils-ping \
  make \
  python3 \
  python3-pip \
  python3-venv
```

> **Note during Wireshark installation:** If prompted *"Should non-superusers be able to capture packets?"*, select **Yes**

### 3. Install Required Python Libraries 

```bash
pip3 install --user flask matplotlib pandas
```

### 4. Load Linux Kernel FTP Conntrack Modules
Verify and load the Netfilter FTP helper modules on the host kernel:

```bash
sudo modprobe nf_conntrack
sudo modprobe nf_conntrack_ftp
sudo modprobe nf_nat_ftp
sudo sysctl -w net.netfilter.nf_conntrack_helper=1
lsmod | grep ftp
```

---

## Step-by-Step Execution Guide

### Step 1: Clone the Repository & Prepare Test Files (Run Once)
```bash
git clone https://github.com/syedikrashahmed/Why-Standard-NAT-Breaks-FTP
cd natproj

chmod +x scripts/*.sh
sudo ./scripts/00_install.sh      # Verifies packages & kernel conntrack modules
sudo ./scripts/01_prepare.sh      # Creates ftpuser & generates 1 MB, 10 MB, 100 MB test files in /srv/ftpdata
```

### Step 2: Spin Up the 4-Namespace Topology (Run After Every Reboot)
```bash
make up                           # Creates namespaces, veth links, routing tables, vsftpd, nginx & baseline mode
```

### Step 3: Run the Live Interactive Demo & Packet Proof
Open two terminal windows if you want to watch live connection tracking events while running the tests:

```bash
# 1. Prepare environment & generate baseline demo .pcap captures
make prep

# 2. Launch 2 Wireshark windows filtered on FTP PORT commands (run WITHOUT sudo)
make proof

# 3. (Optional - in a 2nd terminal) Stream live conntrack & NAT helper events
make watch

# 4. Run the step-by-step demonstration sequence
make evidence                     # Prints routing tables & traceroute across namespaces
make fail                         # Tests Active FTP behind R1 NAT (ALG OFF -> FAILS)
make passive                      # Tests Passive FTP behind R1 NAT (WORKS)
make fix                          # Enables nf_nat_ftp ALG -> Active FTP WORKS
make conntrack                    # Displays ESTABLISHED & RELATED kernel conntrack entries
make results                      # Builds pass/fail matrix & 100 MB throughput chart
```

> **What to inspect in Wireshark (`make proof`):** Compare `pcaps/demo_A-on_before_R1_lan.pcap` (`PORT 192,168,1,10,...`) against `pcaps/demo_A-on_after_R1_wan.pcap` (`PORT 203,0,113,2,...`) to see `nf_nat_ftp` rewrite the Layer 7 payload and recalculate TCP sequence numbers/checksums.

### Step 4: Manual Verification of Scenario A & Scenario B
```bash
# Verify routing evidence & SHA-256 file integrity across transfers
sudo ./scripts/evidence.sh | tee results/evidence_routing.txt
sudo ip netns exec ns-client python3 client/myftp.py --host 10.20.0.10 --mode passive list
sudo ip netns exec ns-client python3 client/myftp.py --host 10.20.0.10 --mode passive get file_1MB.bin --out /tmp/p.bin
sudo ip netns exec ns-client python3 client/myftp.py --host 10.20.0.10 --mode active  get file_1MB.bin --out /tmp/a.bin
sudo ip netns exec ns-client python3 client/ftplib_check.py 10.20.0.10 file_1MB.bin
sha256sum /srv/ftpdata/file_1MB.bin /tmp/p.bin /tmp/a.bin

# Test Scenario B (Server behind R2 DNAT at 203.0.113.1)
sudo ./scripts/scenario.sh B-off
sudo ip netns exec ns-client python3 client/myftp.py --host 203.0.113.1 --mode passive list   # FAILS (leaks 10.20.0.10)
sudo ip netns exec ns-client python3 client/myftp.py --host 203.0.113.1 --mode active  list   # Works
sudo ./scripts/scenario.sh B-on                                                                 # Passive works via ALG
sudo ./scripts/services.sh start 203.0.113.1 && sudo ./scripts/scenario.sh B-off               # Passive works via pasv_address
sudo ./scripts/services.sh start
```

### Step 5: Run the Full Automated Benchmark Matrix
```bash
# Quick smoke test (~3 minutes)
sudo python3 runner/run_matrix.py --sizes 1 --runs 1

# Full benchmark suite: 1 MB, 10 MB, 100 MB x 3 runs (~30-60 minutes)
sudo python3 runner/run_matrix.py
python3 runner/summarize.py --size 100

# Optional WAN impairment emulation via tc netem (latency, packet loss, bandwidth limit)
sudo python3 runner/run_matrix.py --sizes 1 10 --rtt 100 --loss 2 --rate 20 --out results/netem.csv
```

### Step 6: Launch the Interactive Web Dashboard
```bash
python3 demo_ui.py
```
Open **`http://localhost:5000`** in your browser to inspect each scenario, view packet flow explanations, and compare throughput across all 6 configurations.

### Step 7: Teardown & Cleanup
```bash
make down                         # Removes all 4 network namespaces, veth links & background services
```

---

## Experimental Results (100 MB Transfers)

<table>
  <thead>
    <tr>
      <th>Scenario</th>
      <th>Network Configuration</th>
      <th>Active FTP (<code>PORT</code>)</th>
      <th>Passive FTP (<code>PASV</code>)</th>
      <th>HTTP Benchmark</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><code>baseline</code></td>
      <td>Direct routing, no NAT</td>
      <td><strong>PASS (12/12)</strong> &bull; 902.9 Mbps</td>
      <td><strong>PASS (12/12)</strong> &bull; 866.6 Mbps</td>
      <td><strong>PASS (12/12)</strong> &bull; 1402.2 Mbps</td>
    </tr>
    <tr>
      <td><code>A-off</code></td>
      <td>Client behind R1 SNAT, ALG <strong>OFF</strong></td>
      <td><strong>FAIL (0/12)</strong> &bull; Blocked</td>
      <td><strong>PASS (12/12)</strong> &bull; 880.4 Mbps</td>
      <td><strong>PASS (12/12)</strong> &bull; 1487.6 Mbps</td>
    </tr>
    <tr>
      <td><code>A-on</code></td>
      <td>Client behind R1 SNAT, ALG <strong>ON</strong></td>
      <td><strong>PASS (12/12)</strong> &bull; 758.2 Mbps</td>
      <td><strong>PASS (12/12)</strong> &bull; 781.8 Mbps</td>
      <td>&mdash;</td>
    </tr>
    <tr>
      <td><code>B-off</code></td>
      <td>Server behind R2 DNAT, ALG <strong>OFF</strong></td>
      <td><strong>PARTIAL (3/12)</strong> &bull; 887.8 Mbps</td>
      <td><strong>FAIL (0/12)</strong> &bull; Blocked</td>
      <td><strong>PARTIAL (6/12)</strong> &bull; 1320.3 Mbps</td>
    </tr>
    <tr>
      <td><code>B-on</code></td>
      <td>Server behind R2 DNAT, ALG <strong>ON</strong></td>
      <td><strong>PARTIAL (3/12)</strong> &bull; 1161.1 Mbps</td>
      <td><strong>PARTIAL (6/12)</strong> &bull; 762.7 Mbps</td>
      <td>&mdash;</td>
    </tr>
    <tr>
      <td><code>B-off-pasvaddr</code></td>
      <td>Server behind R2 DNAT, <code>pasv_address</code> fix</td>
      <td>&mdash;</td>
      <td><strong>PARTIAL (6/12)</strong> &bull; 771.3 Mbps</td>
      <td>&mdash;</td>
    </tr>
  </tbody>
</table>

---

## Repository & Evaluation Artifacts

<table>
  <thead>
    <tr>
      <th>Artifact</th>
      <th>Path</th>
      <th>Description</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Routing Evidence</strong></td>
      <td><code>results/evidence_routing.txt</code></td>
      <td>Namespace IP addresses, routing tables &amp; multi-hop traceroute</td>
    </tr>
    <tr>
      <td><strong>Summary Matrix</strong></td>
      <td><code>results/matrix.md</code> &amp; <code>results/summary.csv</code></td>
      <td>Aggregated pass/fail counts &amp; mean/std/min/max throughput stats</td>
    </tr>
    <tr>
      <td><strong>Raw Trial Logs</strong></td>
      <td><code>results/results.csv</code></td>
      <td>Per-run control setup latency, total transfer time &amp; error symptoms</td>
    </tr>
    <tr>
      <td><strong>Throughput Chart</strong></td>
      <td><code>results/throughput_100MB.png</code></td>
      <td>Visual comparison of Active FTP, Passive FTP &amp; HTTP speeds</td>
    </tr>
    <tr>
      <td><strong>Conntrack Snapshots</strong></td>
      <td><code>results/conntrack/</code></td>
      <td>Per-run kernel connection tracking tables (<code>ESTABLISHED</code> / <code>RELATED</code>)</td>
    </tr>
    <tr>
      <td><strong>Demo Packet Traces</strong></td>
      <td><code>pcaps/demo_A-on_*.pcap</code><br><code>pcaps/demo_A-off_*.pcap</code></td>
      <td>Before/after NAT captures proving Layer 7 <code>PORT</code> payload translation</td>
    </tr>
    <tr>
      <td><strong>Web Dashboard</strong></td>
      <td><code>demo_ui.py</code> &amp; <code>templates/index.html</code></td>
      <td>Interactive UI for inspecting scenarios, packet flows &amp; metrics</td>
    </tr>
  </tbody>
</table>

---

## Troubleshooting

* **`ping` fails between namespaces after setup:**
  ```bash
  sudo ./scripts/teardown.sh && sudo ./scripts/setup.sh
  ```
* **"Services NOT listening" error:**
  ```bash
  cat /tmp/nginx_nat_error.log /tmp/vsftpd_nat.log
  sudo ./scripts/services.sh start
  ```
* **FTP login fails (`530 Login incorrect`):** Re-run `sudo ./scripts/01_prepare.sh` to recreate `ftpuser` and permissions.
* **FTP helper does not translate payloads:** Verify kernel modules and `nftables` rules are active:
  ```bash
  lsmod | grep ftp
  sudo ip netns exec ns-r1 nft list ruleset
  ```
* **`A-off` Active FTP returns `425` immediately instead of timing out:** Expected behavior—`ns-r2` has no route back to `192.168.1.0/24` and sends an ICMP unreachable, causing `vsftpd` to reject the data channel immediately.
* **Wireshark fails to launch under `sudo`:** Run `make proof` as your regular desktop user without `sudo`.
