#!/usr/bin/env bash
# HEAT GOVERNOR install (build 30). Needs root: Setup asks the person ONE yes before running `install`.
#   install  copy the program, install the unit, start it REPORT-ONLY (logs what it would do, changes nothing)
#   live     let it act (drop-in sets CRISSA_HEAT_GOVERNOR_REPORT_ONLY=0)
#   report   back to report-only
#   undo     stop, give every CPU its original top speed back, remove everything
#   status   service state, state file, last log lines
# Thresholds: HIGH = Tjmax - 7, LOW = Tjmax - 15 (Tjmax from the chip, a table, or CRISSA_HEAT_GOVERNOR_TJMAX_C in a drop-in).
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
LIB=/usr/local/lib/crissa-heat-governor
UNIT=/etc/systemd/system/crissa-heat-governor.service
DROP=/etc/systemd/system/crissa-heat-governor.service.d
SRC_PY="$HERE/crissa-heat-governor.py"; [ -f "$SRC_PY" ] || SRC_PY="$HERE/../scripts/crissa-heat-governor.py"
SRC_UNIT="$HERE/crissa-heat-governor.service"; [ -f "$SRC_UNIT" ] || SRC_UNIT="$HERE/../config/heat-governor/crissa-heat-governor.service"
case "${1:-}" in
install)
  sudo install -D -m 755 -o root -g root "$SRC_PY" "$LIB/crissa-heat-governor.py" || exit 1
  sudo install -m 644 -o root -g root "$SRC_UNIT" "$UNIT" || exit 1
  sudo systemctl daemon-reload
  sudo systemctl enable --now crissa-heat-governor.service
  sleep 3; bash "$0" status ;;
live)
  sudo install -d "$DROP"
  printf '[Service]\nEnvironment=CRISSA_HEAT_GOVERNOR_REPORT_ONLY=0\n' | sudo tee "$DROP/zz-live.conf" >/dev/null
  sudo systemctl daemon-reload; sudo systemctl restart crissa-heat-governor.service
  sleep 3; bash "$0" status ;;
report)
  sudo rm -f "$DROP/zz-live.conf"
  sudo systemctl daemon-reload; sudo systemctl restart crissa-heat-governor.service
  sleep 3; bash "$0" status ;;
undo)
  sudo systemctl disable --now crissa-heat-governor.service 2>/dev/null
  [ -f "$LIB/crissa-heat-governor.py" ] && sudo /usr/bin/python3 -I "$LIB/crissa-heat-governor.py" --restore
  sudo rm -rf "$UNIT" "$DROP" "$LIB" /run/crissa-heat-governor.json /var/lib/crissa-heat-governor-orig.json
  sudo systemctl daemon-reload
  echo "removed; every CPU has its original top speed back" ;;
status)
  echo "service: $(systemctl is-active crissa-heat-governor.service 2>/dev/null) / at boot: $(systemctl is-enabled crissa-heat-governor.service 2>/dev/null)"
  cat /run/crissa-heat-governor.json 2>/dev/null; echo
  tail -n 5 /var/log/crissa-heat-governor.log 2>/dev/null | cut -c1-220 ;;
*) echo "usage: $0 install | live | report | undo | status"; exit 2 ;;
esac
