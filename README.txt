Evidence quality v3 update for Klima_GraphRAG

Contents:
 crawler/core/retrieval.py                 updated existing retriever
 tests/test_retrieval_evidence_quality_v3.py  regression checks for real snippets
 klima_pdf_recover.py                    optional standalone PDF recovery utility

Safety:
 - Back up your current crawler/core/retrieval.py before installing.
 - The PDF recovery utility never overwrites the source database.
 - This fixes retrieval filtering, NOT proof of policy status.
 - The original frozen V3 snapshot and index are never modified by retrieval.
