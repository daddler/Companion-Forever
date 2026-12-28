# Vorlagen aus wowsims/forever (Sim-Brücke)

Die Companion rechnet Statgewichte mit dem **veröffentlichten**
`wowsimforever`-Server (MIT). Damit sie das kann, braucht sie drei Dinge
aus demselben wowsims-Stand, die hier erzeugt werden. Vertrag:
`docs/sim-bridge.md`.

| Ergebnis | Inhalt |
|---|---|
| `resources/wowsims/templates.json` | je Spec und Build eine `StatWeightsRequest` als protojson **ohne Ausrüstung**: Rotation, Buffs, Verbrauchsgüter, Encounter, zu gewichtende Werte. Varianten `raid`, `solo` und bei Tanks `tank` (Heilmodell aus `ui/specs/paladin/protection/defaults.siml`). |
| `resources/wowsims/talents.json` | je Klasse drei Bäume, je Talent `definitionId` in der Reihenfolge der Proto-Felder: daraus wird der Talentstring. |
| `resources/wowsims/options.json` | was wowsims je Spec kann (`LaunchStatus`) und welche Zauber hinter jedem Buff stehen – für Hinweise und Einstellungen der Seite „Sim“. |
| `core/sim/pb/*_pb2.py` | die Protobuf-Klassen von `proto/*.proto` (Server spricht nur Protobuf). |

Die Vorlagen stammen aus den **Testkonfigurationen** von wowsims
(`sim/<klasse>/<spec>/*_test.go`), denselben, mit denen die
Referenzläufe gerechnet wurden. Erfunden wird nichts: Rotation, Buffs
und Encounter sind die von wowsims.

## Ablauf

1. wowsims/forever am Tag des Releases holen, das `core/sim/wowsims.py`
   anpinnt (`WOWSIMS_VERSION`), Go und protoc bereitstellen, Protos für Go
   erzeugen:
   `protoc -I=./proto --go_opt=Mgoogle/protobuf/descriptor.proto=google.golang.org/protobuf/types/descriptorpb --go_out=./sim/core ./proto/*.proto`
2. Hilfsdateien einspielen:
   - `codex_ep.go.txt` → `sim/core/codex_ep.go`
   - `test_generators.patch` mit `git apply`
   - `holy_codex_test.go.txt` → `sim/paladin/holy/codex_test.go`,
     `healer_codex_test.go.txt` → `sim/priest/healer/codex_test.go`,
     `warlock_codex_test.go.txt` → `sim/warlock/codex_test.go`
3. `WOWSIMS=<kopie> OUT=<ordner> ./run_templates.sh` (rechnet nichts,
   schreibt nur Anfragen; dauert etwa eine Minute)
4. `python scripts/import_wowsims.py --wowsims <kopie> --templates <ordner>`
   (braucht `grpcio-tools` für die Protobuf-Klassen; die Fassung von
   `protobuf` in `requirements.txt` muss zur Fassung passen, die
   `grpcio-tools` erzeugt – der Import sagt, welche das ist).
5. Danach `scripts/import_client_names.py`: neue Vorlagen und Buffs bringen
   neue Zauber und Gegenstände mit, deren deutsche Namen sonst fehlen.

Diese Hilfsdateien gelangen **nie** zurück zu wowsims; sie lesen nur aus.
