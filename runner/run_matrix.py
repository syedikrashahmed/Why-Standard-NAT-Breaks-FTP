#!/usr/bin/env python3
"""
Runs the whole NAT test matrix automatically and writes results/results.csv.
Run from the project folder, with sudo:

   sudo python3 runner/run_matrix.py                         # everything: 1,10,100 MB x 3 runs
   sudo python3 runner/run_matrix.py --sizes 1 --runs 1      # quick smoke test (do this first!)
   sudo python3 runner/run_matrix.py --cells A-off A-on      # only some cells
   sudo python3 runner/run_matrix.py --rtt 100 --loss 2 --rate 20 --sizes 1 10 --out results/netem.csv
"""
import argparse, csv, datetime, hashlib, json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
CLIENT = os.path.join(ROOT, "client", "myftp.py")
PCAPS = os.path.join(ROOT, "pcaps")
CTDIR = os.path.join(ROOT, "results", "conntrack")
DL = "/tmp/natdl"

CELLS = [
    ("baseline",       "baseline", "n/a",              "10.20.0.10",  None,          ["active", "passive", "http"]),
    ("A-off",          "A-off",    "off",              "10.20.0.10",  None,          ["active", "passive", "http"]),
    ("A-on",           "A-on",     "on",               "10.20.0.10",  None,          ["active", "passive"]),
    ("B-off",          "B-off",    "off",              "203.0.113.1", None,          ["active", "passive", "http"]),
    ("B-on",           "B-on",     "on",               "203.0.113.1", None,          ["active", "passive"]),
    ("B-off-pasvaddr", "B-off",    "off+pasv_address", "203.0.113.1", "203.0.113.1", ["passive"]),
]
FIELDS = ["ts", "scenario", "helper", "mode", "size_mb", "run", "rtt_ms", "loss_pct", "ok", "sha_ok", "error",
          "tcp_connect_s", "login_s", "data_setup_s", "transfer_s", "total_s",
          "throughput_mbps", "overall_mbps", "syn_conns", "ct_r1", "ct_r2"]


def run(cmd, timeout=None):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def ns(name, *a):
    return ["ip", "netns", "exec", f"ns-{name}", *a]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def expected_sums():
    d = {}
    with open("/srv/ftpdata/SHA256SUMS") as f:
        for line in f:
            h, n = line.split()
            d[n] = h
    return d


def do_ftp(ip, mode, fname, local, a):
    cmd = ns("client", "python3", CLIENT, "--host", ip, "--mode", mode, "--timeout", str(a.step_timeout),
             "--json", "--quiet", "get", fname, "--out", local)
    try:
        cp = run(cmd, timeout=a.run_timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "runner timeout (hang)"}
    try:
        return json.loads(cp.stdout.strip().splitlines()[-1])
    except Exception:
        return {"ok": False, "error": "client crashed: " + cp.stderr.strip()[-150:]}


def do_http(ip, fname, local, a):
    fmt = "%{http_code} %{time_connect} %{time_starttransfer} %{time_total} %{size_download}"
    cmd = ns("client", "curl", "-s", "-o", local, "-w", fmt, "--max-time", str(a.run_timeout),
             f"http://{ip}/{fname}")
    cp = run(cmd)
    try:
        code, tc, ts, tt, sz = cp.stdout.split()
        tc, ts, tt = float(tc), float(ts), float(tt)
    except Exception:
        return {"ok": False, "error": f"curl failed (exit {cp.returncode})"}
    if code != "200":
        return {"ok": False, "error": f"HTTP {code}"}
    res = {"ok": True, "bytes": int(sz), "tcp_connect_s": tc, "data_setup_s": ts - tc,
           "transfer_s": tt - ts, "total_s": tt}
    if os.path.exists(local):
        res["sha256"] = sha256_file(local)
    return res


def count_syn_conns(pcap):
    cp = run(["tshark", "-r", pcap, "-Y", "tcp.flags.syn==1 && tcp.flags.ack==0", "-T", "fields",
              "-e", "ip.src", "-e", "tcp.srcport", "-e", "ip.dst", "-e", "tcp.dstport"])
    if cp.returncode != 0:
        return ""
    return len(set(l for l in cp.stdout.splitlines() if l.strip()))


def ct_count(nsname):
    cp = run(ns(nsname, "conntrack", "-C"))
    try:
        return int(cp.stdout.strip())
    except Exception:
        return ""


