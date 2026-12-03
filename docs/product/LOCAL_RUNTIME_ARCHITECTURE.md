# Lokale Runtime-Architektur außerhalb iCloud (Stand 18.11.2026)

## Anlass

`~/Documents` wird über den iCloud-File-Provider verwaltet. Nach einem Neustart lagen Dateien aus `.venv`, Git-Objekte, Ledger und Indizes nur noch als Platzhalter vor („dataless“). Der launchd-Dienst scheiterte daran mit `OSError: [Errno 11] Resource deadlock avoided` und `sqlite3 unable to open database`. Belege: `RESOURCE_READINESS_DIAGNOSIS_20261118.md`.

## Zielstruktur

| Bereich | Ort | Art |
|---|---|---|
| Versionierter Quellcode | `<local-path>` | eigener `git clone` (kein Worktree: dessen Objektdatenbank läge weiter in iCloud) |
| Python-Umgebung | `…/.venv` im Klon | neu mit Homebrew-Python 3.11 erzeugt; Paketinhalte per APFS-Klon aus der lokalen venv übernommen; `pip freeze --all` identisch, `pip check` sauber; keine Downloads |
| LaunchAgent | `generated/local-runtime/agent.plist` im Klon | Python und `WorkingDirectory` zeigen auf `<local-path>` |
| Logs und Locks | `generated/local-runtime/` im Klon | rotierend, 4 × 1 MiB |
| Modellgewichte | `~/Library/Application Support/KlimaGraphRAG/models/` (`ollama-qwen3-0.6b`, `ollama-qwen3-4b`, `text-model`) | APFS-Klone: physisch keine Doppelung (freier Platz sank bei 3,66 GB logischer Datenmenge um rund 7 MB) |
| Ledger (SHA-gepinnt) | `…/data/ledgers/` | Byte-Klon nur bei leerer WAL, SHA-256 gegen das Manifest geprüft, `pragma integrity_check` = ok |
| Retrieval-Indizes | `…/data/indexes/` (`terms-v1.sqlite`, `semantic-v1/`) | APFS-Klon, SHA-geprüft |
| Konfiguration | `…/config/workspace.json`, im Klon `generated/local-workbench-v3-evaluation.json`, `generated/master-general-model.json` | neu geschrieben; eingefrorene Originalkonfigurationen unverändert |
| Laufzeitzustand (Chats) | `…/state/real-workbench-v3/`, im Klon per Symlink unter `generated/real-workbench-v3` | `conversations.sqlite` per SQLite-Backup-API bei gestopptem Dienst, `integrity_check` = ok |
| Rekonstruierbare Caches | `…/cache/tiktoken/` | lokale BPE-Datei; tiktoken prüft SHA-256 |
| Forschungsoriginale | **unverändert** in `Klima_GraphRAG/generated/bavaria/raw` (iCloud) | nur bei Bedarf geöffnet; siehe „Offen“ |

Manifest aller Klone mit Hashes: `~/Library/Application Support/KlimaGraphRAG/MIGRATION_MANIFEST.json`. Reproduzierbar mit `scripts/ops/runtime_migrate_data.py` und `scripts/ops/runtime_migrate_config.py` (`KLIMA_OLD_ROOT=<Elternordner der alten Checkouts>`). Das Konfigurationsskript legt Symlinks an und ist deshalb ein einmaliger Schritt.

## Snapshot-Identität bei Relokation

Die Workspace-Snapshot-ID ist ein Hash über das Manifest einschließlich absoluter Pfade, und die Retrieval-Indizes sind an diese ID gebunden. Neue Pfade hätten eine neue ID und damit einen Index-Rebuild erzwungen. Deshalb gibt es jetzt das explizite Manifestfeld `relocated_paths` (alt → neu):

- Die Identität wird über die **Originalpfade** neu berechnet; `snapshot_id` bleibt `bavaria-workspace-sha256:64710fca…`.
- Die Bytes werden am neuen Ort weiterhin gegen die unveränderten SHA-256-Pins geprüft.
- Ein falsches Mapping oder veränderte Bytes werden abgelehnt (`tests/test_workspace_relocation.py`).

Gleiche Daten behalten so dieselbe Identität. Die Relokation ist dokumentiert und keine stille Umetikettierung.

## Nachweis der iCloud-Unabhängigkeit (A4)

Kontrollierter Start nach Stop, Dateizugriffe des Python-Servers per Audit-Hook (nur für diesen Lauf über `sitecustomize`, ohne Codeänderung), Ollama per `lsof`-Snapshots im Sekundentakt. Rohdaten: `generated/claude-runtime-migration-01/` (ignoriert).

