from __future__ import annotations

import json
import urllib.request

URL = "http://localhost:11434/api/chat"
MODEL = "llama3.1:8b"

SYSTEM = """Decide whether two phrases denote the same concrete climate/energy measure or technology. Semantic and technical synonyms count as SAME. A broader category, related technology, programme name, service, or different installation type counts as DIFFERENT. Do not use outside context beyond ordinary meaning of the phrases. Return only JSON: {"relation":"SAME|DIFFERENT","reason":"brief reason"}."""

CASES = (
    ("Balkonkraftwerk", "steckbares Photovoltaik-Stromerzeugungsgerät", "SAME"),
    ("Wärmepumpe", "klimafreundliches Förderprogramm", "DIFFERENT"),
    ("Balkonkraftwerk", "Photovoltaikanlage auf dem Hausdach", "DIFFERENT"),
)

for left, right, expected in CASES:
    payload = {
        "model": MODEL,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.0, "seed": 42},
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"Phrase A: {left}\nPhrase B: {right}"},
        ],
    }
    req = urllib.request.Request(
        URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as response:
        result = json.loads(response.read().decode("utf-8"))
    parsed = json.loads(result["message"]["content"])
    print(f"{left} VS {right}")
    print(f"  expected={expected} actual={parsed.get('relation')}")
    print(f"  reason={parsed.get('reason')}")
