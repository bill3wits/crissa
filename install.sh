#!/usr/bin/env bash
# Install Crissa in this folder: a Python 3.12 environment (.venv), the Wall's and the modules' requirements, and each
# module's own first-use step (models are fetched on this machine and checked by sha256). Your settings live in
# ~/.crissa, never here. Fetches uv (https://docs.astral.sh/uv/) into ~/.local/bin when this computer has none.
set -euo pipefail
cd "$(dirname "$0")"
# The Wall's Qt glass (PySide6, about 251 MB, LGPL-3.0, from PyPI unmodified) is installed on Linux by default; --no-qt leaves
# it out and the Wall is the Tk glass (--qt is still accepted: it installs it on any machine).
DEFAULT_QT=0; [ "$(uname -s)" = Linux ] && DEFAULT_QT=1
QT=$DEFAULT_QT; for a in "$@"; do case "$a" in --qt) QT=1;; --no-qt) QT=0;; *) echo "install.sh: unknown option $a (known: --qt, --no-qt)"; exit 2;; esac; done
# No download caches left on your disk: pip and uv keep a copy of every wheel they fetch unless told not to
# (measured 2026-10-24: 5.6 GB after a GPU install). A re-run after a failure downloads again; nothing of yours is touched.
export PIP_NO_CACHE_DIR=1 UV_NO_CACHE=1
# uv: fetched here when this computer has none (the User 2026-10-29: "make it the first step in install script"), with
# uv's own installer, into ~/.local/bin - no sudo, and your shell files are left as they are. Only with no curl / wget or
# no network does the install stop, with the link. UV_INSTALL_DIR pins it there: with XDG_BIN_HOME or XDG_DATA_HOME set,
# uv's installer would put it elsewhere and this script would not find it (found 2026-12-03 on a fresh tiles install).
if ! command -v uv >/dev/null; then
  export PATH="$HOME/.local/bin:$PATH"
fi
if ! command -v uv >/dev/null; then
  echo "Fetching uv (the installer Crissa uses) into ~/.local/bin ..."
  if command -v curl >/dev/null; then curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 UV_INSTALL_DIR="$HOME/.local/bin" sh
  elif command -v wget >/dev/null; then wget -qO- https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 UV_INSTALL_DIR="$HOME/.local/bin" sh
  fi
  export PATH="$HOME/.local/bin:$PATH"
  command -v uv >/dev/null || { echo "install.sh could not fetch uv; install it, then run ./install.sh again: https://docs.astral.sh/uv/getting-started/installation/"; exit 1; }
fi
[ -f display/crissa-poses/inventory.json ] || { echo "Crissa's library is missing: run scripts/get-library.sh <version> first (the release download already carries it)."; exit 1; }
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
for m in voice oracle feed; do uv pip install --python .venv/bin/python -r requirements/$m.txt; done
if [ "$QT" = 1 ]; then
  QTLOCK="config/locks/wall-qt-linux-$(uname -m)-py312.txt"
  if [ -f "$QTLOCK" ]; then
    # pinned with sha256; the wheels need glibc >= 2.34 (x86-64) or 2.39 (Arm). If they cannot be installed here the Wall stays the Tk glass.
    if uv pip install --python .venv/bin/python --require-hashes --no-deps -r "$QTLOCK"; then
      echo "The Qt glass is installed and is Crissa's Wall. HOUSE_WALL_QT=0 in ~/.crissa goes back to the Tk glass (docs/CONFIGURATION.md)."
    else
      echo "install.sh: the Qt glass could not be installed on this computer; the Wall will be the Tk glass (docs/TROUBLESHOOTING.md)."
    fi
  else
    echo "install.sh: no Qt lock for $(uname -m) in this folder; the Wall will be the Tk glass."
  fi
fi
# BEGIN xcb-cursor check
# The Qt Wall needs one system library, libxcb-cursor.so.0. This only LOOKS and tells; it never installs a system package.
if [ "${QT:-1}" = 1 ] && [ "$(uname -s)" = Linux ] && command -v ldconfig >/dev/null 2>&1; then
  if ! ldconfig -p 2>/dev/null | grep -q 'libxcb-cursor\.so\.0'; then
    echo
    echo "Note: the system library libxcb-cursor.so.0 is missing on this computer."
    echo "Without it the Wall opens as the simpler Tk glass instead of the Qt Wall."
    echo "To add it on Debian or Ubuntu, run this one command, then start Crissa again:"
    echo "    sudo apt install libxcb-cursor0"
    echo "On other systems the package is usually called libxcb-cursor0 or xcb-util-cursor."
    echo "The install goes on without it."
    echo
  fi
