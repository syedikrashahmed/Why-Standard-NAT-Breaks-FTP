#!/usr/bin/env python3
"""
myftp.py - minimal FTP client written with raw sockets (RFC 959).
Supports: USER, PASS, TYPE, PASV, PORT, LIST, RETR, STOR, QUIT
Active mode  : client listens, tells the server where with PORT h1,h2,h3,h4,p1,p2
Passive mode : server listens, tells the client where with the PASV reply (227)

Examples (run inside the client namespace):
  sudo ip netns exec ns-client python3 client/myftp.py --host 10.20.0.10 --mode passive list
  sudo ip netns exec ns-client python3 client/myftp.py --host 10.20.0.10 --mode active get file_1MB.bin --out /tmp/x.bin
  sudo ip netns exec ns-client python3 client/myftp.py --host 10.20.0.10 put /tmp/x.bin --remote up.bin
Add --json for one machine-readable result line, --quiet to hide the protocol trace.
"""
import argparse, hashlib, json, random, re, socket, sys, time


class FTPError(Exception):
    pass


class MiniFTP:
    def __init__(self, host, port=21, mode="passive", timeout=10.0, verbose=True,
                 advertise_ip=None, active_ports=(40000, 40100)):
        self.host, self.port, self.mode = host, port, mode
        self.timeout, self.verbose = timeout, verbose
        self.advertise_ip = advertise_ip
        self.active_ports = active_ports
        self.sock = self.rfile = None
        self.t = {}
        self._t0 = time.perf_counter()

    def log(self, arrow, text):
        if self.verbose:
            print(f"[{time.perf_counter() - self._t0:8.4f}s] {arrow} {text}", file=sys.stderr)

    def _readline(self):
        try:
            raw = self.rfile.readline()
        except socket.timeout:
            raise FTPError("timeout waiting for reply on control connection")
        except OSError as e:
            raise FTPError(f"control connection error: {e}")
        if not raw:
            raise FTPError("control connection closed by server")
        return raw.decode("latin-1").rstrip("\r\n")

    def read_reply(self):
        """Returns (code:int, full_text). Handles multi-line replies (123-... / 123 ...)."""
        lines = [self._readline()]
        if len(lines[0]) >= 4 and lines[0][3] == "-":
            code = lines[0][:3]
            while True:
                nxt = self._readline()
                lines.append(nxt)
                if nxt.startswith(code + " "):
                    break
        for l in lines:
            self.log("<-", l)
        try:
            code = int(lines[0][:3])
        except ValueError:
            raise FTPError(f"bad reply: {lines[0]}")
        return code, "\n".join(lines)

    def cmd(self, line, expect=None):
        self.log("->", "PASS ****" if line.startswith("PASS") else line)
        try:
            self.sock.sendall((line + "\r\n").encode("latin-1"))
        except OSError as e:
            raise FTPError(f"send failed: {e}")
        code, text = self.read_reply()
        if expect and not any(str(code).startswith(e) for e in expect):
            raise FTPError(f"{line.split()[0]} -> {text.splitlines()[0]}")
        return code, text

    def connect_and_login(self, user, password):
        self._t0 = time.perf_counter()
        t = time.perf_counter()
        try:
            self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except socket.timeout:
            raise FTPError("timeout connecting to control port 21")
        except OSError as e:
            raise FTPError(f"control connect failed: {e}")
        self.t["tcp_connect_s"] = time.perf_counter() - t
        self.sock.settimeout(self.timeout)
        self.rfile = self.sock.makefile("rb")
        self.read_reply()
        self.cmd(f"USER {user}", ("331", "230"))
        self.cmd(f"PASS {password}", ("230",))
        self.t["login_s"] = time.perf_counter() - self._t0
        self.cmd("TYPE I", ("200",))

    def quit(self):
        try:
            self.sock.sendall(b"QUIT\r\n")
            self.read_reply()
        except Exception:
            pass

    def close(self):
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass

    def _listen(self):
        lo, hi = self.active_ports
        ports = list(range(lo, hi + 1))
        random.shuffle(ports)
        for p in ports:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", p))
                s.listen(1)
                return s
            except OSError:
                s.close()
        raise FTPError("no free port in active range")

    def _open_data(self, transfer_cmd):
        """Negotiates the data connection (PASV or PORT), sends the transfer command, returns data socket."""
        t_start = time.perf_counter()
        if self.mode == "passive":
            _, text = self.cmd("PASV", ("227",))
            m = re.search(r"(\d+),(\d+),(\d+),(\d+),(\d+),(\d+)", text)
            if not m:
                raise FTPError(f"cannot parse PASV reply: {text}")
            n = [int(x) for x in m.groups()]
            ip, port = ".".join(map(str, n[:4])), n[4] * 256 + n[5]
            self.log("..", f"server says: connect to data endpoint {ip}:{port}")
            try:
                data = socket.create_connection((ip, port), timeout=self.timeout)
            except socket.timeout:
                raise FTPError(f"timeout connecting to passive data endpoint {ip}:{port}")
            except OSError as e:
                raise FTPError(f"passive data connect to {ip}:{port} failed: {e}")
            self.cmd(transfer_cmd, ("125", "150"))
        else:
            listener = self._listen()
            ip = self.advertise_ip or self.sock.getsockname()[0]
            port = listener.getsockname()[1]
            self.log("..", f"listening on {port}, advertising {ip}:{port} in PORT")
            try:
                self.cmd(f"PORT {ip.replace('.', ',')},{port >> 8},{port & 255}", ("200",))
                self.cmd(transfer_cmd, ("125", "150"))
                listener.settimeout(self.timeout)
                data, peer = listener.accept()
                self.log("..", f"server connected to data port from {peer[0]}:{peer[1]}")
            except socket.timeout:
                raise FTPError("timeout waiting for server to open active data connection")
            finally:
                listener.close()
        self.t["data_setup_s"] = time.perf_counter() - t_start
        data.settimeout(self.timeout)
        return data

    def _finish(self):
        code, text = self.read_reply()
        if code != 226 and code != 250:
            raise FTPError(f"transfer not completed: {text.splitlines()[0]}")

    def list(self, path=""):
        data = self._open_data(f"LIST {path}".strip())
        chunks = []
        try:
            while True:
                c = data.recv(65536)
                if not c:
                    break
                chunks.append(c)
        except socket.timeout:
            raise FTPError("timeout during data transfer")
        finally:
            data.close()
        self._finish()
        self.t["total_s"] = time.perf_counter() - self._t0
        return b"".join(chunks).decode("latin-1")

    def retr(self, remote, local):
        data = self._open_data(f"RETR {remote}")
        t_data = time.perf_counter()
        h, total = hashlib.sha256(), 0
        try:
            with open(local, "wb") as f:
                while True:
                    c = data.recv(65536)
                    if not c:
                        break
                    f.write(c); h.update(c); total += len(c)
        except socket.timeout:
            raise FTPError("timeout during data transfer")
        finally:
            data.close()
        self._finish()
        now = time.perf_counter()
        self.t["transfer_s"] = now - t_data
        self.t["total_s"] = now - self._t0
        return {"bytes": total, "sha256": h.hexdigest()}

    def stor(self, local, remote):
        data = self._open_data(f"STOR {remote}")
        t_data = time.perf_counter()
        h, total = hashlib.sha256(), 0
        try:
            with open(local, "rb") as f:
                while True:
                    c = f.read(65536)
                    if not c:
                        break
                    data.sendall(c); h.update(c); total += len(c)
        except socket.timeout:
            raise FTPError("timeout during data transfer")
        finally:
            data.close()
        self._finish()
        now = time.perf_counter()
        self.t["transfer_s"] = now - t_data
        self.t["total_s"] = now - self._t0
        return {"bytes": total, "sha256": h.hexdigest()}


