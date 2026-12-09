import argparse
import sqlite3
from pathlib import Path
from contextlib import closing

import klima_hybrid_resume_v4 as v4
import klima_ollama_hybrid as bge

parser = argparse.ArgumentParser()

parser.add_argument("--batch", type=int, default=4)
parser.add_argument("--max-batches", type=int, default=None)

args = parser.parse_args()

root = Path("crawler/data/db")

prefix = "KLIMA_CONSOLIDATED_V1_20261204_182053"

v4.SOURCE = root / f"{prefix}.sqlite"
v4.WORK = root / f"{prefix}_BGE_WORK.sqlite"

bge.FROZEN = root / f"{prefix}_BGE_SNAPSHOT.sqlite"
bge.LEXICAL = root / f"{prefix}_BGE_LEXICAL.sqlite"

bge.MANIFEST = bge.FROZEN.with_suffix(
    bge.FROZEN.suffix + ".manifest.json"
)

v4.FROZEN = bge.FROZEN
v4.LEXICAL = bge.LEXICAL

expected_artifact = (
    "embedding-artifact-sha256:"
    "c51f0e708bfd982867f2df95ec3fd928958"
    "a76c191f3194c68ca1e3dfc078b3f"
)

expected_fp = (
    "chunk-corpus-sha256:"
    "0ecbf930729296b86242257c8ff87aaf63c"
    "654840a6567bb1fdbc363ddcb67bb"
)

expected_revision = (
    "ollama-digest:"
    "7907646426070047a77226ac3e684fbbe84"
    "10524f7b4a74d02837e43f2146bab"
)

def status():

    with closing(sqlite3.connect(
        v4.WORK.resolve().as_uri() + "?mode=ro",
        uri=True
    )) as db:

        row = db.execute("""
            SELECT artifact_id,
                   corpus_fingerprint,
                   model_revision,
                   planned_count,
                   embedded_count,
                   status
            FROM embedding_artifacts
            WHERE artifact_id = ?
        """, (expected_artifact,)).fetchone()

        if row is None:
            raise RuntimeError(
                "Migrated embedding artifact not found"
            )

        aid, fp, revision, planned, embedded, state = row

        assert aid == expected_artifact
        assert fp == expected_fp
        assert revision == expected_revision
        assert planned == 338530

        actual = db.execute("""
            SELECT COUNT(*)
            FROM chunk_embeddings
            WHERE artifact_id = ?
        """, (aid,)).fetchone()[0]

        assert actual == embedded

        return planned, embedded, state

for path in [v4.SOURCE, v4.WORK]:
    if not path.is_file():
        raise FileNotFoundError(path)

assert bge.identity_revision() == expected_revision

planned, before, state = status()

print("=" * 70)
print("CONSOLIDATED BGE-M3 BUILD")
print("SOURCE:", v4.SOURCE)
print("WORKING DATABASE:", v4.WORK)
print("ARTIFACT:", expected_artifact)
print("ALREADY EMBEDDED:", before)
print("TOTAL CHUNKS:", planned)
print("REMAINING:", planned - before)
print("STATUS:", state)
print("=" * 70, flush=True)

bge.build(
    batch_size=args.batch,
    max_batches=args.max_batches
)

planned, after, state = status()

print("\nBUILD PROGRESS")
print("PREVIOUS VECTORS:", before)
print("NEW VECTORS:", after - before)
print("TOTAL VECTORS:", after)
print("REMAINING:", planned - after)
print(f"COMPLETION: {100 * after / planned:.4f}%")
print("ARTIFACT STATUS:", state)

print("Original databases remain unchanged.")
