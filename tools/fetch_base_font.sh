#!/usr/bin/env bash
# Download Iosevka Regular and cut it down to Latin + Vietnamese.
# The result, fonts/Iosevka-Regular-vi.ttf, is committed, so this only needs
# to run again to change the Iosevka version or the character set.
set -euo pipefail

VERSION=34.9.2
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

curl -fsSL -o "$WORK/iosevka.zip" \
  "https://github.com/be5invis/Iosevka/releases/download/v$VERSION/PkgTTF-Unhinted-Iosevka-$VERSION.zip"
unzip -q "$WORK/iosevka.zip" Iosevka-Regular.ttf -d "$WORK"

# Iosevka's "locl" feature is left out on purpose: for text tagged as
# Vietnamese it splits letters such as ế into a letter and separate marks
# before the spelling rules run, and they would then see a broken word.
#
# Basic Latin, Latin-1, Latin Extended-A, o/u with horn, the Vietnamese
# block, the combining marks Vietnamese uses, and common punctuation.
pyftsubset "$WORK/Iosevka-Regular.ttf" \
  --output-file="$ROOT/fonts/Iosevka-Regular-vi.ttf" \
  --unicodes="U+0020-007E,U+00A0-017F,U+01A0-01A1,U+01AF-01B0,U+0300-0303,U+0306,U+0309,U+031B,U+0323,U+1EA0-1EF9,U+2010-2015,U+2018-201E,U+2020-2022,U+2026,U+2030,U+2039-203A,U+20AB-20AC,U+2190-2193,U+2212" \
  --layout-features=ccmp,mark,mkmk \
  --layout-scripts=DFLT,latn \
  --glyph-names --notdef-outline --name-IDs='*' --drop-tables+=DSIG
