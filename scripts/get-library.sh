#!/usr/bin/env bash
# Fetch Crissa's library (films, tiles, playlists, the voice clips) into this clone from the release that matches it, and
# check it. usage: scripts/get-library.sh VERSION   (e.g. 1.0.0; CRISSA_LIBRARY_URL overrides the download address)
set -euo pipefail
V=${1:?usage: scripts/get-library.sh VERSION}
# the kit's top folder: a clone's top, or (a source zip, no git) the folder above this script - never scripts/ itself
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel 2>/dev/null || (cd "$(dirname "$0")/.." && pwd))"
name=crissa-library-$V.tar.gz
if [ -z "${CRISSA_LIBRARY_URL:-}" ]; then
  origin=$(git remote get-url origin 2>/dev/null || true)
  [ -n "$origin" ] || { echo "No git clone here (a source zip?): set CRISSA_LIBRARY_URL to the $name address on this release's page, then run again."; exit 1; }
  repo=$(printf '%s' "$origin" | sed -E 's#^(git@github\.com:|https://github\.com/)##; s#\.git$##')
  CRISSA_LIBRARY_URL=https://github.com/$repo/releases/download/v$V/$name
fi
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
get() {                                            # curl, or wget where curl is not installed
  if command -v curl >/dev/null; then curl -fL --retry 3 -o "$1" "$2"
  elif command -v wget >/dev/null; then wget -q --tries=3 -O "$1" "$2"
  else echo "Neither curl nor wget is installed: install one, then run again."; exit 1; fi
}
get "$tmp/$name" "$CRISSA_LIBRARY_URL"
get "$tmp/$name.sha256" "$CRISSA_LIBRARY_URL.sha256"
(cd "$tmp" && sha256sum -c "$name.sha256")
tar -xzf "$tmp/$name" -C .
# its closing line names what the tarball put down (2026-12-03, from the .101 tiles test): the face's library, Setup's films, the voice clips
# and the phone packs, each only if it is there
have=""; for d in libraries/crissa-desk-v2 display/crissa-poses display/lila-poses display/setup-films modules/voice phone-packs; do
  [ -d "$d" ] && have="$have${have:+, }$d"; done
echo "Crissa's library is in place (${have:-nothing found: check the download}). Next: ./install.sh"