def main():
    ap = argparse.ArgumentParser(description="Minimal raw-socket FTP client")
    ap.add_argument("--host", required=True)
    ap.add_argument("--port", type=int, default=21)
    ap.add_argument("--user", default="ftpuser")
    ap.add_argument("--password", default="ftppass")
    ap.add_argument("--mode", choices=["active", "passive"], default="passive")
    ap.add_argument("--timeout", type=float, default=10.0, help="per-step socket timeout (s)")
    ap.add_argument("--advertise-ip", help="IP to put in PORT (default: our own address)")
    ap.add_argument("--json", action="store_true", help="print one JSON result line on stdout")
    ap.add_argument("--quiet", action="store_true", help="hide protocol trace")
    sub = ap.add_subparsers(dest="op", required=True)
    s = sub.add_parser("list"); s.add_argument("path", nargs="?", default="")
    s = sub.add_parser("get");  s.add_argument("remote"); s.add_argument("--out", required=True)
    s = sub.add_parser("put");  s.add_argument("local"); s.add_argument("--remote", required=True)
    a = ap.parse_args()

    c = MiniFTP(a.host, a.port, a.mode, a.timeout, verbose=not a.quiet, advertise_ip=a.advertise_ip)
    res = {"ok": False, "mode": a.mode, "op": a.op}
    try:
        c.connect_and_login(a.user, a.password)
        if a.op == "list":
            listing = c.list(a.path)
            if not a.json:
                print(listing)
            res["bytes"] = len(listing)
        elif a.op == "get":
            res.update(c.retr(a.remote, a.out))
        else:
            res.update(c.stor(a.local, a.remote))
        c.quit()
        res["ok"] = True
    except FTPError as e:
        res["error"] = str(e)
    finally:
        c.close()
    res.update({k: round(v, 6) for k, v in c.t.items()})
    if a.json:
        print(json.dumps(res))
    else:
        print("RESULT:", "OK" if res["ok"] else f"FAILED - {res.get('error')}", file=sys.stderr)
        print(json.dumps(res, indent=2), file=sys.stderr)
    sys.exit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