| Phase | Zugriffe auf `~/Documents` |
|---|---|
| Start, Readiness, General-Turns, 4B-Load, Abbruch, Folge-Turns | **0** (Python: 892 verschiedene Pfade; Ollama: 4B-Blob aus `Application Support`) |
| Recherche-Turn mit Belegöffnung | **1**: das Forschungsoriginal `raw/85/8551b7fe….gz` |

Lifecycle über `./klima` aus dem neuen Ort: nach Start 200/200, nach Stop 000/000, nach erneutem Start 200/200, nach Restart 200/200 (`healthz`/`readyz`).

## Offen und vom Nutzer zu entscheiden

1. **Forschungsoriginale:** 4 437 Dateien (0,44 GB komprimiert), davon 4 327 ausgelagert. Ihre absoluten Pfade stehen in den gepinnten Ledgern (`raw_path`). Für volle Unabhängigkeit müssten sie aus iCloud nachgeladen, in `…/originals` geklont und über eine zweite, geprüfte Pfadzuordnung adressiert werden. Ohne das kann das Öffnen eines Belegs iCloud-Nachladen auslösen oder bei fehlendem Netz scheitern.
2. **Alter Checkout:** `<local-path>` bleibt unverändert auf `e20af97` stehen. Beide Checkouts verwenden dasselbe LaunchAgent-Label; der Port-Check verhindert einen Doppelstart, aber Betrieb und Entwicklung sollten nur noch aus `~/Developer` laufen.
3. **`origin` des neuen Klons** zeigt auf das lokale iCloud-Repo. Es wurde nichts gepusht.

## Stabilitätstest (Phase B)

Skript: `scripts/qa/runtime_stability_soak.py`. Pro Zyklus: kalter 4B-Load → Abbruch **nach** der Log-Zeile „llama runner started“ plus 1 s (499) bei gleichzeitigem Paralleltest (429) → zwei aufeinanderfolgende 4B-Turns im selben Chat (Folgefrage mit `parent_turn_id`) → Modellfreigabe. Restart über `./klima restart` alle N Zyklen. Sampler mit 1 Hz: Platte, Swap, Swapfiles, Memory-Level, komprimierter Speicher, RSS je Prozessgruppe, PIDs. Harness-Sicherheitsstopp bei Reserve + 4 GiB, Memory-Level < 5 % oder `readyz` ≠ 200 (kein Produkt-Gate).

**Methodische Korrektur:** `/api/ps` listet ein Modell schon **während des Ladens**. Der Rauchtest (`generated/claude-stability-soak-00-smoke`) brach deshalb während des Ladens ab („client connection closed before server finished loading, aborting load“). Das betrifft auch das `--wait-loaded`-Kriterium von `runtime_recovery_probe.py`: Dessen frühere „Abbruch bei geladenem Modell“-Ergebnisse sind nicht sicher als Abbruch während der Generierung belegt. Der Soak-Test nutzt jetzt die Runner-Startzeile.

| Lauf | Ergebnis |
|---|---|
| Rauchtest (1 Zyklus, alte Abbruchlogik) | 499/429 ok; **beide Folge-Turns ERROR** nach rund 29 s. Der nächste Load begann erst rund 30 s nach dem Abbruch (Ollama: `free_swap="0 B"`, 3,0 GiB frei) und lief damit über das 20-s-Providerbudget. Der Sampler-Prozess stand rund 285 s still, Memory-Level min. 6 %. Ursache des Stillstands **nicht** nachgewiesen |
| Soak 01 (6 Zyklen, Restart nach Zyklus 3; korrigierte Abbruchlogik) | **PASS_DEFINED_TECHNICAL_SCOPE**: 6 × 499 (alle `cancelled=True`, kein „aborting load“), 6 × 429, 0 persistierte abgebrochene Turns, 12/12 Turns 200 `GENERAL_ANSWER` in 10,1–19,1 s, jeweils 2 Turns gespeichert, Modell jedes Mal entladen; Restart 200/200 in 8,8 s |

Ressourcenprofil Soak 01 (173 Proben, Peaks): Platte min. 28,95 GB (Gate 16,17 GB), Swap max. 4 778 MiB belegt / 5 120 MiB allokiert, 5 Swapfiles, Memory-Level **min. 7 %**, komprimiert max. 3,1 GB, RSS Ollama+Runner max. 3,32 GB, Server max. 37 MB. Chat-DB `integrity_check` = ok (4,8 MB), `runtime.log` 188 KB (Rotation 4 × 1 MiB nicht erreicht). Keine SIGSEGV-, SIGKILL- oder 137-Spuren.

Reichweite: 6 + 1 Zyklen in rund 15 Minuten auf einem 8-GiB-Mac mit Spotify, Brave und Anki im Hintergrund. Das ist **keine** Langzeitstabilität. Der Rauchtest zeigt, dass ein Turn direkt nach einem Abbruch unter Speicherdruck am 20-s-Budget scheitern kann. Exit 137 bleibt UNCONFIRMED.
