from __future__ import annotations

import json
import urllib.request

import evaluation.run_answer_benchmark_v3_replay as m
from crawler.core.evidence_verification import aggregate_evidence_assessments
from crawler.core.passage_verifier import PassageVerificationRequest, build_passage_verifier_prompt, parse_passage_verifier_response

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
            {"role": "user", "content": "Return the extraction JSON now."},
        ],
    }
    data = json.dumps(payload).encode("utf-8")
    http_request = urllib.request.Request(OLLAMA_URL, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(http_request, timeout=180) as response:
        result = json.loads(response.read().decode("utf-8"))
    return parse_passage_verifier_response(request, result["message"]["content"])


question = "Bietet Regensburg eine kommunale Förderung für Wärmepumpen oder klimafreundliche Heizungen an?"
municipality_id = "09362000"
retrieval = m.load_replay_results()[(question, municipality_id)]
assessments = []

for item in retrieval.items:
    request = PassageVerificationRequest(question=question, policy_id="heat_pump_heating_subsidy", evidence_id=item.evidence_id, passage=item.evidence_text)
    assessment = verify(request)
    assessments.append(assessment)
    print(f"rank={item.rank} verdict={assessment.verdict.value}")
    print(f"  rationale={assessment.rationale}")

final = aggregate_evidence_assessments(tuple(assessments))
print("FINAL:", final.verdict.value)
print("SUPPORTING:", final.supporting_evidence_ids)
print("CONFLICTING:", final.conflicting_evidence_ids)