fi
# END xcb-cursor check
# BEGIN pdf-ocr check
# Reading PDF documents uses poppler-utils (pdftotext / pdftoppm) or pypdf; reading scanned PDFs uses tesseract (Apache-2.0,
# never ocrmypdf). This check only LOOKS and offers the command for the User to run; it never installs a system package.
_HAS_PDF=0
if command -v pdftotext >/dev/null 2>&1; then
  _HAS_PDF=1
elif [ -x .venv/bin/python ] && .venv/bin/python -c "import pypdf" >/dev/null 2>&1; then
  _HAS_PDF=1
fi
_HAS_OCR=0
if command -v tesseract >/dev/null 2>&1 && command -v pdftoppm >/dev/null 2>&1; then
  _HAS_OCR=1
fi
if [ "$_HAS_PDF" = 0 ] || [ "$_HAS_OCR" = 0 ]; then
  echo
  if [ "$_HAS_PDF" = 0 ]; then
    echo "Note: no PDF reader (pdftotext from poppler-utils, or pypdf) was found on this computer."
    echo "Without one, Crissa cannot read PDF documents."
  fi
  if [ "$_HAS_OCR" = 0 ]; then
    echo "Note: local OCR (tesseract + pdftoppm) was not found on this computer."
    echo "Without tesseract (Apache-2.0), scanned image-only PDF pages cannot be read."
  fi
  if [ "$(uname -s)" = Darwin ]; then
    echo "If you want PDF reading and local OCR, run:"
    echo "    brew install poppler tesseract"
  else
    echo "If you want PDF reading and local OCR on Debian or Ubuntu, run:"
    if [ "$_HAS_PDF" = 0 ] && [ "$_HAS_OCR" = 0 ]; then
      echo "    sudo apt install poppler-utils tesseract-ocr"
    elif [ "$_HAS_PDF" = 0 ]; then
      echo "    sudo apt install poppler-utils"
    else
      echo "    sudo apt install tesseract-ocr"
    fi
  fi
  echo "The install goes on without them."
  echo
fi
# END pdf-ocr check
for s in modules/oracle/scripts/crissa-oracle.py modules/presence/scripts/crissa-presence.py modules/id/scripts/crissa-id.py \
         modules/ear/scripts/crissa-stt.py modules/voice/scripts/crissa-asr.py modules/voice/scripts/crissa-tts.py \
         scripts/crissa-voice-tier.py modules/render/scripts/crissa-render.py; do
  .venv/bin/python "$s" --install
done
# Crissa's knowledge lane (what Crissa recalls: this kit's docs, the release's docs, the files you approve): its own small env
# (about 156 MB, from a hash lock) and one embedding model (about 490 MB, sha256 checked), fetched once. Without the
# model it runs on keywords; Setup's "Your files" needs it installed.
if [ -f modules/knowledge/scripts/crissa-knowledge.py ]; then
  .venv/bin/python modules/knowledge/scripts/crissa-knowledge.py --install
fi
if [ -d phone-packs ]; then                       # the phone module's loops (the library download carries them)
  mkdir -p "$HOME/.crissa/phone/packs" && cp -a phone-packs/. "$HOME/.crissa/phone/packs/"
  echo "Your phone: Crissa's phone loops are in ~/.crissa/phone/packs (the menu's Your phone shows the code to scan)."
fi
# BEGIN card-fan offer
# One optional root step for an NVIDIA card: a steeper fan curve and a power cap only while speech is drawn. This only SHOWS
# the offer and the one command; it never runs sudo. CRISSA_CARD_FAN_OFFER=0 hides it.
if [ "$(uname -s)" = Linux ] && [ -f lib/crissa_card_fan.py ]; then
  .venv/bin/python lib/crissa_card_fan.py 2>/dev/null | sed 's/^/    /' || true
fi
# END card-fan offer
# BEGIN heat-governor offer
# One optional root step: the processor eases its top speed near its limit (starts report-only). This only SHOWS the offer and
# the one command; it never runs sudo. CRISSA_HEAT_GOVERNOR_OFFER=0 hides it.
if [ "$(uname -s)" = Linux ] && [ -f lib/crissa_install_offers.py ]; then
  .venv/bin/python lib/crissa_install_offers.py heat 2>/dev/null | sed 's/^/    /' || true
fi
# END heat-governor offer
# BEGIN night-review offer
# One optional step in the person's own account (no password): a nightly review, report only. This only SHOWS the offer and the
# command; it installs nothing. CRISSA_DREAM_OFFER=0 hides it.
if [ "$(uname -s)" = Linux ] && [ -f lib/crissa_install_offers.py ]; then
  .venv/bin/python lib/crissa_install_offers.py night 2>/dev/null | sed 's/^/    /' || true
fi
# END night-review offer
echo
echo "Crissa is installed. Start Crissa (Setup runs on the first start):"
echo "    .venv/bin/python scripts/crissa.py"
