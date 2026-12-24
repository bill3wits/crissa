#!/usr/bin/env bash
# DREAM TIMER install (build 30). A user unit, no root.  install | live | report | undo | status
#   install  copy the two units (KIT_ROOT filled in) to ~/.config/systemd/user, enable the timer; report-only
#   live     drop-in zz-on.conf sets CRISSA_DREAM=on (HIS YES: keeps go to memories / Hindsight, proposals to the to-do list, Scratch purged after a copy)
#   report   remove that drop-in
#   undo     disable the timer, remove the units and the drop-in (memory/dream/ is kept)
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$HERE/.." && pwd)
U="$HOME/.config/systemd/user"; D="$U/crissa-dream.service.d"
case "${1:-}" in
install)
  mkdir -p "$U"
  sed "s#@KIT_ROOT@#$ROOT#" "$ROOT/config/dream/crissa-dream.service" > "$U/crissa-dream.service.new" && mv "$U/crissa-dream.service.new" "$U/crissa-dream.service"
  cp "$ROOT/config/dream/crissa-dream.timer" "$U/crissa-dream.timer"
  systemctl --user daemon-reload && systemctl --user enable --now crissa-dream.timer; bash "$0" status ;;
live)   mkdir -p "$D"; printf '[Service]\nEnvironment=CRISSA_DREAM=on\n' > "$D/zz-on.conf"; systemctl --user daemon-reload; bash "$0" status ;;
report) rm -f "$D/zz-on.conf"; systemctl --user daemon-reload; bash "$0" status ;;
undo)   systemctl --user disable --now crissa-dream.timer 2>/dev/null; rm -rf "$U/crissa-dream.service" "$U/crissa-dream.timer" "$D"; systemctl --user daemon-reload; echo removed ;;
status) systemctl --user list-timers crissa-dream.timer --no-pager 2>/dev/null | head -3; ls "$D" 2>/dev/null ;;
*) echo "usage: $0 install | live | report | undo | status"; exit 2 ;;
esac
