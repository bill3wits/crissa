#!/usr/bin/env bash
# Crissa's card fan curve + speech power cap: ONE step, run by the person with sudo (it needs root). Nothing else in the kit runs it.
#   sudo bash scripts/card-fan-install.sh install     put the service in, start it, and start it at every boot
#   sudo bash scripts/card-fan-install.sh undo        stop it, give the card's fans and power back, remove every file
#   bash scripts/card-fan-install.sh status           what the card's fans and power are doing now (no root needed)
# The curve and the cap are in /etc/crissa-card-fan.json (after an edit: sudo systemctl restart crissa-card-fan).
# The log: journalctl -u crissa-card-fan
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
KIT=$(cd "$HERE/.." && pwd)
LIB=/usr/local/lib/crissa-card-fan
UNIT=/etc/systemd/system/crissa-card-fan.service
CONF=/etc/crissa-card-fan.json
PY=/usr/bin/python3
need_root() { [ "$(id -u)" = 0 ] || { echo "this step needs root: run it as   sudo bash scripts/card-fan-install.sh $1"; exit 1; }; }
case "${1:-}" in
install)
  need_root install
  # an NVIDIA card with a readable temperature and fans, or nothing is changed
  $PY -I "$HERE/card-fan-service.py" --status >/dev/null 2>&1 || { echo "no NVIDIA card with fans the driver can read here: nothing was installed"; exit 1; }
  install -D -m 755 -o root -g root "$HERE/card-fan-service.py" "$LIB/card-fan-service.py" || exit 1
  if [ ! -f "$CONF" ]; then
    # the drawn head's address comes from this kit's own port table, so a moved port is followed
    URL=$(cd "$KIT" && PYTHONPATH="$KIT/lib" $PY -I -c 'import sys; sys.path.insert(0, "lib"); import crissa_card_fan as f; print(f.health_url())' 2>/dev/null) || URL=""
    $PY -I - "$KIT/config/card-fan/card-fan.json" "$CONF" "$URL" <<'PYEOF' || exit 1
import json, sys
src, dst, url = sys.argv[1:4]
d = json.load(open(src))
d["speech_health_url"] = url
json.dump(d, open(dst, "w"), indent=2)
PYEOF
    chmod 644 "$CONF"
  fi
  install -m 644 -o root -g root "$KIT/config/card-fan/crissa-card-fan.service" "$UNIT" || exit 1
  systemctl daemon-reload
  systemctl enable --now crissa-card-fan.service
  sleep 3
  bash "$HERE/card-fan-install.sh" status ;;
undo)
  need_root undo
  systemctl disable --now crissa-card-fan.service 2>/dev/null
  [ -f "$LIB/card-fan-service.py" ] && $PY -I "$LIB/card-fan-service.py" --restore
  rm -f "$UNIT" "$CONF"
  rm -rf "$LIB"
  systemctl daemon-reload
  echo "removed; the card's own curve runs its fans and its own power limit is back" ;;
status)
  echo "service: $(systemctl is-active crissa-card-fan.service 2>/dev/null) / at boot: $(systemctl is-enabled crissa-card-fan.service 2>/dev/null)"
  $PY -I "$HERE/card-fan-service.py" --status
  [ -f "$CONF" ] && echo "curve: $(tr -d '\n ' < "$CONF")"
  journalctl -u crissa-card-fan --no-pager -n 5 2>/dev/null | cut -c1-160 ;;
*) echo "usage: sudo bash $0 install | undo   (status needs no root)"; exit 2 ;;
esac
