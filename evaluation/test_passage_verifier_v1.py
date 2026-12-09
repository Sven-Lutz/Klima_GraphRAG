from __future__ import annotations

import json
import urllib.request

from crawler.core.passage_verifier import (
    PassageVerificationRequest,
    build_passage_verifier_prompt,
    parse_passage_verifier_response,
)


OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "llama3.1:8b"


def verify(request: PassageVerificationRequest):
    payload = {
        "model": MODEL,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.0, "seed": 42},
        "messages": [
            {"role": "system", "content": build_passage_verifier_prompt(request)},
            {"role": "user", "content": "Return the classification JSON now."},
        ],
    }
    data = json.dumps(payload).encode("utf-8")
    http_request = urllib.request.Request(
        OLLAMA_URL,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(http_request, timeout=180) as response:
        result = json.loads(response.read().decode("utf-8"))
    text = result["message"]["content"]
    return parse_passage_verifier_response(request, text)


CASES = (
    (
        "REG-UNKNOWN",
        PassageVerificationRequest(
            question="Bietet Regensburg eine kommunale Förderung für Wärmepumpen oder klimafreundliche Heizungen an?",
            policy_id="heat_pump_heating_subsidy",
            evidence_id="reg-general-funding",
            passage="Die Stadt Regensburg unterstützt Bürgerinnen und Bürger, Unternehmen und Institutionen mit einem klimafreundlichen Förderprogramm.",
        ),
        "INSUFFICIENT_EVIDENCE",
    ),
    (
        "MUC-YES",
        PassageVerificationRequest(
            question="Bietet München einen Zuschuss für Balkonkraftwerke an?",
            policy_id="balkonkraftwerk_subsidy",
            evidence_id="muc-balcony-pv",
            passage="In München werden der Kauf und die anschließende Installation von steckbaren Photovoltaik-Stromerzeugungsgeräten bis zu einer Leistung von 800 Watt-Peak je Wohneinheit gefördert.",
        ),
        "YES",
    ),
    (
        "WUE-NO",
        PassageVerificationRequest(
            question="Bietet Würzburg einen Zuschuss für Balkonkraftwerke an?",
            policy_id="balkonkraftwerk_subsidy",
            evidence_id="wue-ended",
            passage="Seit 2022 hat die Stadt den Kauf von Balkonkraftwerken mit einem Zuschuss von 200 Euro unterstützt. Mit der Förderperiode 2026 gibt es diesen Zuschuss nicht mehr.",
        ),
        "NO",
    ),
)


for name, request, expected in CASES:
    assessment = verify(request)
    actual = assessment.verdict.value
    print(f"{name}: expected={expected} actual={actual}")
    print(f"  rationale={assessment.rationale}")
