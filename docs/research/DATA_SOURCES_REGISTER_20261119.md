# Datenquellen-Register (Stand 19.11.2026)

Jede Aussage im System trägt ihre Evidenzklasse. Die Klassen werden nie zusammengeführt.

| Klasse | Bedeutung | Darf als Forschungs-Goldstandard dienen? |
|---|---|---|
| `PRIMARY` | Passage aus einem archivierten kommunalen Dokument (Hash, Offsets) | Nur nach unabhängiger menschlicher Prüfung |
| `EXTERNAL_STATUS` | Zeile aus einer externen Zusammenstellung (KWW) | **Nein** für Fragen, die aus dieser Quelle beantwortet werden (Leakage) |
| `OFFICIAL_LEGAL_CONTEXT` | Amtliche Rechts- und Kontextinformation (Landtag) | Nur für Rechtsfragen, nicht für kommunalen Einzelstand |
| `COMPUTED` | Reproduzierbare Berechnung (z. B. Frist aus Einwohnerzahl und § 4 Abs. 2 WPG) | Nein, sie ist abgeleitet |
| `CANDIDATE_EVENT` / `CANDIDATE_RELATION` | Regelbasiert extrahiert, ungeprüft | Nein |
| `MENTION` | Ortsname in fremder Quelle, Geltung nicht geprüft | Nein |

## 1. KWW-Datensatz „Status quo der Kommunalen Wärmeplanung“ (dena/KWW)

- **Datei:** `KWW-Datensatz_Status-quo-KWP_Oktober-2026.xlsx`, abgerufen am 19.11.2026. SHA-256 `4c0c505e…3872`, 2 011 206 Byte. Stand laut Deckblatt: **30.10.2026**. Liegt in Quarantäne unter `originals/external/kww-20261119/`.
- **Quelle:** <https://www.kww-halle.de/angebote/infothek/detail/datensatz-zum-status-quo-der-kommunalen-waermeplanung>
- **Zitierpflicht (Deckblatt):** „Deutsche Energie-Agentur GmbH (dena) (Hrsg.) (dena, 2026) Datensatz zum Status quo der Kommunalen Wärmeplanung des KWW-Wärmewendeatlas. Berlin.“
- **Nutzungsbedingungen (Deckblatt):**
  - **Erlaubt (§ 3):** wissenschaftliche Nutzung zur Auswertung, Analyse und Transformation; organisationsinterne Auswertung; Veröffentlichung wissenschaftlicher Ergebnisse mit Quellenangabe und ohne kommerzielle Verwertung.
  - **Untersagt (§ 4):** kommerzielle Verwertung; „Kopien oder Parallelangebote zum KWW-Wärmewendeatlas (ganz oder in großen Teilen)“; Veränderung der Originaldarstellung.
- **Einordnung (keine Rechtsberatung):**
  - Die lokale Forschungsnutzung im Prototyp ist zulässig.
  - Eine **öffentliche** Anwendung darf keine bayernweite KWW-Statuskarte und keinen Datenexport anbieten, der ein Parallelangebot darstellt.
  - Specs aus KWW-Daten tragen deshalb `redistribution=LOCAL_RESEARCH_ONLY`; der Import trägt `LOCAL_RESEARCH_ONLY_NO_WHOLESALE_PUBLICATION`.
- **robots.txt:** `api.kww-halle.de` verbietet automatisierten Zugriff vollständig (`Disallow: /`).
  - Der einmalige Abruf der zum Download angebotenen Datei erfolgte auf ausdrückliche Owner-Anweisung.
  - **Automatische Aktualisierung ist ausgeschlossen.** Neue Fassungen werden manuell importiert.
  - Die 44 verlinkten Plan-PDFs für Gemeinden ohne eigene Dokumente wurden **nicht** abgerufen.
