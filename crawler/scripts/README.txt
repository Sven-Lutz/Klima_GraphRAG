V5.1 source trust patch

Purpose:
- allow a verified second authoritative hop (municipality -> Stadtwerk/holding -> utility)
- keep max trust depth at 2
- require independent homepage validation for second-hop authorities
- improve direct recognition of operational utility sites such as energy/heat provider subdomains
- add focused offline tests
- does NOT hardcode REWAG, N-ERGIE, benchmark URLs, or municipality names

Run from repo root:
  python apply_v51_source_trust_patch.py
  python -m py_compile crawler\core\engine.py
  python -m pytest tests\test_authoritative_sources.py tests\test_source_coverage_v5.py tests\test_source_trust_v51.py -q
