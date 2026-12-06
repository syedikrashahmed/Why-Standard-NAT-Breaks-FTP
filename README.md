<div align="center">

# File Transfer Through NAT: FTP Active vs. Passive & the Limits of NAT

**Evaluating Layer 3/4 Address Translation Failures, Linux Kernel ALGs (`nf_nat_ftp`), and Application-Level Workarounds in Isolated Network Namespaces**

![Ubuntu](https://img.shields.io/badge/Ubuntu-22.04%20%7C%2024.04-E95420?style=flat-square&logo=ubuntu&logoColor=white)
![Linux Namespaces](https://img.shields.io/badge/Linux-Network%20Namespaces-FCC624?style=flat-square&logo=linux&logoColor=black)
![nftables](https://img.shields.io/badge/Firewall-nftables%20%2B%20conntrack-264653?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.x-3776AB?style=flat-square&logo=python&logoColor=white)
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

All four nodes and three subnets run natively on one Linux machine via `ip netns`:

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

## Quick Start

### 1. One-Time Installation & Test Data Setup
```bash
sudo ./scripts/00_install.sh      # Install vsftpd, nginx, nftables, tshark & conntrack tools
sudo ./scripts/01_prepare.sh      # Create ftpuser & generate 1 MB, 10 MB, 100 MB test files in /srv/ftpdata
