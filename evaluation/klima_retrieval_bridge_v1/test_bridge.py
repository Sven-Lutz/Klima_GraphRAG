"""Self-contained regression tests (synthetic sidecar and question, no project data)."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from bridge import solar_topic, search_terms, read_index, supplemental_hits, compare_record


class BridgeTests(unittest.TestCase):
    def test_domain_scope(self):
        self.assertTrue(solar_topic('Förderte Ingolstadt Dach-Photovoltaik finanziell?'))
        self.assertTrue(solar_topic('Solar subsidy for PV installations?'))
        self.assertFalse(solar_topic('War Energieberatung verfügbar?'))
        self.assertFalse(solar_topic('Does the city support heat pumps?'))

    def test_search_terms(self):
        terms = search_terms('Förderte die Stadt Ingolstadt Dach-Photovoltaik finanziell?')
        self.assertIn('photovoltaik', terms)
        self.assertIn('fördermittel', terms)

    def test_sidecar_read_only_and_historicity(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / 'index_v1_fixture'
            folder.mkdir()
            body = 'Förderrichtlinie Ingolstadt: Dach-Photovoltaikanlagen erhalten Zuschüsse im Jahr 2023.'
            sha = hashlib.sha256(body.encode('utf-8')).hexdigest()
            source_hash = 'b' * 64
            manifest = {'index_type':'isolated_fts5_historical_evidence',
                        'version':folder.name, 'municipality_id':'09161000',
                        'reference_date':'2026-10-15', 'asof_answer':'UNVERIFIED',
                        'chunk_count':1, 'sources':[{'id':'IN-SOLAR-TEST','sha256':source_hash}]}
            (folder/'manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
            con = sqlite3.connect(folder/'supplement.sqlite')
            con.execute('CREATE TABLE sources (source_id TEXT, municipality_id TEXT, source_url TEXT, document_type TEXT, document_sha256 TEXT, metadata_json TEXT)')
            con.execute('CREATE TABLE chunks (chunk_id TEXT, source_id TEXT, municipality_id TEXT, page_number INTEGER, start_char INTEGER, end_char INTEGER, evidence_text TEXT, text_sha256 TEXT)')
            con.execute("CREATE VIRTUAL TABLE chunk_search USING fts5(chunk_id UNINDEXED,evidence_text,tokenize='unicode61 remove_diacritics 2')")
            con.execute('INSERT INTO sources VALUES (?,?,?,?,?,?)', ('IN-SOLAR-TEST','09161000','https://example.org/doc.pdf','historical_directive',source_hash,json.dumps({'sha256':source_hash,'historical_end_reported':'2024-12-31'})))
            con.execute('INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?)', ('IN-SOLAR-TEST:p1:c1','IN-SOLAR-TEST','09161000',1,0,len(body),body,sha))
            con.execute('INSERT INTO chunk_search VALUES (?,?)', ('IN-SOLAR-TEST:p1:c1',body))
            con.commit(); con.close()
            self.assertEqual(read_index(folder)['chunk_count'],1)
            hits,status = supplemental_hits(folder, 'Gab es eine Dach-Photovoltaik Förderung?', '09161000',8)
            self.assertEqual(status,'searched')
            self.assertEqual(len(hits),1)
            self.assertEqual(hits[0]['valid_on_reference_date'],'UNVERIFIED')
            self.assertFalse(hits[0]['v7_citation_registry_compatible'])
            self.assertEqual(supplemental_hits(folder,'Heat pump?','09161000',8)[1],'not_in_sidecar_scope')
            record = {'question_id':'NEW-002','question':'Gab es eine Dach-Photovoltaik Förderung?', 'municipality_id':'09161000','status':'completed','exit_code':0,'json_output':{'mode':'semantic','items':[{'rank':1,'chunk_id':'old1','document':{'source_url':'https://example.org/unrelated'}}]}}
            packet = compare_record(record,folder,folder.name,8)
            self.assertEqual(len(packet['historical_sidecar_evidence']),1)
            self.assertFalse(packet['diagnostics']['gold_answer_verified'])
            self.assertEqual(packet['diagnostics']['new_official_document_urls_not_in_baseline'], ['https://example.org/doc.pdf'])

if __name__=='__main__':
    unittest.main()
