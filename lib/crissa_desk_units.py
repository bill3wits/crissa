"""The desk's nightly timer units (pure text; the one source for lib/crissa_service, scripts/desk-round.py and desk_round). The same two units for every
install; the pass's own start check reads the User's setting (tools settings, key `desk`), so the timer does nothing until it says on."""
TIMER = "crissa-desk-nightly.timer"
SERVICE = "crissa-desk-nightly.service"


def timer_text() -> str:
    return ("[Unit]\nDescription=The desk: the nightly check (does nothing until the User's setting says on)\n\n[Timer]\n"
            "OnCalendar=*-*-* *:00,15,30,45:00\nPersistent=false\nAccuracySec=1min\n\n[Install]\nWantedBy=timers.target\n")


def service_text(script: str, python: str = "/usr/bin/python3") -> str:
    return ("[Unit]\nDescription=The desk: one nightly pass (guards inside: setting, quiet, heat, Office, lock)\n\n[Service]\nType=oneshot\nEnvironment=ORT_DISABLE_TELEMETRY=1\n"
            "ExecStart=/usr/bin/systemd-run --user --scope -p CPUQuota=300%%%% --quiet %s %s --nightly\nTimeoutStartSec=3600\n" % (python, script))      # %% in a unit file is one percent sign (systemd specifiers)
