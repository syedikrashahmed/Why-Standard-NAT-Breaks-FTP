#!/bin/bash
# Creates the FTP user and the 1/10/100 MB test files.  Run ONCE:  sudo ./scripts/01_prepare.sh
set -e
[ "$EUID" -eq 0 ] || { echo "Run with sudo"; exit 1; }
id ftpuser >/dev/null 2>&1 || useradd -m -d /srv/ftpdata -s /bin/bash ftpuser
echo 'ftpuser:ftppass' | chpasswd
mkdir -p /srv/ftpdata /var/run/vsftpd/empty
chmod 755 /srv/ftpdata
cd /srv/ftpdata
for s in 1 10 100; do
  [ -f file_${s}MB.bin ] || head -c ${s}M /dev/urandom > file_${s}MB.bin
done
sha256sum file_*MB.bin > SHA256SUMS
chown -R ftpuser:ftpuser /srv/ftpdata
ls -lh /srv/ftpdata
cat /srv/ftpdata/SHA256SUMS
