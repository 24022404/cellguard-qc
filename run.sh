#!/usr/bin/env sh
# Visual QC Agent - chay mot lenh tren macOS/Linux:  sh run.sh   (hoac ./run.sh)
cd "$(dirname "$0")" || exit 1
for p in python3.12 python3.11 python3.10 python3 python; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,12) else 1)' 2>/dev/null; then
    exec "$p" run.py "$@"
  fi
done
echo "[LOI] Can Python 3.10, 3.11 hoac 3.12. Tai tai https://www.python.org/downloads/"
exit 1
