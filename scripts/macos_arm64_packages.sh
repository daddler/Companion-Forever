#!/bin/bash
#
# Bereitet einen Intel-Mac darauf vor, die Fassung für Apple Silicon zu
# bauen. Auf einem Mac mit Apple Silicon ist nichts zu tun.
#
# Python selbst, Qt und die meisten Pakete liegen für beide
# Prozessorarten in derselben Datei ("universal2"). Einige Pakete gibt
# es nur getrennt; ihre beiden Fassungen legt delocate-merge zusammen.
# PyInstaller nimmt daraus den arm64-Teil (target_arch in
# WeintCompanion.spec) und bricht ab, wenn er irgendwo fehlt.
#
# Aufruf nach "pip install -r requirements.txt".
#

set -euo pipefail

if [ "$(uname -m)" = "arm64" ]; then
    echo "Apple Silicon - nichts vorzubereiten."
    exit 0
fi

WORK="$(mktemp -d)"
pip install -q "delocate==0.13.0"

version() {
    pip show "$1" | sed -n 's/^Version: //p'
}

fetch() {
    pip download -q --no-deps --only-binary=:all: --dest "$3" \
        --platform "$2" "$1==$(version "$1")"
}

for package in Pillow watchdog zstandard; do

    fetch "$package" macosx_11_0_arm64 "$WORK/$package/arm"
    fetch "$package" macosx_10_13_x86_64 "$WORK/$package/intel"

    mkdir -p "$WORK/$package/both"
    delocate-merge -w "$WORK/$package/both" \
        "$WORK/$package"/arm/*.whl "$WORK/$package"/intel/*.whl

    pip install -q --no-deps --force-reinstall "$WORK/$package"/both/*.whl

done

#
# imageio-ffmpeg bringt eine fertige Programmdatei mit, kein
# Python-Modul: hier genügt die arm64-Fassung statt der anderen.
#

SITE="$(python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"

fetch imageio-ffmpeg macosx_11_0_arm64 "$WORK/ffmpeg"
pip uninstall -q -y imageio-ffmpeg
unzip -q -o "$WORK"/ffmpeg/*.whl -d "$SITE"

echo "Pakete für arm64 liegen bereit."
