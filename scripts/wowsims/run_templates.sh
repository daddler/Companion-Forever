#!/bin/bash
HERE=$(dirname "$(readlink -f "$0")")
cd "${WOWSIMS:?Pfad zur wowsims-Kopie in WOWSIMS}"
export CODEX_TPL_OUT=${OUT:?Zielordner in OUT} CODEX_EP_STATS=$HERE/statlists.json CODEX_EP_ITERS=${ITERS:-20000}
while read pkg test; do
  [ -z "$pkg" ] && continue
  echo "=== $pkg $test $(date +%T)"
  CODEX_SUITE=$test go test -tags=with_db ./$pkg -run "^$test\$" -count=1 -timeout 3h 2>&1 | grep -E "CODEX|FAIL|panic|cannot|error" 
done <<'LIST'
sim/mage TestFire
sim/mage TestFrost
sim/mage TestArcane
sim/mage TestFFB
sim/warlock TestAfflictionWrack
sim/warlock TestCodexWarlockBuilds
sim/druid/balance TestBalance
sim/druid/feralcat TestFeralCat
sim/druid/feralbear TestFeralBear
sim/hunter TestHunter
sim/hunter TestHunterPets
sim/paladin/retribution TestRetribution
sim/paladin/protection TestProtection
sim/paladin/holy TestCodexHoly
sim/priest TestShadowPriest
sim/priest/healer TestCodexHealer
sim/rogue TestRogue
sim/shaman/elemental TestElemental
sim/shaman/enhancement TestEnhancement
sim/warrior/dps TestDpsWarrior
sim/warrior/protection TestProtectionWarrior
LIST
echo "=== FERTIG $(date +%T)"
