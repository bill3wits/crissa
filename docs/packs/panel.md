# Crissa Control Panel pack

Created with Grok.

## Licences and credits

- `LICENSE`: the Apache License 2.0, for the source code in this pack. Versions 1.0.0 to 1.0.7 were released under the MIT License.
- `NOTICE`: says this software includes Crissa by Rocks Cry Out Labs, LLC. If you pass on this software or something built from it, keep that notice.
- `CREDITS.md`: who and what made her, starting with Grok Imagine.
- `THIRD-PARTY-NOTICES.md`: third-party code and the tools used to build the data.

It carries the Control Panel: one page (`display/crissa-panel.html`, served by
`scripts/crissa-panel-server.py` on 127.0.0.1:8097) that shows every service of this install, restarts,
starts and stops them, reads their journal and unit script, and carries All OS Off / Turn On All Services
(`scripts/crissa-os-power`) with an optional Park GPU step. It finds its services by its own rules (units named
`crissa-*`, or run from this folder, or named in its unit notes); it ships no list of anyone's services.
Python standard library and systemd; no GPU, nothing to install.

    python3 scripts/crissa-panel-server.py            # then open http://127.0.0.1:8097/
    python3 scripts/crissa-panel-server.py --unit     # prints a systemd user unit for it

Settings: `config/crissa-panel.json`, then `<state>/panel.json` (`~/.crissa`; `CRISSA_HOME` moves it).
`CRISSA_PORT_PANEL` or `CRISSA_PORT_OFFSET` moves the port.

Built from ref `6be3973a57fb5887eb296330aa3a01c9d7fe6f69` by `scripts/crissa-export.py`.