def one_run(cell, mode, size, runno, a, expected):
    label, scen, helper, ip, pasv, _ = cell
    fname = f"file_{size}MB.bin"
    base = f"{label}_{mode}_{size}MB_run{runno}"
    local = os.path.join(DL, base + ".bin")
    run(ns("r1", "conntrack", "-F")); run(ns("r2", "conntrack", "-F"))
    run(["sync"])
    try:
        with open("/proc/sys/vm/drop_caches", "w") as f:
            f.write("3")
    except Exception:
        pass
    caps = []
    for nsn, iface in (("r1", "r1-lan"), ("r1", "r1-wan"), ("r2", "r2-lan")):
        pf = os.path.join(PCAPS, f"{base}_{iface}.pcap")
        p = subprocess.Popen(ns(nsn, "tcpdump", "-i", iface, "-s", "128", "-U", "-Z", "root", "-w", pf),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        caps.append((p, pf, iface))
    time.sleep(0.8)

    res = do_http(ip, fname, local, a) if mode == "http" else do_ftp(ip, mode, fname, local, a)
    time.sleep(0.4)

    for r in ("r1", "r2"):
        cp = run(ns(r, "conntrack", "-L"))
        with open(os.path.join(CTDIR, f"{base}_{r}.txt"), "w") as f:
            f.write(cp.stdout + cp.stderr)
    ct1, ct2 = ct_count("r1"), ct_count("r2")

    for p, _, _ in caps:
        p.terminate()
    for p, _, _ in caps:
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()
    syn = count_syn_conns([pf for _, pf, i in caps if i == "r2-lan"][0])

    ok = bool(res.get("ok"))
    sha_ok = ""
    if ok:
        sha_ok = (res.get("sha256") == expected[fname])
        ok = ok and sha_ok
    if os.path.exists(local):
        os.remove(local)
    size_bits = size * 1024 * 1024 * 8
    row = {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "scenario": label, "helper": helper,
           "mode": mode, "size_mb": size, "run": runno, "rtt_ms": a.rtt, "loss_pct": a.loss,
           "ok": int(ok), "sha_ok": sha_ok, "error": res.get("error", "" if ok else "checksum mismatch"),
           "syn_conns": syn, "ct_r1": ct1, "ct_r2": ct2}
    for k in ("tcp_connect_s", "login_s", "data_setup_s", "transfer_s", "total_s"):
        if k in res:
            row[k] = round(res[k], 6)
    if ok and row.get("transfer_s"):
        row["throughput_mbps"] = round(size_bits / row["transfer_s"] / 1e6, 2)
    if ok and row.get("total_s"):
        row["overall_mbps"] = round(size_bits / row["total_s"] / 1e6, 2)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", type=int, nargs="+", default=[1, 10, 100])
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--cells", nargs="+", default=[c[0] for c in CELLS])
    ap.add_argument("--step-timeout", type=float, default=10, help="client per-step timeout (s)")
    ap.add_argument("--run-timeout", type=float, default=120, help="hard limit per transfer (s)")
    ap.add_argument("--rtt", type=float, default=0)
    ap.add_argument("--loss", type=float, default=0)
    ap.add_argument("--rate", type=float, default=0, help="Mbit/s cap (0 = none)")
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "results.csv"))
    a = ap.parse_args()

    if os.geteuid() != 0:
        sys.exit("Run with sudo")
    if "ns-client" not in run(["ip", "netns", "list"]).stdout:
        sys.exit("Namespaces missing - run: sudo ./scripts/setup.sh")
    os.makedirs(PCAPS, exist_ok=True); os.makedirs(CTDIR, exist_ok=True); os.makedirs(DL, exist_ok=True)
    expected = expected_sums()

    if a.rtt or a.loss or a.rate:
        run(["bash", os.path.join(SCRIPTS, "netem.sh"), "set", str(a.rtt), str(a.loss), str(a.rate)])
    else:
        run(["bash", os.path.join(SCRIPTS, "netem.sh"), "clear"])

    new = not os.path.exists(a.out)
    out = open(a.out, "a", newline="")
    w = csv.DictWriter(out, fieldnames=FIELDS)
    if new:
        w.writeheader()

    cur_pasv = "unset"
    try:
        for cell in CELLS:
            if cell[0] not in a.cells:
                continue
            label, scen, helper, ip, pasv, modes = cell
            print(f"\n===== {label}  (helper={helper}, server={ip}) =====")
            r = run(["bash", os.path.join(SCRIPTS, "scenario.sh"), scen])
            if r.returncode != 0:
                print(r.stdout, r.stderr); sys.exit("scenario setup failed")
            if pasv != cur_pasv:
                run(["bash", os.path.join(SCRIPTS, "services.sh"), "start"] + ([pasv] if pasv else []))
                cur_pasv = pasv
            for mode in modes:
                for size in a.sizes:
                    for n in range(1, a.runs + 1):
                        row = one_run(cell, mode, size, n, a, expected)
                        w.writerow(row); out.flush()
                        st = "OK  " if row["ok"] else "FAIL"
                        extra = f"{row.get('throughput_mbps', '')} Mbit/s" if row["ok"] else row["error"]
                        print(f"[{label:14} {mode:7} {size:>3}MB run{n}] {st} {extra}")
    finally:
        run(["bash", os.path.join(SCRIPTS, "netem.sh"), "clear"])
        run(["bash", os.path.join(SCRIPTS, "services.sh"), "start"])
        out.close()
        if os.environ.get("SUDO_UID"):
            uid, gid = int(os.environ["SUDO_UID"]), int(os.environ.get("SUDO_GID", os.environ["SUDO_UID"]))
            for root_dir in (os.path.join(ROOT, "results"), PCAPS):
                for dp, dn, fn in os.walk(root_dir):
                    for x in dn + fn:
                        try: os.chown(os.path.join(dp, x), uid, gid)
                        except Exception: pass
    print("\nDone ->", a.out, "\nNext: python3 runner/summarize.py")


if __name__ == "__main__":
    main()
