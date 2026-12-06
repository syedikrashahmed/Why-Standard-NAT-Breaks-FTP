#!/usr/bin/env python3
"""Reference check with Python's ftplib.
   sudo ip netns exec ns-client python3 client/ftplib_check.py 10.20.0.10 file_1MB.bin"""
import hashlib, sys
from ftplib import FTP
host, fname = sys.argv[1], sys.argv[2]
for passive in (True, False):
    ftp = FTP(); ftp.connect(host, 21, timeout=10); ftp.login("ftpuser", "ftppass"); ftp.set_pasv(passive)
    h = hashlib.sha256()
    ftp.retrbinary(f"RETR {fname}", h.update)
    ftp.quit()
    print(("passive" if passive else "active "), "ftplib sha256:", h.hexdigest())
