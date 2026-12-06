import csv
from pathlib import Path
from flask import Flask, jsonify, render_template, request

BASE_DIR = Path(__file__).resolve().parent
SUMMARY_CSV = BASE_DIR / "results" / "summary.csv"

app = Flask(__name__, template_folder=str(BASE_DIR / "templates"))

SCENARIO_INFO = {
    "baseline": {
        "title": "Baseline — Direct Routing (No NAT)",
        "r1_role": "Plain Router (No NAT)",
        "r2_role": "Plain Router (No NAT)",
        "explanation": "Packets route directly between 192.168.1.10 and 10.20.0.10 with no address translation. Active FTP, Passive FTP, and HTTP all succeed.",
        "packet_story": {
            "active": "Client sends PORT 192,168,1,10,... → Server connects back to 192.168.1.10 directly → Succeeds.",
            "passive": "Server replies 227 (10,20,0,10,...) → Client connects to 10.20.0.10 directly → Succeeds.",
            "http": "Single TCP connection from 192.168.1.10 to 10.20.0.10:80 → Succeeds.",
        },
    },
    "A-off": {
        "title": "Scenario A (ALG Off) — Client Behind R1 NAT",
        "r1_role": "SNAT / PAT Active • FTP Helper OFF",
        "r2_role": "Plain Router",
        "explanation": "R1 translates IP headers to 203.0.113.2, but does not inspect FTP payloads. Active FTP fails because the PORT command still contains the private LAN IP 192.168.1.10.",
        "packet_story": {
            "active": "R1 LAN sees PORT 192,168,1,10 → R1 WAN still sends PORT 192,168,1,10 (unrewritten) → Server rejects with 500 Illegal PORT command.",
            "passive": "Client initiates both control and data connections outbound through R1 NAT → Succeeds.",
            "http": "Client initiates outbound TCP connection to 10.20.0.10:80 through R1 NAT → Succeeds.",
        },
    },
    "A-on": {
        "title": "Scenario A (ALG On) — Client Behind R1 NAT + FTP Helper",
        "r1_role": "SNAT / PAT Active • nf_nat_ftp ON",
        "r2_role": "Plain Router",
        "explanation": "With the nf_nat_ftp helper enabled on R1, the router inspects FTP control traffic and rewrites the private IP inside PORT commands to R1's WAN IP (203.0.113.2).",
        "packet_story": {
            "active": "R1 LAN sees PORT 192,168,1,10 → R1 rewrites payload on WAN to PORT 203,0,113,2 → Server connects back to R1 → Succeeds.",
            "passive": "Outbound control and data flows both succeed normally through R1 NAT.",
            "http": "Outbound TCP connection to 10.20.0.10:80 succeeds normally.",
        },
    },
    "B-off": {
        "title": "Scenario B (ALG Off) — Server Behind R2 DNAT",
        "r1_role": "Plain Router",
        "r2_role": "DNAT / Port-Forward • FTP Helper OFF",
        "explanation": "The server sits behind R2's public IP (203.0.113.1). Without an FTP helper or explicit pasv_address, Passive FTP advertises the unreachable internal server IP (10.20.0.10).",
        "packet_story": {
            "active": "Client connects to 203.0.113.1:21 and advertises reachable client IP in PORT → Works when port-forwarding is active.",
            "passive": "Server replies 227 (10,20,0,10,...) unrewritten → Client cannot reach private 10.20.0.10 → Blocked.",
            "http": "Client connects to 203.0.113.1:80 forwarded by R2 DNAT to 10.20.0.10:80.",
        },
    },
    "B-on": {
        "title": "Scenario B (ALG On) — Server Behind R2 DNAT + FTP Helper",
        "r1_role": "Plain Router",
        "r2_role": "DNAT / Port-Forward • nf_nat_ftp ON",
        "explanation": "R2's FTP conntrack helper rewrites the server's 227 PASV reply from 10.20.0.10 to R2's public IP (203.0.113.1) and opens the dynamic data port.",
        "packet_story": {
            "active": "Control connection forwarded via 203.0.113.1:21; server opens data connection back to client.",
            "passive": "Server sends 227 (10,20,0,10) → R2 rewrites to 227 (203,0,113,1) → Client connects to R2 WAN → Succeeds.",
            "http": "Standard HTTP traffic forwarded via R2 DNAT.",
        },
    },
    "B-off-pasvaddr": {
        "title": "Scenario B — ALG Off + vsftpd pasv_address Fix",
        "r1_role": "Plain Router",
        "r2_role": "DNAT (Static Port Range Forwarded)",
        "explanation": "Instead of relying on a router ALG, vsftpd is configured with pasv_address=203.0.113.1 so the server itself advertises R2's public WAN IP in PASV responses.",
        "packet_story": {
            "active": "Not tested in this configuration (focuses on Passive FTP application-level fix).",
            "passive": "vsftpd directly sends 227 (203,0,113,1,...) → No router ALG needed → Client connects cleanly.",
            "http": "Not applicable (FTP-specific configuration fix).",
        },
    },
}


def load_summary_rows():
    if not SUMMARY_CSV.exists():
        return []
    with SUMMARY_CSV.open("r", encoding="utf-8", errors="replace") as f:
        return list(csv.DictReader(f))


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/data")
def api_data():
    scenario = request.args.get("scenario", "A-off")
    mode = request.args.get("mode", "active")
    size = request.args.get("size", "100")

    rows = load_summary_rows()
    clean_rows = [
        r for r in rows if r.get("rtt_ms", "0") == "0" and r.get("loss_pct", "0") == "0"
    ]

    selected = next(
        (
            r
            for r in clean_rows
            if r["scenario"] == scenario and r["mode"] == mode and r["size_mb"] == size
        ),
        None,
    )

    info = SCENARIO_INFO.get(scenario, SCENARIO_INFO["baseline"])
    packet_flow = info["packet_story"].get(mode, "")

    scenarios_order = ["baseline", "A-off", "A-on", "B-off", "B-on", "B-off-pasvaddr"]
    matrix = []
    for sc in scenarios_order:
        entry = {"scenario": sc}
        for m in ("active", "passive", "http"):
            match = next(
                (r for r in clean_rows if r["scenario"] == sc and r["mode"] == m and r["size_mb"] == size),
                None,
            )
            if not match:
                entry[m] = {"state": "N/A", "label": "—", "thr": "—"}
            else:
                ok = int(match["ok_runs"] or 0)
                tot = int(match["runs"] or 0)
                thr = f"{float(match['thr_mean']):.1f} Mbps" if match.get("thr_mean") else "—"
                if ok == tot and tot > 0:
                    state = "PASS"
                elif ok == 0:
                    state = "FAIL"
                else:
                    state = "PARTIAL"
                entry[m] = {"state": state, "label": f"{state} ({ok}/{tot})", "thr": thr}
        matrix.append(entry)

    resp = jsonify(
        {
            "scenario": scenario,
            "mode": mode,
            "size": size,
            "info": info,
            "packet_flow": packet_flow,
            "selected": selected,
            "matrix": matrix,
        }
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
