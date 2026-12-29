#!/bin/bash
#
# Prüft das fertige Bundle: Läuft wirklich jede Programmdatei darin auf
# Apple Silicon, liegt jede Bibliothek bei, die sie braucht, stimmt die
# Signatur, und startet die App?
#
# Eine Datei mit dem falschen Prozessor fiele sonst erst beim Nutzer
# auf. Starten lässt sie sich nur auf einem Mac mit Apple Silicon; auf
# einem Intel-Mac bleibt es bei den Prüfungen davor.
#

set -euo pipefail

APP="${1:-dist/WeintCompanion.app}"

count=0
bad=0

while IFS= read -r -d '' file; do

    file -b "$file" | grep -q "Mach-O" || continue

    count=$((count + 1))

    if ! lipo -archs "$file" | grep -qw arm64; then
        echo "FEHLER: kein arm64: $file ($(lipo -archs "$file"))"
        bad=$((bad + 1))
        continue
    fi

    #
    # Eine Bibliothek führt in dieser Liste auch ihren eigenen Namen.
    #

    own="$(otool -arch arm64 -D "$file" | tail -n 1)"

    while read -r needed; do

        [ "$needed" = "$own" ] && continue

        if [ -z "$(find "$APP" -name "$(basename "$needed")" -print -quit)" ]; then
            echo "FEHLER: $file braucht $needed, das liegt nicht bei."
            bad=$((bad + 1))
        fi

    done < <(otool -arch arm64 -L "$file" | sed -n 's/^[[:space:]]*\(@[^ ]*\) (.*/\1/p')

done < <(find "$APP" -type f -print0)

echo "$count Programmdateien geprüft, $bad Fehler."

if [ "$count" -eq 0 ] || [ "$bad" -ne 0 ]; then
    exit 1
fi

codesign --verify --deep --strict "$APP"
echo "Signatur stimmt."

if [ "$(uname -m)" != "arm64" ]; then
    echo "Intel-Mac: Start wird nicht geprüft."
    exit 0
fi

LOG="$(mktemp)"
"$APP/Contents/MacOS/WeintCompanion" >"$LOG" 2>&1 &
PID=$!

sleep 20

if kill -0 "$PID" 2>/dev/null; then
    echo "Die App läuft nach 20 Sekunden."
    kill "$PID"
    exit 0
fi

echo "FEHLER: Die App hat sich beendet:"
cat "$LOG"
exit 1
