# Independent evaluation V2 — corrected nine-city scope

Original V1 remains unchanged. V2 substitutes Bayreuth for Aschaffenburg and Erlangen for Schweinfurt in 16 candidate questions, preserving each question ID, split, language and category. The gold review sheet was updated consistently; all gold labels remain blank. Dev: 54 (six per city). Blind: 18 (two per city).

Run from the project root:
`& ".\.venv312\Scripts\python.exe" -B ".\evaluation\klima_independent_eval_v2\run_unseen.py" --check`

Do not use the blind set for debugging. Existing nine V1 development retrieval results were for other municipalities and are historical exploratory results, not a scored V2 benchmark. Set policy reference date explicitly in the underlying answer pipeline before final evaluation.
