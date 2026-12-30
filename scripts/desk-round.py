#!/usr/bin/env python3
"""The desk's pass as a process (the nightly timer's and the on-request tool's).
  desk-round.py --nightly          the timer: runs only if the User's setting says so and every guard holds; otherwise exits 0 quietly
  desk-round.py --request          the tool's: one pass now (Office-with-a-document and heat still refuse)
  desk-round.py --install-timer [--unit-dir DIR] [--enable]   write the two unit files (the same for every install) into the user's systemd folder; --enable also
                                   runs `systemctl --user enable --now` on the timer. The kit's installer calls this once; the timer does nothing until the setting is on
  desk-round.py --units            print the timer and service unit text (the kit installs them for everyone; they do nothing until the setting is on)
  desk-round.py --check            say in one line what tonight's pass would do and how many items wait in the tray; nothing runs, nothing is written
  desk-round.py --night-tools      print the tools a night tool turn would be offered (derived from the manifests) and, for every other tool, why it is
                                   left out; nothing runs, nothing is written
  desk-round.py --request --would-use-tools   a pass by hand that ALSO notes, item by item, the tools the brain would use (the report stage of "tools
                                   overnight": no call is run; the desk page lists them). The nightly pass does this by the User's own setting.
The pass is its own process: started by the timer it is no child of the launcher, so it reads the kit's one switch file (config, the shipped defaults) and the
person's own tuned values itself, the way the launcher does at its start; a name already set in the environment wins.
Options: --player URL (the player, for the steps on the work page; request mode only), --share DIR (default: the file skill's share folder). The User's choices are data in <state home>/tools/settings.json (key `desk`)."""
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "modules" / "ear"))


def kit_switches() -> dict:
    """(12-24) The same switches as the launcher's children: the person's tuned values, then the kit's one switch file, each only where the
    environment has nothing set. Before the pass's code is loaded. A pack with no such file changes nothing. Never raises."""
    try:
        lib = str(ROOT / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import crissa_tuning
        import crissa_service
        os.environ.update(crissa_service.library_env())
        return crissa_tuning.apply()
    except Exception:  # noqa: BLE001
        return {}


def main(argv) -> int:
    kit_switches()
    from crissa_bridge import desk_round as D
    from crissa_bridge.home import HOME
    if "--units" in argv:
        print(D.timer_unit_text())
        print(D.service_unit_text(str(Path(__file__).resolve())))
        return 0
    if "--install-timer" in argv:
        if "--unit-dir" in argv:
            ud = Path(argv[argv.index("--unit-dir") + 1])
        else:
            sys.path.insert(0, str(ROOT / "lib"))
            import crissa_service
            ud = Path(crissa_service.unit_dir())
        ud.mkdir(parents=True, exist_ok=True)
        (ud / D._units().TIMER).write_text(D.timer_unit_text(), encoding="utf-8")
        (ud / D._units().SERVICE).write_text(D.service_unit_text(str(Path(__file__).resolve()), sys.executable), encoding="utf-8")
        print("wrote %s and %s" % (ud / D._units().TIMER, ud / D._units().SERVICE))
        if "--enable" in argv:
            import subprocess
            subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
            subprocess.run(["systemctl", "--user", "enable", "--now", D._units().TIMER], check=False)
        return 0
    if "--night-tools" in argv:                    # read-only: the derived list; no pass, no brain, no file
        names, left = D.night_tools_derived()
        offered = [((t.get("function") or {}).get("name")) for t in D.night_tool_schemas(names)]
        print("NIGHT TOOLS (the switch says %s; derived from the manifests): %s" % (D.night_tools_mode(), ", ".join(names) or "none"))
        print("OFFERED ON THIS INSTALL NOW (each tool's own switch on): %s" % (", ".join(offered) or "none"))
        print("LEFT OUT:")
        for n in sorted(left):
            print("  %s: %s" % (n, left[n]))
        return 0
    mode = "nightly" if "--nightly" in argv else "request"
    s = D.settings(HOME)
    if "--check" in argv:                          # read-only: what tonight's pass would do; no pass, no brain, no file
        why = D.nightly_block(HOME, time.time(), s=s) if D.on() else "the desk is switched off (CRISSA_DESK=0)"
        if "--share" in argv:
            share = Path(argv[argv.index("--share") + 1])
        else:
            from crissa_bridge import file_skill_call
            share = file_skill_call.share_roots()[0]
        n = len(D.pending(share)) if D.tray(share).is_dir() else 0
        print("the nightly pass %s; %d item%s waiting in %s" % (
            "would run now" if not why else "would not run now: " + why, n, "" if n == 1 else "s", D.tray(share)))
        return 0
    if mode == "nightly" and not (D.on() and D.nightly_honoured() and s.get("nightly") is True):
        return 0                                   # the timer is installed for everyone and does nothing until the User's setting says on
    cpus = s.get("cpus")
    if isinstance(cpus, list) and cpus:             # a pin only if the User set one
        try:
            os.sched_setaffinity(0, {int(c) for c in cpus})
        except (OSError, ValueError):
            pass
    if "--share" in argv:
        share = Path(argv[argv.index("--share") + 1])
    else:
        from crissa_bridge import file_skill_call
        share = file_skill_call.share_roots()[0]
    player = argv[argv.index("--player") + 1] if "--player" in argv else ""
    out = D.run_pass(HOME, share, mode=mode, steps=(D.make_poster(player) if (player and mode == "request") else None),
                     night_tools=True if "--would-use-tools" in argv else None)
    print(out.get("page") or out.get("why"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
