"""Offline unit tests for the sidecar provenance gate and quotation verifier."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from run_sidecar_answer import (MUNICIPALITY, REFERENCE_DATE, EXPECTED_SOURCE_SHA256,
                                digest, normalize_quote, verify_quote_claims,
                                sidecar_search,validate_index,audit_report)


class TestSidecarSafety(unittest.TestCase):
    def test_saved_report_reaudit_without_generation(self):
        foundation='Unter dem Motto IN Zukunft stiften werden die Stiftungen vorgestellt.'
        solar='Zuschüsse für Photovoltaikanlagen und Batteriespeicher.'
        payload={
            'question':'Förderte Ingolstadt Dach-Photovoltaik finanziell?',
            'canonical_answer_result': {'retrieval_result': {'items': [
                {'evidence_id':'b1','document':{'source_url':'https://example.org/stiftung'},
                 'evidence_text':foundation}]}},
            'sidecar':{'status_as_of_reference_date':'UNVERIFIED',
                'historical_evidence':[{'label':'S1','channel':'external_historical',
                    'source_id':'IN-SOLAR-003','source_url':'https://example.org/pv.pdf',
                    'evidence_id':'sidecar:s1','text':solar}],
                'verified_extractive_quotes':[
                    {'label':'B1','evidence_id':'b1','source_url':'https://example.org/stiftung','quote':foundation},
                    {'label':'S1','evidence_id':'sidecar:s1','source_url':'https://example.org/pv.pdf','quote':solar},
                ]}}
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'report.json'
            path.write_text(json.dumps(payload),encoding='utf-8')
            result=audit_report(path)
        self.assertEqual(len(result['accepted']),1)
        self.assertEqual(len(result['rejected']),1)
        self.assertEqual(result['policy_validity'],'UNVERIFIED')

    def test_exact_quote_acceptance(self):
        evidence=[{'label':'S1','channel':'external_historical',
                   'source_url':'https://example.org/a.pdf','page':5,'evidence_id':'sidecar:s1',
                   'text':'Die Förderrichtlinie gilt bis 31.12.2024 oder bis Mittel ausgeschöpft sind.'}]
        raw=json.dumps({'quotes':[{'label':'S1','quote':'Die Förderrichtlinie gilt bis 31.12.2024'}]})
        valid,warns=verify_quote_claims(raw,evidence)
        self.assertEqual(len(valid),1)
        self.assertFalse(warns)
        self.assertEqual(valid[0]['page'],5)

    def test_irrelevant_foundation_quote_rejected_even_when_exact(self):
        quote='Unter dem Motto IN Zukunft stiften werden die Stiftungen vorgestellt.'
        evidence=[{'label':'B1','channel':'frozen_v7',
                   'source_url':'https://example.org/stiftungen','page':None,
                   'evidence_id':'baseline:b1','text':quote}]
        raw=json.dumps({'quotes':[{'label':'B1','quote':quote}]})
        valid,warns=verify_quote_claims(raw,evidence,
            question='Förderte Ingolstadt Dach-Photovoltaik finanziell?')
        self.assertEqual(valid,[])
        self.assertIn('off-topic',str(warns))

    def test_relevant_solar_quote_is_accepted(self):
        quote='Die Stadt fördert Photovoltaikanlagen und Batteriespeicher.'
        evidence=[{'label':'S1','channel':'external_historical',
                   'source_id':'IN-SOLAR-003','source_url':'https://example.org/pv.pdf',
                   'page':1,'evidence_id':'sidecar:s1','text':quote}]
        raw=json.dumps({'quotes':[{'label':'S1','quote':quote}]})
        valid,warns=verify_quote_claims(raw,evidence,
            question='Förderte Ingolstadt Dach-Photovoltaik finanziell?')
        self.assertEqual(len(valid),1)
        self.assertEqual(warns,[])

    def test_relevant_historical_validity_quote_is_accepted(self):
        quote='Die Förderrichtlinie gilt bis 31.12.2024 oder bis zur Ausschöpfung.'
        evidence=[{'label':'S1','channel':'external_historical',
                   'source_id':'IN-SOLAR-004','source_url':'https://example.org/pv.pdf',
                   'page':5,'evidence_id':'sidecar:s1','text':quote}]
        raw=json.dumps({'quotes':[{'label':'S1','quote':quote}]})
        valid,warns=verify_quote_claims(raw,evidence,
            question='Förderte Ingolstadt Dach-Photovoltaik finanziell?')
        self.assertEqual(len(valid),1)
        self.assertEqual(warns,[])

    def test_off_topic_excerpt_rejected_even_inside_solar_document(self):
        quote='Die Stadt fördert Kulturveranstaltungen in der Altstadt.'
        evidence=[{'label':'S1','channel':'external_historical',
                   'source_id':'IN-SOLAR-003','source_url':'https://example.org/pv.pdf',
                   'page':1,'evidence_id':'sidecar:s1','text':quote}]
        raw=json.dumps({'quotes':[{'label':'S1','quote':quote}]})
        valid,warns=verify_quote_claims(raw,evidence,
            question='Förderte Ingolstadt Dach-Photovoltaik finanziell?')
        # A funding word by itself is insufficient to disambiguate a policy claim.
        self.assertEqual(valid,[])

    def test_forged_quote_rejected(self):
        evidence=[{'label':'S1','channel':'external_historical',
                   'source_url':'https://example.org/a.pdf','page':5,'evidence_id':'sidecar:s1',
                   'text':'Das Programm wurde 2023 beschlossen und galt für 2024.'}]
        raw=json.dumps({'quotes':[{'label':'S1','quote':'Das Programm ist 2026 immer noch aktiv.'}]})
        valid,warns=verify_quote_claims(raw,evidence)
        self.assertEqual(valid,[])
        self.assertTrue(warns)

    def test_unknown_label_rejected(self):
        evidence=[{'label':'S1','channel':'external_historical',
                   'source_url':'https://example.org/a.pdf','page':5,'evidence_id':'sidecar:s1',
                   'text':'Das Programm wurde 2023 beschlossen und galt für 2024.'}]
        raw=json.dumps({'quotes':[{'label':'C99','quote':'Das Programm wurde 2023 beschlossen'}]})
        valid,_=verify_quote_claims(raw,evidence)
        self.assertEqual(valid,[])

    def test_invalid_json_rejected(self):
        valid,warns=verify_quote_claims('not json',[])
        self.assertEqual(valid,[])
        self.assertTrue(warns)

    def test_unicode(self):
        self.assertEqual(normalize_quote('Förderung  2023'), normalize_quote('FÖRDERUNG 2023'))

    def test_index_date_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                validate_index(Path(td),'2026-11-30',MUNICIPALITY)

    def test_index_city_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                validate_index(Path(td),REFERENCE_DATE,'09162000')

    def test_out_of_scope_no_hits(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(sidecar_search(Path(td),'Is Munich subsidising heat pumps?',MUNICIPALITY,8),[])

    def test_historical_search_uses_separate_source_identity(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td)
            con=sqlite3.connect(base/'supplement.sqlite')
            con.execute('CREATE TABLE sources (source_id TEXT, source_url TEXT, document_type TEXT, metadata_json TEXT)')
            con.execute('CREATE TABLE chunks (chunk_id TEXT, source_id TEXT, municipality_id TEXT, page_number INTEGER, evidence_text TEXT, text_sha256 TEXT)')
            con.execute("CREATE VIRTUAL TABLE chunk_search USING fts5(chunk_id UNINDEXED,evidence_text,tokenize='unicode61 remove_diacritics 2')")
            paragraph='Die Stadt Ingolstadt gewährte 2023 Zuschüsse für Photovoltaikanlagen und Batteriespeicher.'
            meta={'sha256':EXPECTED_SOURCE_SHA256['IN-SOLAR-003'],'valid_on_2026_10_15':'UNVERIFIED'}
            con.execute('INSERT INTO sources VALUES (?,?,?,?)',('IN-SOLAR-003','https://www.ingolstadt.de/example.pdf','directive',json.dumps(meta)))
            con.execute('INSERT INTO chunks VALUES (?,?,?,?,?,?)',('IN-SOLAR-003:p1:c1','IN-SOLAR-003',MUNICIPALITY,1,paragraph,digest(paragraph.encode('utf-8'))))
            con.execute('INSERT INTO chunk_search VALUES (?,?)',('IN-SOLAR-003:p1:c1',paragraph))
            con.commit()
            con.close()
            found=sidecar_search(base,'Förderte Ingolstadt Dach-Photovoltaik finanziell?',MUNICIPALITY,8)
            self.assertEqual(len(found),1)
            self.assertEqual(found[0]['label'],'S1')
            self.assertEqual(found[0]['valid_on_reference_date'],'UNVERIFIED')
            self.assertEqual(found[0]['page'],1)
            self.assertEqual(found[0]['channel'],'external_historical')


if __name__ == '__main__': unittest.main()
