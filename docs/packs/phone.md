# Crissa phone module pack

Created with Grok.

## Licences and credits

- `LICENSE`: the Apache License 2.0, for the source code in this pack. Versions 1.0.0 to 1.0.7 were released under the MIT License.
- `NOTICE`: says this software includes Crissa by Rocks Cry Out Labs, LLC. If you pass on this software or something built from it, keep that notice.
- `CREDITS.md`: who and what made her, starting with Grok Imagine.
- `THIRD-PARTY-NOTICES.md`: third-party code and the tools used to build the data.

It carries the optional phone module (the User 2026-10-17: the companion web app ships inside the kit): Crissa on
your phone's browser, served by this install on port 8226 on your own Wi-Fi - `scripts/phone-app-server.py`, the web
app in `display/phone-app/`, the pack format (`lib/phone_pack.py`) and the mouth clock (`lib/phone_sheet.py`). Each
line is said by the install's own voice through its house-speak in render-only mode, so nothing plays on the
computer's speakers. Her phone loops are media in the library download (`<state home>/phone/packs`). How to start it,
let the phone in and add her to the home screen: `modules/phone/README.md`. Standard library only; no login, never
open the port to the internet.

Built from ref `6be3973a57fb5887eb296330aa3a01c9d7fe6f69` by `scripts/crissa-export.py`.