- **Bayern:** 2 227 Zeilen (2 056 Gemeinden plus 171 unbewohnte gemeindefreie Gebiete). Die Zuordnung zum Verzeichnis ist 1:1 über den Gemeindeschlüssel möglich.
- **Statusverteilung der 2 056 Gemeinden:** 687 abgeschlossen, 837 im Prozess, 532 Stand unbekannt.
- **Methodische Fallstricke (im Import erhalten):**
  - „abgeschlossen“ umfasst auch angekündigte oder als Entwurf vorliegende Pläne (46 Fälle ohne öffentlichen Bericht).
  - Veröffentlichungsdaten sind teils ergänzt: Fehlt der Tag, steht der 1. des Monats (187 Fälle); fehlt der Monat, der 1. Juni (17 Fälle). Nur 284 Datumsangaben sind tagesgenau übernommen.
  - „Aktualität“ ist das Bearbeitungsdatum beim KWW, kein Ereignisdatum.
- **Import:** `scripts/research/import_kww_status.py`, Store `data/external/kww-status-2026-10-4c0c505e-v2.sqlite` (enthält die GVZ-Einwohnerzahl). Es wird nie überschrieben.

## 2. Bayerischer Landtag, Drucksache 19/9659

- **Datei:** PDF, SHA-256 `354cfba0…3b3c`, archiviert unter `originals/external/landtag-19-9659/`.
- **Datierung:** Anfrage vom 15.12.2025, Antwort der Staatsregierung vom 23.01.2026, Drucksache vom 23.02.2026.
- **Inhalt:**
  - Rechtsrahmen: AVEn vom 2. Januar 2025; Gemeinden sind planungsverantwortliche Stellen.
  - Fristen nach § 4 Abs. 2 WPG: über 100 000 Einwohner bis 30.06.2026, unter 100 000 Einwohner bis 30.06.2028.
  - Anzeigepflicht beim LMG innerhalb von 3 Monaten nach Beschluss (§ 10 AVEn).
  - Für den Einzelstand verweist die Antwort auf den KWW-Datensatz (Stand Dezember 2025).
- **Verwendung:**
  - Nur als `OFFICIAL_LEGAL_CONTEXT` für berechnete gesetzliche Fristen.
  - Kein kommunaler Einzelstatus.
  - Historischer Stand: Januar 2026.
- **Grenzfall:** Genau 100 000 Einwohner ist im Text nicht geregelt („mehr als“ / „weniger als“). Das System ordnet diesen Fall der späteren Frist zu und dokumentiert das.

## 3. Energie-Atlas Bayern (Planungsgrundlagen Wärme)

- **Status: BLOCKIERT (extern).** Der GDK-Katalogeintrag `45b0c1c1…` war am 19.11.2026 nicht abrufbar (Verbindungsabbruch, zweimal über Web-Abruf, einmal per curl).
- Endpunkt, abfragbare Layer, Attribute und Lizenz sind deshalb **nicht geprüft**.
- Keine Aussage über eine maschinelle Verfügbarkeit per GetFeatureInfo.
- **Nächster Schritt:** Katalogeintrag erneut abrufen, dann GetCapabilities einmalig auswerten.

## 4. Wikidata-Koordinaten

- **Abfrage:** eine SPARQL-Abfrage (P439 Gemeindeschlüssel, P625 Koordinate), 19.11.2026. Lizenz CC0. Antwort-SHA-256 `c23cb394…`.
- **Ergebnis:**
  - 2 056 von 2 056 Gemeinden haben eine Koordinate, alle innerhalb der Bayern-Box.
  - Bei 11 Gemeinden sind mehrere Koordinaten hinterlegt; jeweils die erste wird verwendet und als mehrdeutig markiert.
- **Grenze:** Punkt je Gemeinde, **keine Gemeindegrenzen**. VG250 (BKG, dl-de/by-2.0) wäre der amtliche Flächendatensatz; Download und Shapefile-Parser bräuchten eine Freigabe.

## 5. Kommunale Webseiten (Recovery und Refresh)

Siehe `PROTOTYPE_STATUS_20261119.md`. Die Crawl-Policy (robots.txt, Pacing, Limits) ist unverändert.
